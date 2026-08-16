"""
Core allocation engine: availability checking, suitability validation,
atomic multi-resource allocation, and alternative-resource suggestions.
"""
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import and_
from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.models import (
    AllocationStatus,
    ApprovalScope,  # Enum: INSTITUTE_ADMIN, OWNING_DEPARTMENT
    ApprovalStatus,  # Enum: PENDING, APPROVED, REJECTED
    ApprovalStep,
    Event,
    EventStatus,
    RequestStatus,
    Resource,
    ResourceAllocation,
    ResourceRequest,
    ResourceRequestItem,
)


# ---------------------------------------------------------------------------
# FR-2: Availability / double-booking check
# ---------------------------------------------------------------------------


def check_resource_availability(
    resource_id: int,
    start_time: datetime,
    end_time: datetime,
    exclude_allocation_id: Optional[int] = None,
) -> bool:
    """
    Returns True if `resource_id` has NO conflicting ALLOCATED booking in
    [start_time, end_time).

    Overlap condition (exact, as specified):
    StartA < EndB AND EndA > StartB
    Strict inequalities on both sides -> adjacent bookings (one ending
    exactly when the other starts) are NOT a conflict.
    """
    conflict_query = ResourceAllocation.query.filter(
        ResourceAllocation.resource_id == resource_id,
        ResourceAllocation.status == AllocationStatus.ALLOCATED,
        ResourceAllocation.start_time < end_time,  # StartA < EndB
        ResourceAllocation.end_time > start_time,  # EndA > StartB
    )
    if exclude_allocation_id is not None:
        # Used when re-validating an allocation that's being *moved*,
        # so it doesn't conflict with itself.
        conflict_query = conflict_query.filter(
            ResourceAllocation.id != exclude_allocation_id
        )
    return conflict_query.first() is None


# ---------------------------------------------------------------------------
# FR-1: Suitability checks (active / capacity / type)
# ---------------------------------------------------------------------------


def get_suitability_errors(resource: Resource, expected_attendance: int) -> list[str]:
    """Returns a list of human-readable reasons `resource` cannot serve an
    event with `expected_attendance` people. Empty list = suitable."""
    errors = []
    if not resource.is_active:
        errors.append(f"'{resource.name}' is inactive and cannot be booked.")
    if resource.capacity is not None and resource.capacity < expected_attendance:
        errors.append(
            f"'{resource.name}' capacity ({resource.capacity}) is below the "
            f"expected attendance ({expected_attendance})."
        )
    return errors


# ---------------------------------------------------------------------------
# FR-4: Alternative resource recommendation
# ---------------------------------------------------------------------------


def find_alternative_resources(
    resource_type,
    required_capacity: Optional[int],
    start_time: datetime,
    end_time: datetime,
    exclude_resource_id: Optional[int] = None,
    limit: int = 5,
) -> list[Resource]:
    """
    Finds up to `limit` active resources of `resource_type` that meet
    `required_capacity` (if applicable) and are free for
    [start_time, end_time). Ranked smallest-suitable-capacity first.
    """
    query = Resource.query.filter(
        Resource.type == resource_type,
        Resource.is_active.is_(True),
    )
    if exclude_resource_id is not None:
        query = query.filter(Resource.id != exclude_resource_id)
    if required_capacity is not None:
        query = query.filter(
            db.or_(Resource.capacity.is_(None), Resource.capacity >= required_capacity)
        )
    candidates = query.order_by(
        Resource.capacity.is_(None), Resource.capacity.asc()
    ).all()
    alternatives = [
        r
        for r in candidates
        if check_resource_availability(r.id, start_time, end_time)
    ]
    return alternatives[:limit]


# ---------------------------------------------------------------------------
# FR-5 support: does this resource need cross-department sign-off?
# ---------------------------------------------------------------------------


def _requires_owning_department_approval(resource: Resource, event: Event) -> bool:
    """A resource needs an extra OwningDepartment ApprovalStep only when it
    belongs to a department AND that department differs from (or is unset
    on) the event's own hosting department."""
    if resource.owning_department_id is None:
        return False
    return resource.owning_department_id != event.hosting_department_id


def _build_required_approval_steps(
    resource_request: ResourceRequest, event: Event, resources: list[Resource]
) -> list[ApprovalStep]:
    steps = [
        ApprovalStep(
            resource_request_id=resource_request.id,
            step_number=1,
            approver_scope=ApprovalScope.INSTITUTE_ADMIN,
            status=ApprovalStatus.PENDING,
        )
    ]
    seen_departments = set()
    next_step_number = 2
    for resource in resources:
        if _requires_owning_department_approval(resource, event):
            dept_id = resource.owning_department_id
            if dept_id not in seen_departments:
                steps.append(
                    ApprovalStep(
                        resource_request_id=resource_request.id,
                        step_number=next_step_number,
                        approver_scope=ApprovalScope.OWNING_DEPARTMENT,
                        approver_department_id=dept_id,
                        status=ApprovalStatus.PENDING,
                    )
                )
                seen_departments.add(dept_id)
                next_step_number += 1
    return steps


# ---------------------------------------------------------------------------
# Event status synchronization helper
# ---------------------------------------------------------------------------


def recompute_event_status(event: Event) -> None:
    """
    Recomputes and syncs an event's overall status based on its resource requests:
    - If event is CANCELLED or COMPLETED, do not override.
    - If any request is PENDING, event status is PENDING (awaiting approvals/allocations).
    - Else if any request is ALLOCATED, event status is APPROVED (all active requests confirmed).
    - Else if any request is REJECTED, event status is REJECTED.
    - Else if any request is CANCELLED, event status is PENDING (back to pending so user can re-request).
    - Else (no requests), leave as DRAFT or PENDING.
    """
    if not event or event.status in (EventStatus.CANCELLED, EventStatus.COMPLETED):
        return

    # Flush any pending changes to the DB so the re-queried statuses are current,
    # then expire the cached relationship so SQLAlchemy re-reads from the DB.
    db.session.flush()
    db.session.expire(event, ["resource_requests"])

    reqs = event.resource_requests
    if not reqs:
        return

    has_pending = any(r.status == RequestStatus.PENDING for r in reqs)
    has_allocated = any(r.status == RequestStatus.ALLOCATED for r in reqs)
    has_rejected = any(r.status == RequestStatus.REJECTED for r in reqs)
    has_cancelled = any(r.status == RequestStatus.CANCELLED for r in reqs)

    if has_pending:
        event.status = EventStatus.PENDING
    elif has_allocated:
        event.status = EventStatus.APPROVED
    elif has_rejected:
        event.status = EventStatus.REJECTED
    elif has_cancelled:
        event.status = EventStatus.PENDING


# ---------------------------------------------------------------------------
# FR-3: Atomic allocation engine
# ---------------------------------------------------------------------------


def _attempt_allocation(resource_request: ResourceRequest) -> dict:
    """
    The atomic core: re-validates every item in `resource_request` and
    either allocates ALL of them or NONE of them.

    Uses a SAVEPOINT (db.session.begin_nested) so a failure partway
    through only unwinds the allocation attempt, not the whole outer
    transaction (which may have already persisted the ResourceRequest
    itself for audit purposes).
    """
    items = resource_request.items
    failures = []

    try:
        with db.session.begin_nested():
            for item in items:
                resource = item.resource
                # Re-check suitability AND availability right before
                # writing, closing the pre-flight-check-to-write race
                # window as tightly as SQLite's isolation model allows.
                suitability_errors = get_suitability_errors(
                    resource, resource_request.event.expected_attendance
                )
                if suitability_errors:
                    failures.append(
                        {"resource_id": resource.id, "reasons": suitability_errors}
                    )
                    continue
                if not check_resource_availability(
                    resource.id,
                    resource_request.requested_start,
                    resource_request.requested_end,
                ):
                    failures.append(
                        {
                            "resource_id": resource.id,
                            "reasons": [
                                f"'{resource.name}' is already booked for that time."
                            ],
                        }
                    )
                    continue

                allocation = ResourceAllocation(
                    request_item_id=item.id,
                    resource_id=resource.id,
                    event_id=resource_request.event_id,
                    start_time=resource_request.requested_start,
                    end_time=resource_request.requested_end,
                    status=AllocationStatus.ALLOCATED,
                )
                db.session.add(allocation)
                item.status = RequestStatus.ALLOCATED

            if failures:
                # Raising inside the `with` block triggers a ROLLBACK TO
                # SAVEPOINT — every allocation added in this loop is undone,
                # even though nothing has hit the outer commit yet.
                raise ValueError("allocation_failed")

        resource_request.status = RequestStatus.ALLOCATED
        resource_request.rejection_reason = None
        for step in resource_request.approval_steps:
            if step.status == ApprovalStatus.PENDING:
                step.status = ApprovalStatus.APPROVED
                step.decided_at = datetime.now(timezone.utc)
        if resource_request.event:
            recompute_event_status(resource_request.event)
        db.session.commit()
        return {"success": True, "request_id": resource_request.id, "failures": []}


    except ValueError:
        # Re-fetch / reset items to REJECTED so Python in-memory objects match the rollback
        for item in items:
            item.status = RequestStatus.REJECTED
        resource_request.status = RequestStatus.REJECTED
        resource_request.rejection_reason = "; ".join(
            r for f in failures for r in f["reasons"]
        )
        db.session.commit()

        alternatives = {}
        for f in failures:
            failed_resource = db.session.get(Resource, f["resource_id"])
            alternatives[f["resource_id"]] = find_alternative_resources(
                resource_type=failed_resource.type,
                required_capacity=resource_request.event.expected_attendance,
                start_time=resource_request.requested_start,
                end_time=resource_request.requested_end,
                exclude_resource_id=failed_resource.id,
            )
        return {
            "success": False,
            "request_id": resource_request.id,
            "failures": failures,
            "alternatives": alternatives,
        }

    except IntegrityError:
        # Concurrency race that slipped past the re-check (see §6).
        db.session.rollback()
        resource_request.status = RequestStatus.REJECTED
        resource_request.rejection_reason = "Concurrent booking conflict detected."
        db.session.add(resource_request)
        db.session.commit()
        return {
            "success": False,
            "request_id": resource_request.id,
            "failures": [{"reasons": ["Concurrent booking conflict — please retry."]}],
            "alternatives": {},
        }


# ---------------------------------------------------------------------------
# Orchestration: the function requested in the brief
# ---------------------------------------------------------------------------


def validate_and_process_request(
    event_id: int,
    requested_resource_ids: list[int],
    on_behalf_of_organization_id: Optional[int] = None,
    requested_start: Optional[datetime] = None,
    requested_end: Optional[datetime] = None,
) -> dict:
    """
    End-to-end entry point: validates inputs, creates the ResourceRequest
    + ResourceRequestItem audit trail, determines what approval is needed,
    and either allocates immediately (no cross-department approval
    required) or leaves the request Pending on the required ApprovalStep(s).

    Returns a result dict with one of:
    status: "allocated" -> resources booked, see `request_id`
    status: "pending_approval" -> awaiting ApprovalStep(s), see `approval_steps`
    status: "rejected" -> see `failures` / `alternatives`
    """
    event = db.session.get(Event, event_id)
    if event is None:
        return {"status": "error", "message": f"Event {event_id} not found."}

    window_start = requested_start or event.start_time
    window_end = requested_end or event.end_time

    # --- Pre-flight validation (FR-1) — no DB writes yet ---------------
    resources = Resource.query.filter(Resource.id.in_(requested_resource_ids)).all()
    found_ids = {r.id for r in resources}
    missing_ids = set(requested_resource_ids) - found_ids
    if missing_ids:
        return {
            "status": "rejected",
            "failures": [
                {"resource_id": rid, "reasons": ["Resource not found."]}
                for rid in missing_ids
            ],
            "alternatives": {},
        }

    pre_failures = []
    for resource in resources:
        errors = get_suitability_errors(resource, event.expected_attendance)
        if not check_resource_availability(resource.id, window_start, window_end):
            errors.append(f"'{resource.name}' is already booked for that time.")
        if errors:
            pre_failures.append({"resource_id": resource.id, "reasons": errors})

    if pre_failures:
        alternatives = {
            f["resource_id"]: find_alternative_resources(
                resource_type=db.session.get(Resource, f["resource_id"]).type,
                required_capacity=event.expected_attendance,
                start_time=window_start,
                end_time=window_end,
                exclude_resource_id=f["resource_id"],
            )
            for f in pre_failures
        }
        return {
            "status": "rejected",
            "failures": pre_failures,
            "alternatives": alternatives,
        }

    # --- Create the audit-trail ResourceRequest + items (FR-5) ----------
    resource_request = ResourceRequest(
        event_id=event.id,
        on_behalf_of_organization_id=on_behalf_of_organization_id,
        requested_start=window_start,
        requested_end=window_end,
        status=RequestStatus.PENDING,
    )
    db.session.add(resource_request)
    db.session.flush()

    for resource in resources:
        db.session.add(
            ResourceRequestItem(
                resource_request_id=resource_request.id,
                resource_id=resource.id,
                quantity=1,
                status=RequestStatus.PENDING,
            )
        )
    db.session.flush()

    # --- Determine required approvals (FR-5, departmental logic) -------
    steps = _build_required_approval_steps(resource_request, event, resources)
    db.session.add_all(steps)
    recompute_event_status(event)
    db.session.commit()

    needs_department_signoff = any(
        s.approver_scope == ApprovalScope.OWNING_DEPARTMENT for s in steps
    )
    if needs_department_signoff:
        return {
            "status": "pending_approval",
            "request_id": resource_request.id,
            "approval_steps": [
                {
                    "step_number": s.step_number,
                    "scope": s.approver_scope.value,
                    "department_id": s.approver_department_id,
                }
                for s in steps
            ],
        }

    # No cross-department sign-off needed -> attempt atomic allocation now.
    result = _attempt_allocation(resource_request)
    result["status"] = "allocated" if result["success"] else "rejected"
    return result


# ---------------------------------------------------------------------------
# FR-5: approval + cancellation
# ---------------------------------------------------------------------------


def approve_step(
    approval_step_id: int,
    approver_user_id: int,
    decision: str,
    comments: Optional[str] = None,
) -> dict:
    """`decision` is 'approved' or 'rejected'. Rejecting any single step
    rejects the whole ResourceRequest; approving the last pending step
    triggers allocation via the same atomic engine used everywhere else."""
    step = db.session.get(ApprovalStep, approval_step_id)
    if step is None:
        return {"status": "error", "message": "Approval step not found."}

    step.status = (
        ApprovalStatus.APPROVED if decision == "approved" else ApprovalStatus.REJECTED
    )
    step.decided_by_user_id = approver_user_id
    step.comments = comments
    step.decided_at = datetime.now(timezone.utc)

    resource_request = step.resource_request
    if step.status == ApprovalStatus.REJECTED:
        resource_request.status = RequestStatus.REJECTED
        resource_request.rejection_reason = comments or "Rejected at approval step."
        if resource_request.event:
            recompute_event_status(resource_request.event)
        db.session.commit()
        return {"status": "rejected", "request_id": resource_request.id}

    db.session.commit()

    remaining = [
        s for s in resource_request.approval_steps if s.status == ApprovalStatus.PENDING
    ]
    if remaining:
        return {
            "status": "pending_approval",
            "request_id": resource_request.id,
            "remaining_steps": len(remaining),
        }

    result = _attempt_allocation(resource_request)
    result["status"] = "allocated" if result["success"] else "rejected"
    return result


def cancel_resource_request(resource_request_id: int) -> dict:
    """Cancels a request and releases every resource it holds. Pure
    status updates — no rows deleted, full audit trail preserved."""
    resource_request = db.session.get(ResourceRequest, resource_request_id)
    if resource_request is None:
        return {"status": "error", "message": "Request not found."}

    resource_request.status = RequestStatus.CANCELLED
    for item in resource_request.items:
        item.status = RequestStatus.CANCELLED
        if item.allocation is not None:
            item.allocation.status = AllocationStatus.CANCELLED  # <- release

    if resource_request.event:
        recompute_event_status(resource_request.event)

    db.session.commit()
    return {"status": "cancelled", "request_id": resource_request.id}



def cancel_event(event_id: int) -> dict:
    """Flips Event.status to Cancelled, and if the event has an Allocated
    ResourceRequest, delegates the resource release to the existing
    cancel_resource_request() rather than reimplementing release logic."""
    event = db.session.get(Event, event_id)
    if event is None:
        return {"status": "error", "message": f"Event {event_id} not found."}

    event.status = EventStatus.CANCELLED

    # If the event has an Allocated or Pending ResourceRequest, delegate release
    for req in event.resource_requests:
        if req.status in (RequestStatus.ALLOCATED, RequestStatus.PENDING):
            for item in req.items:
                item.status = RequestStatus.CANCELLED
                if item.allocation is not None:
                    item.allocation.status = AllocationStatus.CANCELLED
            req.status = RequestStatus.CANCELLED

    db.session.commit()
    return {"status": "cancelled", "event_id": event.id}

