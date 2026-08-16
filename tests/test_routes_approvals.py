from datetime import datetime, timedelta
import pytest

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


def login(client, email="admin@college.edu", password="admin123"):
    client.post("/logout", follow_redirects=True)
    return client.post(
        "/login",
        data={"email": email, "password": password},
        follow_redirects=True,
    )


def test_cross_department_multi_step_approval_success(
    client, admin_user, sample_user, sample_dept, other_dept
):
    """
    Tests T18 workflow via HTTP routes:
    1. Cross-department request created (CSE Event requesting MECH Lab).
    2. 2 approval steps created (InstituteAdmin, OwningDepartment: MECH).
    3. Allocation withheld (0 allocations).
    4. Approve Step 1 -> status: pending_approval, awaiting 1 more step.
    5. Approve Step 2 -> status: allocated, ResourceAllocation written.
    """
    login(client, admin_user.email, "admin123")

    event = Event(
        name="Interdisciplinary Workshop",
        organizer_id=sample_user.id,
        hosting_department_id=sample_dept.id,  # CSE
        expected_attendance=50,
        start_time=datetime(2026, 9, 28, 10, 0),
        end_time=datetime(2026, 9, 28, 14, 0),
        status=EventStatus.APPROVED,
    )
    mech_lab = Resource(
        name="Mechanical Testing Lab",
        type=ResourceType.LABORATORY,
        capacity=60,
        is_active=True,
        owning_department_id=other_dept.id,  # MECH
    )
    db.session.add_all([event, mech_lab])
    db.session.commit()

    # Submit request
    client.post(
        f"/events/{event.id}/requests/new",
        data={
            "requested_start": "2026-09-28T10:00",
            "requested_end": "2026-09-28T14:00",
            "resource_ids": [str(mech_lab.id)],
        },
        follow_redirects=False,
    )

    req = ResourceRequest.query.filter_by(event_id=event.id).first()
    assert req is not None
    assert req.status == RequestStatus.PENDING

    # Assert 2 steps created
    steps = ApprovalStep.query.filter_by(resource_request_id=req.id).order_by(ApprovalStep.step_number.asc()).all()
    assert len(steps) == 2
    assert ResourceAllocation.query.filter_by(resource_id=mech_lab.id).count() == 0

    # Approvals queue page renders both steps for Admin
    res_queue = client.get("/approvals")
    assert res_queue.status_code == 200
    queue_content = res_queue.get_data(as_text=True)
    assert "REQ-" in queue_content
    assert "Mechanical Testing Lab" in queue_content

    # Decide Step 1: Approve
    res_step1 = client.post(
        f"/approvals/{steps[0].id}/decide",
        data={"decision": "approved", "comments": "Admin approved"},
        follow_redirects=True,
    )
    assert res_step1.status_code == 200
    assert "awaiting 1 more step" in res_step1.get_data(as_text=True)

    db.session.refresh(req)
    assert req.status == RequestStatus.PENDING
    assert ResourceAllocation.query.filter_by(resource_id=mech_lab.id).count() == 0

    # Decide Step 2: Approve
    res_step2 = client.post(
        f"/approvals/{steps[1].id}/decide",
        data={"decision": "approved", "comments": "Mech Dept approved"},
        follow_redirects=True,
    )
    assert res_step2.status_code == 200
    assert "Approved and allocated" in res_step2.get_data(as_text=True)

    db.session.refresh(req)
    assert req.status == RequestStatus.ALLOCATED

    # Now ResourceAllocation row is written
    alloc = ResourceAllocation.query.filter_by(resource_id=mech_lab.id, status=AllocationStatus.ALLOCATED).first()
    assert alloc is not None


def test_reject_one_step_of_multi_step_approval(
    client, admin_user, sample_user, sample_dept, other_dept
):
    """
    Tests T19 workflow via HTTP routes:
    Rejecting one step of a multi-step approval rejects the whole request and allocates nothing.
    """
    login(client, admin_user.email, "admin123")

    event = Event(
        name="Joint Project Review",
        organizer_id=sample_user.id,
        hosting_department_id=sample_dept.id,
        expected_attendance=50,
        start_time=datetime(2026, 9, 29, 10, 0),
        end_time=datetime(2026, 9, 29, 14, 0),
        status=EventStatus.APPROVED,
    )
    mech_lab = Resource(
        name="Special Machine Lab",
        type=ResourceType.LABORATORY,
        capacity=60,
        is_active=True,
        owning_department_id=other_dept.id,
    )
    db.session.add_all([event, mech_lab])
    db.session.commit()

    # Submit request
    client.post(
        f"/events/{event.id}/requests/new",
        data={
            "requested_start": "2026-09-29T10:00",
            "requested_end": "2026-09-29T14:00",
            "resource_ids": [str(mech_lab.id)],
        },
        follow_redirects=False,
    )

    req = ResourceRequest.query.filter_by(event_id=event.id).first()
    steps = ApprovalStep.query.filter_by(resource_request_id=req.id).all()

    # Reject step 1 with comments
    res_reject = client.post(
        f"/approvals/{steps[0].id}/decide",
        data={"decision": "rejected", "comments": "Lab undergoing scheduled maintenance."},
        follow_redirects=True,
    )
    assert res_reject.status_code == 200

    db.session.refresh(req)
    assert req.status == RequestStatus.REJECTED
    assert "maintenance" in req.rejection_reason

    db.session.refresh(event)
    assert event.status == EventStatus.REJECTED

    # Zero allocations
    assert ResourceAllocation.query.filter_by(resource_id=mech_lab.id).count() == 0



def test_non_admin_unauthorized_scope_gets_403_on_decide(
    client, sample_user, other_user, other_dept, sample_dept
):
    """Non-admin user cannot decide an InstituteAdmin step or another department's step."""
    event = Event(
        name="CSE Event",
        organizer_id=sample_user.id,
        hosting_department_id=sample_dept.id,
        expected_attendance=50,
        start_time=datetime(2026, 9, 30, 10, 0),
        end_time=datetime(2026, 9, 30, 14, 0),
        status=EventStatus.APPROVED,
    )
    db.session.add(event)
    db.session.commit()

    req = ResourceRequest(
        event_id=event.id,
        requested_start=event.start_time,
        requested_end=event.end_time,
        status=RequestStatus.PENDING,
    )
    db.session.add(req)
    db.session.flush()

    admin_step = ApprovalStep(
        resource_request_id=req.id,
        step_number=1,
        approver_scope=ApprovalScope.INSTITUTE_ADMIN,
        status=ApprovalStatus.PENDING,
    )
    db.session.add(admin_step)
    db.session.commit()

    # other_user (Organizer in other_dept) tries to decide InstituteAdmin step -> 403
    login(client, other_user.email, "password123")
    res = client.post(
        f"/approvals/{admin_step.id}/decide",
        data={"decision": "approved", "comments": "Unauthorized approval"},
    )
    assert res.status_code == 403
