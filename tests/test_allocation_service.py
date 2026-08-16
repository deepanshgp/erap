from datetime import datetime, timedelta
from unittest.mock import patch
import pytest
from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.models import (
    AllocationStatus,
    ApprovalScope,
    ApprovalStatus,
    ApprovalStep,
    Department,
    Event,
    EventStatus,
    RequestStatus,
    Resource,
    ResourceAllocation,
    ResourceRequest,
    ResourceRequestItem,
    ResourceType,
    User,
    UserRole,
)
from app.services.allocation_service import (
    _attempt_allocation,
    _build_required_approval_steps,
    _requires_owning_department_approval,
    approve_step,
    cancel_event,
    cancel_resource_request,
    check_resource_availability,
    find_alternative_resources,
    get_suitability_errors,
    validate_and_process_request,
)


# ---------------------------------------------------------------------------
# Test Plan T1 - T21 per FRS Section 7
# ---------------------------------------------------------------------------


def test_t1_negative_attendance(app_context, sample_user, sample_dept):
    """T1: Negative attendance must be rejected at Event creation (CHECK + validator)."""
    with pytest.raises((ValueError, IntegrityError)):
        event = Event(
            name="Negative Attendance Event",
            organizer_id=sample_user.id,
            hosting_department_id=sample_dept.id,
            expected_attendance=-5,
            start_time=datetime(2026, 9, 20, 10, 0),
            end_time=datetime(2026, 9, 20, 14, 0),
            status=EventStatus.DRAFT,
        )
        db.session.add(event)
        db.session.commit()
    db.session.rollback()


def test_t2_end_before_start(app_context, sample_user, sample_dept):
    """T2: End before start must be rejected at creation (FR-1.2)."""
    with pytest.raises((ValueError, IntegrityError)):
        event = Event(
            name="End Before Start Event",
            organizer_id=sample_user.id,
            hosting_department_id=sample_dept.id,
            expected_attendance=50,
            start_time=datetime(2026, 9, 20, 10, 0),
            end_time=datetime(2026, 9, 20, 9, 0),
            status=EventStatus.DRAFT,
        )
        db.session.add(event)
        db.session.commit()
    db.session.rollback()


def test_t3_end_equals_start(app_context, sample_user, sample_dept):
    """T3: End equals start must be rejected (start < end is strict, FR-1.2)."""
    with pytest.raises((ValueError, IntegrityError)):
        event = Event(
            name="Equal Times Event",
            organizer_id=sample_user.id,
            hosting_department_id=sample_dept.id,
            expected_attendance=50,
            start_time=datetime(2026, 9, 20, 10, 0),
            end_time=datetime(2026, 9, 20, 10, 0),
            status=EventStatus.DRAFT,
        )
        db.session.add(event)
        db.session.commit()
    db.session.rollback()


def test_t4_inactive_resource(app_context, sample_event, sample_dept):
    """T4: Inactive resource requested -> Pre-flight failure, no allocation (FR-1.3)."""
    inactive_mic = Resource(
        name="Broken Microphone",
        type=ResourceType.MICROPHONE,
        capacity=None,
        is_active=False,
        owning_department_id=sample_dept.id,
    )
    db.session.add(inactive_mic)
    db.session.commit()

    result = validate_and_process_request(sample_event.id, [inactive_mic.id])
    assert result["status"] == "rejected"
    assert len(result["failures"]) == 1
    assert result["failures"][0]["resource_id"] == inactive_mic.id
    assert any("inactive" in r for r in result["failures"][0]["reasons"])
    assert ResourceAllocation.query.count() == 0


def test_t5_capacity_below_attendance(app_context, sample_user, sample_dept):
    """T5: Capacity below attendance -> Pre-flight failure listing the shortfall (FR-1.4)."""
    large_event = Event(
        name="Large Conference",
        organizer_id=sample_user.id,
        hosting_department_id=sample_dept.id,
        expected_attendance=200,
        start_time=datetime(2026, 9, 20, 10, 0),
        end_time=datetime(2026, 9, 20, 14, 0),
        status=EventStatus.APPROVED,
    )
    small_hall = Resource(
        name="Small Seminar Hall",
        type=ResourceType.AUDITORIUM,
        capacity=100,
        is_active=True,
        owning_department_id=sample_dept.id,
    )
    db.session.add_all([large_event, small_hall])
    db.session.commit()

    result = validate_and_process_request(large_event.id, [small_hall.id])
    assert result["status"] == "rejected"
    assert len(result["failures"]) == 1
    assert result["failures"][0]["resource_id"] == small_hall.id
    assert any("below the expected attendance" in r for r in result["failures"][0]["reasons"])
    assert ResourceAllocation.query.count() == 0


def test_t6_capacity_exactly_equal(app_context, sample_user, sample_dept):
    """T6: Capacity exactly equal (attendance=150, capacity=150) -> Allowed (>=, not >) (FR-1.4)."""
    exact_event = Event(
        name="Exact Attendance Workshop",
        organizer_id=sample_user.id,
        hosting_department_id=sample_dept.id,
        expected_attendance=150,
        start_time=datetime(2026, 9, 20, 10, 0),
        end_time=datetime(2026, 9, 20, 14, 0),
        status=EventStatus.APPROVED,
    )
    exact_hall = Resource(
        name="Exact Capacity Hall",
        type=ResourceType.AUDITORIUM,
        capacity=150,
        is_active=True,
        owning_department_id=sample_dept.id,
    )
    db.session.add_all([exact_event, exact_hall])
    db.session.commit()

    result = validate_and_process_request(exact_event.id, [exact_hall.id])
    assert result["status"] == "allocated"
    assert result["success"] is True
    assert ResourceAllocation.query.filter_by(
        resource_id=exact_hall.id, status=AllocationStatus.ALLOCATED
    ).count() == 1


def test_t7_capacity_exempt_type(app_context, sample_user, sample_dept):
    """T7: Capacity-exempt type (Projector with capacity=None) for attendance=300 -> Allowed (FR-1.4)."""
    huge_event = Event(
        name="Massive Gala",
        organizer_id=sample_user.id,
        hosting_department_id=sample_dept.id,
        expected_attendance=300,
        start_time=datetime(2026, 9, 20, 10, 0),
        end_time=datetime(2026, 9, 20, 14, 0),
        status=EventStatus.APPROVED,
    )
    projector = Resource(
        name="HD Projector",
        type=ResourceType.PROJECTOR,
        capacity=None,
        is_active=True,
        owning_department_id=sample_dept.id,
    )
    db.session.add_all([huge_event, projector])
    db.session.commit()

    result = validate_and_process_request(huge_event.id, [projector.id])
    assert result["status"] == "allocated"
    assert result["success"] is True


def test_t8_direct_overlap(app_context, sample_event, sample_user, sample_dept):
    """T8: Direct overlap (Existing 10:00-14:00, new 12:00-16:00) -> Rejected - conflict (FR-2)."""
    auditorium = Resource(
        name="Main Auditorium",
        type=ResourceType.AUDITORIUM,
        capacity=300,
        is_active=True,
        owning_department_id=sample_dept.id,
    )
    db.session.add(auditorium)
    db.session.commit()

    # First request: 10:00 - 14:00 allocated
    res1 = validate_and_process_request(
        sample_event.id,
        [auditorium.id],
        requested_start=datetime(2026, 9, 20, 10, 0),
        requested_end=datetime(2026, 9, 20, 14, 0),
    )
    assert res1["status"] == "allocated"

    # Second event: 12:00 - 16:00
    event2 = Event(
        name="Overlapping Event",
        organizer_id=sample_user.id,
        hosting_department_id=sample_dept.id,
        expected_attendance=100,
        start_time=datetime(2026, 9, 20, 12, 0),
        end_time=datetime(2026, 9, 20, 16, 0),
        status=EventStatus.APPROVED,
    )
    db.session.add(event2)
    db.session.commit()

    res2 = validate_and_process_request(
        event2.id,
        [auditorium.id],
        requested_start=datetime(2026, 9, 20, 12, 0),
        requested_end=datetime(2026, 9, 20, 16, 0),
    )
    assert res2["status"] == "rejected"
    assert any("already booked" in r for r in res2["failures"][0]["reasons"])


def test_t9_adjacent_non_overlapping(app_context, sample_event, sample_user, sample_dept):
    """T9: Adjacent, non-overlapping (Existing 10:00-14:00, new 14:00-16:00) -> Allowed (FR-2)."""
    auditorium = Resource(
        name="Main Auditorium",
        type=ResourceType.AUDITORIUM,
        capacity=300,
        is_active=True,
        owning_department_id=sample_dept.id,
    )
    db.session.add(auditorium)
    db.session.commit()

    res1 = validate_and_process_request(
        sample_event.id,
        [auditorium.id],
        requested_start=datetime(2026, 9, 20, 10, 0),
        requested_end=datetime(2026, 9, 20, 14, 0),
    )
    assert res1["status"] == "allocated"

    event2 = Event(
        name="Adjacent Event",
        organizer_id=sample_user.id,
        hosting_department_id=sample_dept.id,
        expected_attendance=100,
        start_time=datetime(2026, 9, 20, 14, 0),
        end_time=datetime(2026, 9, 20, 16, 0),
        status=EventStatus.APPROVED,
    )
    db.session.add(event2)
    db.session.commit()

    res2 = validate_and_process_request(
        event2.id,
        [auditorium.id],
        requested_start=datetime(2026, 9, 20, 14, 0),
        requested_end=datetime(2026, 9, 20, 16, 0),
    )
    assert res2["status"] == "allocated"
    assert res2["success"] is True


def test_t10_fully_contained_overlap(app_context, sample_event, sample_user, sample_dept):
    """T10: Fully contained overlap (Existing 10:00-14:00, new 11:00-12:00) -> Rejected (FR-2)."""
    auditorium = Resource(
        name="Main Auditorium",
        type=ResourceType.AUDITORIUM,
        capacity=300,
        is_active=True,
        owning_department_id=sample_dept.id,
    )
    db.session.add(auditorium)
    db.session.commit()

    res1 = validate_and_process_request(
        sample_event.id,
        [auditorium.id],
        requested_start=datetime(2026, 9, 20, 10, 0),
        requested_end=datetime(2026, 9, 20, 14, 0),
    )
    assert res1["status"] == "allocated"

    event2 = Event(
        name="Contained Event",
        organizer_id=sample_user.id,
        hosting_department_id=sample_dept.id,
        expected_attendance=50,
        start_time=datetime(2026, 9, 20, 11, 0),
        end_time=datetime(2026, 9, 20, 12, 0),
        status=EventStatus.APPROVED,
    )
    db.session.add(event2)
    db.session.commit()

    res2 = validate_and_process_request(
        event2.id,
        [auditorium.id],
        requested_start=datetime(2026, 9, 20, 11, 0),
        requested_end=datetime(2026, 9, 20, 12, 0),
    )
    assert res2["status"] == "rejected"


def test_t11_cancelled_booking_ignored(app_context, sample_event, sample_user, sample_dept):
    """T11: Cancelled booking ignored -> Allowed, cancelled rows don't block (FR-2, FR-5)."""
    auditorium = Resource(
        name="Main Auditorium",
        type=ResourceType.AUDITORIUM,
        capacity=300,
        is_active=True,
        owning_department_id=sample_dept.id,
    )
    db.session.add(auditorium)
    db.session.commit()

    res1 = validate_and_process_request(
        sample_event.id,
        [auditorium.id],
        requested_start=datetime(2026, 9, 20, 10, 0),
        requested_end=datetime(2026, 9, 20, 14, 0),
    )
    assert res1["status"] == "allocated"

    # Cancel first request
    cancel_res = cancel_resource_request(res1["request_id"])
    assert cancel_res["status"] == "cancelled"

    # Now new request for the same slot
    event2 = Event(
        name="Replacement Event",
        organizer_id=sample_user.id,
        hosting_department_id=sample_dept.id,
        expected_attendance=100,
        start_time=datetime(2026, 9, 20, 10, 0),
        end_time=datetime(2026, 9, 20, 14, 0),
        status=EventStatus.APPROVED,
    )
    db.session.add(event2)
    db.session.commit()

    res2 = validate_and_process_request(
        event2.id,
        [auditorium.id],
        requested_start=datetime(2026, 9, 20, 10, 0),
        requested_end=datetime(2026, 9, 20, 14, 0),
    )
    assert res2["status"] == "allocated"
    assert res2["success"] is True


def test_t12_partial_multi_resource_failure(app_context, sample_event, sample_dept):
    """
    T12: Partial multi-resource failure (Auditorium + Projector available, Mic unavailable).
    Zero resources allocated; Auditorium & Projector remain free (never written to ResourceAllocation).
    """
    auditorium = Resource(
        name="Auditorium A",
        type=ResourceType.AUDITORIUM,
        capacity=200,
        is_active=True,
        owning_department_id=sample_dept.id,
    )
    projector = Resource(
        name="Projector 1",
        type=ResourceType.PROJECTOR,
        capacity=None,
        is_active=True,
        owning_department_id=sample_dept.id,
    )
    inactive_mic = Resource(
        name="Microphone 5",
        type=ResourceType.MICROPHONE,
        capacity=None,
        is_active=False,
        owning_department_id=sample_dept.id,
    )
    db.session.add_all([auditorium, projector, inactive_mic])
    db.session.commit()

    res = validate_and_process_request(
        sample_event.id, [auditorium.id, projector.id, inactive_mic.id]
    )
    assert res["status"] == "rejected"

    # Assert that passed resources (auditorium, projector) were NEVER written to ResourceAllocation
    allocations = ResourceAllocation.query.all()
    assert len(allocations) == 0
    assert check_resource_availability(auditorium.id, sample_event.start_time, sample_event.end_time) is True
    assert check_resource_availability(projector.id, sample_event.start_time, sample_event.end_time) is True


def test_t13_full_multi_resource_success(app_context, sample_event, sample_dept):
    """T13: Full multi-resource success -> All 3 ResourceAllocation rows written in one commit (FR-3)."""
    auditorium = Resource(
        name="Auditorium A",
        type=ResourceType.AUDITORIUM,
        capacity=200,
        is_active=True,
        owning_department_id=sample_dept.id,
    )
    projector = Resource(
        name="Projector 1",
        type=ResourceType.PROJECTOR,
        capacity=None,
        is_active=True,
        owning_department_id=sample_dept.id,
    )
    mic = Resource(
        name="Microphone 1",
        type=ResourceType.MICROPHONE,
        capacity=None,
        is_active=True,
        owning_department_id=sample_dept.id,
    )
    db.session.add_all([auditorium, projector, mic])
    db.session.commit()

    res = validate_and_process_request(
        sample_event.id, [auditorium.id, projector.id, mic.id]
    )
    assert res["status"] == "allocated"
    assert res["success"] is True

    allocations = ResourceAllocation.query.filter_by(status=AllocationStatus.ALLOCATED).all()
    assert len(allocations) == 3
    allocated_resource_ids = {a.resource_id for a in allocations}
    assert allocated_resource_ids == {auditorium.id, projector.id, mic.id}


def test_t14_alternative_suggested_on_capacity_failure(app_context, sample_event, sample_dept):
    """
    T14: Alternative suggested on capacity failure:
    Requested hall too small -> Returns active, available, same-type halls meeting capacity, smallest-first (FR-4).
    """
    # sample_event has expected_attendance = 150
    too_small_hall = Resource(
        name="Small Hall",
        type=ResourceType.AUDITORIUM,
        capacity=100,
        is_active=True,
        owning_department_id=sample_dept.id,
    )
    hall_large = Resource(
        name="Large Hall",
        type=ResourceType.AUDITORIUM,
        capacity=300,
        is_active=True,
        owning_department_id=sample_dept.id,
    )
    hall_medium = Resource(
        name="Medium Hall",
        type=ResourceType.AUDITORIUM,
        capacity=200,
        is_active=True,
        owning_department_id=sample_dept.id,
    )
    hall_tiny = Resource(
        name="Tiny Hall",
        type=ResourceType.AUDITORIUM,
        capacity=50,
        is_active=True,
        owning_department_id=sample_dept.id,
    )
    db.session.add_all([too_small_hall, hall_large, hall_medium, hall_tiny])
    db.session.commit()

    res = validate_and_process_request(sample_event.id, [too_small_hall.id])
    assert res["status"] == "rejected"
    assert too_small_hall.id in res["alternatives"]
    alts = res["alternatives"][too_small_hall.id]

    # Must return Medium Hall (200) then Large Hall (300) - smallest first; Tiny Hall (50) excluded
    assert len(alts) == 2
    assert alts[0].id == hall_medium.id
    assert alts[1].id == hall_large.id


def test_t15_alternative_excludes_the_failed_resource_itself(app_context, sample_event, sample_dept):
    """T15: Alternative excludes the failed resource itself (FR-4)."""
    hall1 = Resource(
        name="Hall 1",
        type=ResourceType.AUDITORIUM,
        capacity=200,
        is_active=True,
        owning_department_id=sample_dept.id,
    )
    hall2 = Resource(
        name="Hall 2",
        type=ResourceType.AUDITORIUM,
        capacity=250,
        is_active=True,
        owning_department_id=sample_dept.id,
    )
    db.session.add_all([hall1, hall2])
    db.session.commit()

    # Pre-book hall1 so it fails availability
    res1 = validate_and_process_request(sample_event.id, [hall1.id])
    assert res1["status"] == "allocated"

    # Now attempt booking hall1 again for another event in same time slot
    event2 = Event(
        name="Second Event",
        organizer_id=sample_event.organizer_id,
        hosting_department_id=sample_dept.id,
        expected_attendance=150,
        start_time=sample_event.start_time,
        end_time=sample_event.end_time,
        status=EventStatus.APPROVED,
    )
    db.session.add(event2)
    db.session.commit()

    res2 = validate_and_process_request(event2.id, [hall1.id])
    assert res2["status"] == "rejected"
    alts = res2["alternatives"][hall1.id]
    alt_ids = [r.id for r in alts]
    assert hall1.id not in alt_ids
    assert hall2.id in alt_ids


def test_t16_no_alternatives_exist(app_context, sample_event, sample_dept):
    """T16: No alternatives exist -> Empty list returned, not an error (FR-4)."""
    small_hall = Resource(
        name="Small Hall",
        type=ResourceType.AUDITORIUM,
        capacity=50,
        is_active=True,
        owning_department_id=sample_dept.id,
    )
    db.session.add(small_hall)
    db.session.commit()

    res = validate_and_process_request(sample_event.id, [small_hall.id])
    assert res["status"] == "rejected"
    assert small_hall.id in res["alternatives"]
    assert res["alternatives"][small_hall.id] == []


def test_t17_same_department_resource_no_extra_approval(app_context, sample_event, sample_dept):
    """
    T17: Same-department resource, no extra approval (FR-5).
    Event and resource share hosting_department_id -> Only InstituteAdmin step created; allocates immediately.
    """
    same_dept_res = Resource(
        name="CSE Lab 1",
        type=ResourceType.LABORATORY,
        capacity=200,
        is_active=True,
        owning_department_id=sample_dept.id,
    )
    db.session.add(same_dept_res)
    db.session.commit()

    res = validate_and_process_request(sample_event.id, [same_dept_res.id])
    assert res["status"] == "allocated"
    assert res["success"] is True

    # Check approval steps
    steps = ApprovalStep.query.filter_by(resource_request_id=res["request_id"]).all()
    assert len(steps) == 1
    assert steps[0].approver_scope == ApprovalScope.INSTITUTE_ADMIN


def test_t18_cross_department_resource(app_context, sample_event, other_dept):
    """
    T18: Cross-department resource (FR-5).
    Resource's department != event's hosting department -> Additional OwningDepartment ApprovalStep created;
    allocation withheld until approved.
    """
    mech_res = Resource(
        name="Mech Workshop",
        type=ResourceType.LABORATORY,
        capacity=200,
        is_active=True,
        owning_department_id=other_dept.id,
    )
    db.session.add(mech_res)
    db.session.commit()

    res = validate_and_process_request(sample_event.id, [mech_res.id])
    assert res["status"] == "pending_approval"
    assert "approval_steps" in res
    assert len(res["approval_steps"]) == 2

    # Verify steps: 1 InstituteAdmin, 1 OwningDepartment for MECH
    scopes = {s["scope"] for s in res["approval_steps"]}
    assert scopes == {"InstituteAdmin", "OwningDepartment"}

    # Allocation withheld
    assert ResourceAllocation.query.filter_by(status=AllocationStatus.ALLOCATED).count() == 0


def test_t19_one_approval_step_rejected(app_context, sample_event, other_dept, admin_user):
    """
    T19: Multi-step approval, one step rejected (FR-5).
    Entire ResourceRequest -> Rejected, no allocation, regardless of other steps' status.
    """
    mech_res = Resource(
        name="Mech Workshop",
        type=ResourceType.LABORATORY,
        capacity=200,
        is_active=True,
        owning_department_id=other_dept.id,
    )
    db.session.add(mech_res)
    db.session.commit()

    res = validate_and_process_request(sample_event.id, [mech_res.id])
    assert res["status"] == "pending_approval"

    steps = ApprovalStep.query.filter_by(resource_request_id=res["request_id"]).all()
    assert len(steps) == 2

    # Reject step 1
    step_to_reject = steps[0]
    decision_res = approve_step(step_to_reject.id, admin_user.id, "rejected", "Department conflict")
    assert decision_res["status"] == "rejected"

    # ResourceRequest must be REJECTED
    req = db.session.get(ResourceRequest, res["request_id"])
    assert req.status == RequestStatus.REJECTED
    assert req.rejection_reason == "Department conflict"

    # Event status must transition to REJECTED
    db.session.refresh(sample_event)
    assert sample_event.status == EventStatus.REJECTED

    # No allocations
    assert ResourceAllocation.query.filter_by(status=AllocationStatus.ALLOCATED).count() == 0


def test_t20_cancellation_releases_resource(app_context, sample_event, sample_dept, sample_user):
    """
    T20: Cancellation releases resource (FR-5).
    Allocated request cancelled -> ResourceAllocation.status -> Cancelled;
    Event status transitions back to PENDING; resource immediately bookable again for that slot.
    """
    auditorium = Resource(
        name="Auditorium A",
        type=ResourceType.AUDITORIUM,
        capacity=200,
        is_active=True,
        owning_department_id=sample_dept.id,
    )
    db.session.add(auditorium)
    db.session.commit()

    res = validate_and_process_request(sample_event.id, [auditorium.id])
    assert res["status"] == "allocated"
    db.session.refresh(sample_event)
    assert sample_event.status == EventStatus.APPROVED

    alloc = ResourceAllocation.query.filter_by(resource_id=auditorium.id).first()
    assert alloc.status == AllocationStatus.ALLOCATED

    # Cancel request
    cancel_res = cancel_resource_request(res["request_id"])
    assert cancel_res["status"] == "cancelled"

    db.session.refresh(alloc)
    assert alloc.status == AllocationStatus.CANCELLED

    # Check event status transitioned from APPROVED to PENDING (so organizer can re-request)
    db.session.refresh(sample_event)
    assert sample_event.status == EventStatus.PENDING

    # Check resource is immediately bookable
    assert check_resource_availability(
        auditorium.id, sample_event.start_time, sample_event.end_time
    ) is True


def test_event_status_with_mixed_allocated_and_pending_requests(app_context, sample_event, sample_dept, other_dept):
    """
    When an event has one allocated request and a new request is submitted (pending approval),
    the event's status goes to PENDING. When the pending request is cancelled, it goes back to APPROVED.
    """
    auditorium = Resource(
        name="Auditorium Mixed",
        type=ResourceType.AUDITORIUM,
        capacity=200,
        is_active=True,
        owning_department_id=sample_dept.id,
    )
    mech_lab = Resource(
        name="Mech Lab Mixed",
        type=ResourceType.LABORATORY,
        capacity=200,
        is_active=True,
        owning_department_id=other_dept.id,
    )
    db.session.add_all([auditorium, mech_lab])
    db.session.commit()

    # Request 1: Same dept -> Immediately Allocated -> Event becomes APPROVED
    res1 = validate_and_process_request(sample_event.id, [auditorium.id])
    assert res1["status"] == "allocated"
    db.session.refresh(sample_event)
    assert sample_event.status == EventStatus.APPROVED

    # Request 2: Cross dept -> Needs approval -> Event goes to PENDING
    res2 = validate_and_process_request(sample_event.id, [mech_lab.id])
    assert res2["status"] == "pending_approval"
    db.session.refresh(sample_event)
    assert sample_event.status == EventStatus.PENDING

    # Cancel Request 2 -> Only Allocated Request 1 remains -> Event goes back to APPROVED
    cancel_res2 = cancel_resource_request(res2["request_id"])
    assert cancel_res2["status"] == "cancelled"
    db.session.refresh(sample_event)
    assert sample_event.status == EventStatus.APPROVED




def test_t21_concurrent_double_submit(app_context, sample_event, sample_dept):
    """
    T21: Concurrent double-submit race condition (FR-3, §6).

    Note on SQLite concurrency testing:
    True multi-connection concurrency is hard to simulate deterministically in a single-process
    in-memory SQLite test. We simulate the write-time race by testing both:
    1) Savepoint re-check failure: when a resource is allocated between pre-flight check and
       _attempt_allocation write time, _attempt_allocation rejects the second request cleanly.
    2) IntegrityError handling: when a concurrent insert raises IntegrityError during commit/savepoint,
       _attempt_allocation catches IntegrityError, rolls back cleanly, and sets status to REJECTED.
    """
    auditorium = Resource(
        name="Auditorium A",
        type=ResourceType.AUDITORIUM,
        capacity=200,
        is_active=True,
        owning_department_id=sample_dept.id,
    )
    db.session.add(auditorium)
    db.session.commit()

    # Create request 1
    req1 = ResourceRequest(
        event_id=sample_event.id,
        requested_start=sample_event.start_time,
        requested_end=sample_event.end_time,
        status=RequestStatus.PENDING,
    )
    db.session.add(req1)
    db.session.flush()
    item1 = ResourceRequestItem(
        resource_request_id=req1.id,
        resource_id=auditorium.id,
        quantity=1,
        status=RequestStatus.PENDING,
    )
    db.session.add(item1)
    db.session.commit()

    # Create request 2 for same resource and slot
    req2 = ResourceRequest(
        event_id=sample_event.id,
        requested_start=sample_event.start_time,
        requested_end=sample_event.end_time,
        status=RequestStatus.PENDING,
    )
    db.session.add(req2)
    db.session.flush()
    item2 = ResourceRequestItem(
        resource_request_id=req2.id,
        resource_id=auditorium.id,
        quantity=1,
        status=RequestStatus.PENDING,
    )
    db.session.add(item2)
    db.session.commit()

    # First attempt succeeds
    res1 = _attempt_allocation(req1)
    assert res1["success"] is True
    assert req1.status == RequestStatus.ALLOCATED

    # Second attempt encounters the re-check failure in _attempt_allocation and is rejected
    res2 = _attempt_allocation(req2)
    assert res2["success"] is False
    assert req2.status == RequestStatus.REJECTED
    assert "already booked" in req2.rejection_reason

    # Test the IntegrityError catch branch in _attempt_allocation
    req3 = ResourceRequest(
        event_id=sample_event.id,
        requested_start=sample_event.start_time + timedelta(days=1),
        requested_end=sample_event.end_time + timedelta(days=1),
        status=RequestStatus.PENDING,
    )
    db.session.add(req3)
    db.session.flush()
    item3 = ResourceRequestItem(
        resource_request_id=req3.id,
        resource_id=auditorium.id,
        quantity=1,
        status=RequestStatus.PENDING,
    )
    db.session.add(item3)
    db.session.commit()

    with patch.object(
        db.session,
        "commit",
        side_effect=[IntegrityError("mock", "params", "orig"), None],
    ):
        res3 = _attempt_allocation(req3)
        assert res3["success"] is False
        assert "Concurrent booking conflict" in res3["failures"][0]["reasons"][0]
        assert req3.status == RequestStatus.REJECTED
        assert req3.rejection_reason == "Concurrent booking conflict detected."


def test_cancel_event(app_context, sample_event, sample_dept):
    """Test cancel_event flips Event.status to Cancelled and cancels associated allocated requests."""
    auditorium = Resource(
        name="Auditorium A",
        type=ResourceType.AUDITORIUM,
        capacity=200,
        is_active=True,
        owning_department_id=sample_dept.id,
    )
    db.session.add(auditorium)
    db.session.commit()

    res = validate_and_process_request(sample_event.id, [auditorium.id])
    assert res["status"] == "allocated"

    cancel_res = cancel_event(sample_event.id)
    assert cancel_res["status"] == "cancelled"
    assert cancel_res["event_id"] == sample_event.id

    db.session.refresh(sample_event)
    assert sample_event.status == EventStatus.CANCELLED

    alloc = ResourceAllocation.query.filter_by(resource_id=auditorium.id).first()
    assert alloc.status == AllocationStatus.CANCELLED
