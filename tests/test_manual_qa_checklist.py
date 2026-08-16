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
    Organization,
    OrganizationMembership,
    OrganizationPosition,
    OrganizationType,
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


# 1. Create an event with negative attendance -> rejected with a clear message, no crash
def test_qa_item_1_negative_attendance(client, sample_user, sample_dept):
    login(client, sample_user.email, "password123")
    res = client.post(
        "/events/new",
        data={
            "name": "Negative Attendance Event",
            "hosting_department_id": str(sample_dept.id),
            "expected_attendance": "-10",
            "start_time": "2026-09-20T10:00",
            "end_time": "2026-09-20T12:00",
        },
        follow_redirects=True,
    )
    assert res.status_code == 200
    content = res.get_data(as_text=True)
    assert "at least 1" in content or "Expected attendance" in content
    assert Event.query.filter_by(name="Negative Attendance Event").first() is None


# 2. Create an event with end before start -> rejected
def test_qa_item_2_end_before_start(client, sample_user, sample_dept):
    login(client, sample_user.email, "password123")
    res = client.post(
        "/events/new",
        data={
            "name": "Time Travel Event",
            "hosting_department_id": str(sample_dept.id),
            "expected_attendance": "50",
            "start_time": "2026-09-20T14:00",
            "end_time": "2026-09-20T10:00",
        },
        follow_redirects=True,
    )
    assert res.status_code == 200
    content = res.get_data(as_text=True)
    assert "End time must be strictly after start time" in content
    assert Event.query.filter_by(name="Time Travel Event").first() is None


# 3. Request 3 resources where 1 is inactive -> all 3 rejected, zero allocated, alternatives shown for the inactive one
def test_qa_item_3_inactive_resource_rejection(client, sample_user, sample_dept):
    login(client, sample_user.email, "password123")
    event = Event(
        name="QA Inactive Resource Event",
        organizer_id=sample_user.id,
        hosting_department_id=sample_dept.id,
        expected_attendance=50,
        start_time=datetime(2026, 9, 21, 10, 0),
        end_time=datetime(2026, 9, 21, 12, 0),
        status=EventStatus.APPROVED,
    )
    res_active1 = Resource(
        name="Active Hall A",
        type=ResourceType.AUDITORIUM,
        capacity=100,
        is_active=True,
        owning_department_id=sample_dept.id,
    )
    res_active2 = Resource(
        name="Active Projector B",
        type=ResourceType.PROJECTOR,
        capacity=None,
        is_active=True,
        owning_department_id=sample_dept.id,
    )
    res_inactive = Resource(
        name="Broken Mic C",
        type=ResourceType.MICROPHONE,
        capacity=None,
        is_active=False,
        owning_department_id=sample_dept.id,
    )
    res_alt_mic = Resource(
        name="Working Mic D",
        type=ResourceType.MICROPHONE,
        capacity=None,
        is_active=True,
        owning_department_id=sample_dept.id,
    )
    db.session.add_all([event, res_active1, res_active2, res_inactive, res_alt_mic])
    db.session.commit()

    res = client.post(
        f"/events/{event.id}/requests/new",
        data={
            "requested_start": "2026-09-21T10:00",
            "requested_end": "2026-09-21T12:00",
            "resource_ids": [str(res_active1.id), str(res_active2.id), str(res_inactive.id)],
        },
        follow_redirects=True,
    )
    assert res.status_code == 200
    content = res.get_data(as_text=True)
    assert "Broken Mic C" in content
    assert "inactive and cannot be booked" in content
    # Assert zero allocations written
    assert ResourceAllocation.query.count() == 0
    # Assert alternatives shown for broken mic
    assert "Working Mic D" in content


# 4. Request a hall smaller than expected attendance -> rejected, alternatives shown, smallest-suitable-first
def test_qa_item_4_capacity_shortfall(client, sample_user, sample_dept):
    login(client, sample_user.email, "password123")
    event = Event(
        name="Large Conference",
        organizer_id=sample_user.id,
        hosting_department_id=sample_dept.id,
        expected_attendance=250,
        start_time=datetime(2026, 9, 22, 10, 0),
        end_time=datetime(2026, 9, 22, 14, 0),
        status=EventStatus.APPROVED,
    )
    small_hall = Resource(
        name="Small Room",
        type=ResourceType.AUDITORIUM,
        capacity=100,
        is_active=True,
        owning_department_id=sample_dept.id,
    )
    big_hall = Resource(
        name="Grand Hall",
        type=ResourceType.AUDITORIUM,
        capacity=300,
        is_active=True,
        owning_department_id=sample_dept.id,
    )
    db.session.add_all([event, small_hall, big_hall])
    db.session.commit()

    res = client.post(
        f"/events/{event.id}/requests/new",
        data={
            "requested_start": "2026-09-22T10:00",
            "requested_end": "2026-09-22T14:00",
            "resource_ids": [str(small_hall.id)],
        },
        follow_redirects=True,
    )
    assert res.status_code == 200
    content = res.get_data(as_text=True)
    assert "below the expected attendance" in content
    assert "Grand Hall" in content
    assert ResourceAllocation.query.count() == 0


# 5. Book Auditorium 10:00–14:00, then request 12:00–16:00 -> rejected (overlap)
# 6. Book Auditorium 10:00–14:00, then request 14:00–16:00 -> allowed (adjacent)
def test_qa_items_5_and_6_overlap_and_adjacent(client, sample_user, sample_dept):
    login(client, sample_user.email, "password123")
    auditorium = Resource(
        name="Central Auditorium",
        type=ResourceType.AUDITORIUM,
        capacity=200,
        is_active=True,
        owning_department_id=sample_dept.id,
    )
    event1 = Event(
        name="Event 1",
        organizer_id=sample_user.id,
        hosting_department_id=sample_dept.id,
        expected_attendance=100,
        start_time=datetime(2026, 9, 23, 10, 0),
        end_time=datetime(2026, 9, 23, 14, 0),
        status=EventStatus.APPROVED,
    )
    event2 = Event(
        name="Event 2",
        organizer_id=sample_user.id,
        hosting_department_id=sample_dept.id,
        expected_attendance=100,
        start_time=datetime(2026, 9, 23, 12, 0),
        end_time=datetime(2026, 9, 23, 16, 0),
        status=EventStatus.APPROVED,
    )
    event3 = Event(
        name="Event 3",
        organizer_id=sample_user.id,
        hosting_department_id=sample_dept.id,
        expected_attendance=100,
        start_time=datetime(2026, 9, 23, 14, 0),
        end_time=datetime(2026, 9, 23, 16, 0),
        status=EventStatus.APPROVED,
    )
    db.session.add_all([auditorium, event1, event2, event3])
    db.session.commit()

    # Allocate Event 1: 10:00 - 14:00
    res1 = client.post(
        f"/events/{event1.id}/requests/new",
        data={
            "requested_start": "2026-09-23T10:00",
            "requested_end": "2026-09-23T14:00",
            "resource_ids": [str(auditorium.id)],
        },
        follow_redirects=True,
    )
    assert res1.status_code == 200
    assert ResourceAllocation.query.filter_by(event_id=event1.id).count() == 1

    # Request Event 2: 12:00 - 16:00 (overlaps) -> rejected
    res2 = client.post(
        f"/events/{event2.id}/requests/new",
        data={
            "requested_start": "2026-09-23T12:00",
            "requested_end": "2026-09-23T16:00",
            "resource_ids": [str(auditorium.id)],
        },
        follow_redirects=True,
    )
    assert res2.status_code == 200
    assert "already booked for that time" in res2.get_data(as_text=True)
    assert ResourceAllocation.query.filter_by(event_id=event2.id).count() == 0

    # Request Event 3: 14:00 - 16:00 (adjacent) -> allowed
    res3 = client.post(
        f"/events/{event3.id}/requests/new",
        data={
            "requested_start": "2026-09-23T14:00",
            "requested_end": "2026-09-23T16:00",
            "resource_ids": [str(auditorium.id)],
        },
        follow_redirects=True,
    )
    assert res3.status_code == 200
    assert ResourceAllocation.query.filter_by(event_id=event3.id).count() == 1


# 7. Cross-department resource request -> extra ApprovalStep appears, allocation withheld until both steps approved
# 8. Reject one of two approval steps -> whole request rejected, no allocation
def test_qa_items_7_and_8_cross_dept_and_rejection(client, admin_user, sample_user, sample_dept, other_dept):
    login(client, sample_user.email, "password123")
    mech_lab = Resource(
        name="Robotics Rig",
        type=ResourceType.LABORATORY,
        capacity=30,
        is_active=True,
        owning_department_id=other_dept.id,
    )
    event = Event(
        name="Robotics Workshop",
        organizer_id=sample_user.id,
        hosting_department_id=sample_dept.id,
        expected_attendance=20,
        start_time=datetime(2026, 9, 24, 10, 0),
        end_time=datetime(2026, 9, 24, 12, 0),
        status=EventStatus.APPROVED,
    )
    db.session.add_all([mech_lab, event])
    db.session.commit()

    # Submit cross-department request
    client.post(
        f"/events/{event.id}/requests/new",
        data={
            "requested_start": "2026-09-24T10:00",
            "requested_end": "2026-09-24T12:00",
            "resource_ids": [str(mech_lab.id)],
        },
        follow_redirects=True,
    )

    req = ResourceRequest.query.filter_by(event_id=event.id).first()
    assert req.status == RequestStatus.PENDING
    assert len(req.approval_steps) == 2
    assert ResourceAllocation.query.count() == 0

    # Reject step 1 as admin
    login(client, admin_user.email, "admin123")
    db.session.refresh(req)
    step1 = req.approval_steps[0]
    client.post(
        f"/approvals/{step1.id}/decide",
        data={"decision": "rejected", "comments": "Conflict with internal curriculum"},
        follow_redirects=True,
    )

    db.session.refresh(req)
    assert req.status == RequestStatus.REJECTED
    assert ResourceAllocation.query.count() == 0


# 9. Cancel an allocated request -> resource immediately bookable again for that slot
def test_qa_item_9_cancel_and_rebook(client, sample_user, sample_dept):
    login(client, sample_user.email, "password123")
    res = Resource(
        name="Multipurpose Hall",
        type=ResourceType.AUDITORIUM,
        capacity=100,
        is_active=True,
        owning_department_id=sample_dept.id,
    )
    event1 = Event(
        name="Booking A",
        organizer_id=sample_user.id,
        hosting_department_id=sample_dept.id,
        expected_attendance=50,
        start_time=datetime(2026, 9, 25, 10, 0),
        end_time=datetime(2026, 9, 25, 12, 0),
        status=EventStatus.APPROVED,
    )
    event2 = Event(
        name="Booking B",
        organizer_id=sample_user.id,
        hosting_department_id=sample_dept.id,
        expected_attendance=50,
        start_time=datetime(2026, 9, 25, 10, 0),
        end_time=datetime(2026, 9, 25, 12, 0),
        status=EventStatus.APPROVED,
    )
    db.session.add_all([res, event1, event2])
    db.session.commit()

    # Allocate Booking A
    client.post(
        f"/events/{event1.id}/requests/new",
        data={
            "requested_start": "2026-09-25T10:00",
            "requested_end": "2026-09-25T12:00",
            "resource_ids": [str(res.id)],
        },
        follow_redirects=True,
    )
    req1 = ResourceRequest.query.filter_by(event_id=event1.id).first()
    assert req1.status == RequestStatus.ALLOCATED

    # Cancel Booking A
    client.post(f"/requests/{req1.id}/cancel", follow_redirects=True)
    db.session.refresh(req1)
    assert req1.status == RequestStatus.CANCELLED
    db.session.refresh(event1)
    assert event1.status == EventStatus.PENDING

    # Now Allocate Booking B in the exact same slot -> succeeds
    res_b = client.post(
        f"/events/{event2.id}/requests/new",
        data={
            "requested_start": "2026-09-25T10:00",
            "requested_end": "2026-09-25T12:00",
            "resource_ids": [str(res.id)],
        },
        follow_redirects=True,
    )
    assert res_b.status_code == 200
    req2 = ResourceRequest.query.filter_by(event_id=event2.id).first()
    assert req2.status == RequestStatus.ALLOCATED
    assert ResourceAllocation.query.filter_by(event_id=event2.id, status=AllocationStatus.ALLOCATED).count() == 1


# 10. Deactivate a resource that has a future allocation -> warning shown, existing allocation untouched, but it can no longer be newly requested
def test_qa_item_10_deactivate_booked_resource(client, admin_user, sample_user, sample_dept):
    login(client, sample_user.email, "password123")
    res = Resource(
        name="Active Hall X",
        type=ResourceType.AUDITORIUM,
        capacity=100,
        is_active=True,
        owning_department_id=sample_dept.id,
    )
    event1 = Event(
        name="Future Booked Event",
        organizer_id=sample_user.id,
        hosting_department_id=sample_dept.id,
        expected_attendance=50,
        start_time=datetime(2026, 9, 26, 10, 0),
        end_time=datetime(2026, 9, 26, 12, 0),
        status=EventStatus.APPROVED,
    )
    event2 = Event(
        name="New Event Attempting Book",
        organizer_id=sample_user.id,
        hosting_department_id=sample_dept.id,
        expected_attendance=50,
        start_time=datetime(2026, 9, 27, 10, 0),
        end_time=datetime(2026, 9, 27, 12, 0),
        status=EventStatus.APPROVED,
    )
    db.session.add_all([res, event1, event2])
    db.session.commit()

    # Allocate on Event 1
    client.post(
        f"/events/{event1.id}/requests/new",
        data={
            "requested_start": "2026-09-26T10:00",
            "requested_end": "2026-09-26T12:00",
            "resource_ids": [str(res.id)],
        },
        follow_redirects=True,
    )
    alloc = ResourceAllocation.query.filter_by(event_id=event1.id).first()
    assert alloc.status == AllocationStatus.ALLOCATED

    # Admin deactivates Hall X
    login(client, admin_user.email, "admin123")
    res_list = client.get("/resources")
    assert "Active Hall X" in res_list.get_data(as_text=True)

    client.post(f"/resources/{res.id}/toggle-active", follow_redirects=True)
    db.session.refresh(res)
    assert res.is_active is False

    # Existing allocation untouched
    db.session.refresh(alloc)
    assert alloc.status == AllocationStatus.ALLOCATED

    # New request attempting to book Hall X fails with inactive error
    login(client, sample_user.email, "password123")
    res_new = client.post(
        f"/events/{event2.id}/requests/new",
        data={
            "requested_start": "2026-09-27T10:00",
            "requested_end": "2026-09-27T12:00",
            "resource_ids": [str(res.id)],
        },
        follow_redirects=True,
    )
    assert res_new.status_code == 200
    assert "inactive and cannot be booked" in res_new.get_data(as_text=True)
