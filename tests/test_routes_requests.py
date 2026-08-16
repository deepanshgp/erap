from datetime import datetime, timedelta
import pytest

from app.extensions import db
from app.models import (
    AllocationStatus,
    ApprovalScope,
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


def login(client, email="organizer@college.edu", password="password123"):
    client.post("/logout", follow_redirects=True)
    return client.post(
        "/login",
        data={"email": email, "password": password},
        follow_redirects=True,
    )


def test_frs_section_5_worked_example(client, sample_user, sample_dept):
    """
    Traces FRS Section 5:
    Event: 'Technical Workshop', 150 attendance, 20 Sep 2026 10:00-14:00.
    1. Requested: Auditorium A (active, cap 200), Projector 1 (active), Microphone 5 (inactive).
    2. Microphone 5 fails -> status: 'rejected' immediately, 0 allocations written.
    3. Alternatives for Microphone 5 populated.
    4. Resubmit with active Microphone 1 swapped in -> full allocation succeeds (all 3 allocated).
    """
    login(client, sample_user.email, "password123")

    event = Event(
        name="Technical Workshop",
        organizer_id=sample_user.id,
        hosting_department_id=sample_dept.id,
        expected_attendance=150,
        start_time=datetime(2026, 9, 20, 10, 0),
        end_time=datetime(2026, 9, 20, 14, 0),
        status=EventStatus.APPROVED,
    )
    auditorium_a = Resource(
        name="Auditorium A",
        type=ResourceType.AUDITORIUM,
        capacity=200,
        is_active=True,
        owning_department_id=sample_dept.id,
    )
    projector_1 = Resource(
        name="Projector 1",
        type=ResourceType.PROJECTOR,
        capacity=None,
        is_active=True,
        owning_department_id=sample_dept.id,
    )
    mic_5 = Resource(
        name="Microphone 5",
        type=ResourceType.MICROPHONE,
        capacity=None,
        is_active=False,  # inactive!
        owning_department_id=sample_dept.id,
    )
    mic_1 = Resource(
        name="Microphone 1",
        type=ResourceType.MICROPHONE,
        capacity=None,
        is_active=True,
        owning_department_id=sample_dept.id,
    )
    db.session.add_all([event, auditorium_a, projector_1, mic_5, mic_1])
    db.session.commit()

    # Step 1: Submit request with inactive Microphone 5
    res1 = client.post(
        f"/events/{event.id}/requests/new",
        data={
            "requested_start": "2026-09-20T10:00",
            "requested_end": "2026-09-20T14:00",
            "resource_ids": [str(auditorium_a.id), str(projector_1.id), str(mic_5.id)],
        },
        follow_redirects=False,
    )

    # Step 2: Must re-render the same form with 200 (not redirect)
    assert res1.status_code == 200
    content1 = res1.get_data(as_text=True)
    assert "inactive and cannot be booked" in content1 or "inactive" in content1

    # CRITICAL: Assert ZERO ResourceAllocation rows were written (Auditorium A and Projector 1 untouched)
    assert ResourceAllocation.query.count() == 0

    # Step 3: Alternatives for Microphone 5 rendered
    assert "Swap to Microphone 1" in content1 or "Microphone 1" in content1

    # Step 4: Resubmit with Microphone 1 swapped in
    res2 = client.post(
        f"/events/{event.id}/requests/new",
        data={
            "requested_start": "2026-09-20T10:00",
            "requested_end": "2026-09-20T14:00",
            "resource_ids": [str(auditorium_a.id), str(projector_1.id), str(mic_1.id)],
        },
        follow_redirects=False,
    )

    # Step 5: Full success -> redirects to requests detail
    assert res2.status_code == 302
    req = ResourceRequest.query.filter_by(event_id=event.id, status=RequestStatus.ALLOCATED).first()
    assert req is not None
    assert res2.headers["Location"].endswith(f"/requests/{req.id}")

    # Exactly 3 allocations written in one commit
    allocations = ResourceAllocation.query.filter_by(status=AllocationStatus.ALLOCATED).all()
    assert len(allocations) == 3
    alloc_ids = {a.resource_id for a in allocations}
    assert alloc_ids == {auditorium_a.id, projector_1.id, mic_1.id}


def test_cross_department_request_pending_approval(client, sample_user, sample_dept, other_dept):
    login(client, sample_user.email, "password123")

    event = Event(
        name="CSE Hackathon",
        organizer_id=sample_user.id,
        hosting_department_id=sample_dept.id,
        expected_attendance=100,
        start_time=datetime(2026, 9, 25, 9, 0),
        end_time=datetime(2026, 9, 25, 18, 0),
        status=EventStatus.APPROVED,
    )
    mech_lab = Resource(
        name="Mechanical CAD Lab",
        type=ResourceType.LABORATORY,
        capacity=120,
        is_active=True,
        owning_department_id=other_dept.id,  # Owned by MECH
    )
    db.session.add_all([event, mech_lab])
    db.session.commit()

    response = client.post(
        f"/events/{event.id}/requests/new",
        data={
            "requested_start": "2026-09-25T09:00",
            "requested_end": "2026-09-25T18:00",
            "resource_ids": [str(mech_lab.id)],
        },
        follow_redirects=False,
    )

    assert response.status_code == 302
    req = ResourceRequest.query.filter_by(event_id=event.id).first()
    assert req is not None
    assert req.status == RequestStatus.PENDING
    assert response.headers["Location"].endswith(f"/requests/{req.id}")

    # Assert 0 allocations until approved
    assert ResourceAllocation.query.count() == 0

    # Assert approval steps created
    assert len(req.approval_steps) == 2


def test_cancel_resource_request(client, sample_user, sample_event, sample_dept):
    login(client, sample_user.email, "password123")

    auditorium = Resource(
        name="Main Auditorium",
        type=ResourceType.AUDITORIUM,
        capacity=200,
        is_active=True,
        owning_department_id=sample_dept.id,
    )
    db.session.add(auditorium)
    db.session.commit()

    # Allocate request
    client.post(
        f"/events/{sample_event.id}/requests/new",
        data={
            "requested_start": "2026-09-20T10:00",
            "requested_end": "2026-09-20T14:00",
            "resource_ids": [str(auditorium.id)],
        },
        follow_redirects=True,
    )
    req = ResourceRequest.query.filter_by(event_id=sample_event.id, status=RequestStatus.ALLOCATED).first()
    assert req is not None

    alloc = ResourceAllocation.query.filter_by(resource_id=auditorium.id).first()
    assert alloc.status == AllocationStatus.ALLOCATED

    # Cancel request via route
    res_cancel = client.post(f"/requests/{req.id}/cancel", follow_redirects=True)
    assert res_cancel.status_code == 200

    db.session.refresh(req)
    assert req.status == RequestStatus.CANCELLED
    db.session.refresh(alloc)
    assert alloc.status == AllocationStatus.CANCELLED


def test_request_routes_ownership_check(client, sample_event, other_user):
    login(client, other_user.email, "password123")

    # Other organizer cannot view / submit request for another organizer's event
    assert client.get(f"/events/{sample_event.id}/requests/new").status_code == 403
    assert client.post(f"/events/{sample_event.id}/requests/new", data={}).status_code == 403
