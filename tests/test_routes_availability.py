from datetime import datetime, timedelta
import pytest

from app.extensions import db
from app.models import (
    AllocationStatus,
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


def test_availability_checker_page_renders(client, sample_user, sample_dept):
    login(client, sample_user.email, "password123")
    res = client.get("/availability")
    assert res.status_code == 200
    content = res.get_data(as_text=True)
    assert "Resource Availability Checker" in content
    assert "Day Schedule Timeline" in content


def test_availability_check_json_overlap_and_adjacent(client, sample_user, sample_dept):
    """
    Tests T8 & T9 scenarios via AJAX /availability/check:
    - Existing booking: 10:00 - 14:00 (Allocated)
    - Check overlapping 12:00 - 16:00 -> available: False
    - Check adjacent non-overlapping 14:00 - 16:00 -> available: True
    - Check adjacent non-overlapping 08:00 - 10:00 -> available: True
    """
    login(client, sample_user.email, "password123")

    auditorium = Resource(
        name="Auditorium A",
        type=ResourceType.AUDITORIUM,
        capacity=200,
        is_active=True,
        owning_department_id=sample_dept.id,
    )
    event = Event(
        name="Morning Symposium",
        organizer_id=sample_user.id,
        hosting_department_id=sample_dept.id,
        expected_attendance=100,
        start_time=datetime(2026, 9, 20, 10, 0),
        end_time=datetime(2026, 9, 20, 14, 0),
        status=EventStatus.APPROVED,
    )
    db.session.add_all([auditorium, event])
    db.session.commit()

    req = ResourceRequest(
        event_id=event.id,
        requested_start=datetime(2026, 9, 20, 10, 0),
        requested_end=datetime(2026, 9, 20, 14, 0),
        status=RequestStatus.ALLOCATED,
    )
    db.session.add(req)
    db.session.flush()

    item = ResourceRequestItem(
        resource_request_id=req.id,
        resource_id=auditorium.id,
        quantity=1,
        status=RequestStatus.ALLOCATED,
    )
    db.session.add(item)
    db.session.flush()

    alloc = ResourceAllocation(
        request_item_id=item.id,
        resource_id=auditorium.id,
        event_id=event.id,
        start_time=datetime(2026, 9, 20, 10, 0),
        end_time=datetime(2026, 9, 20, 14, 0),
        status=AllocationStatus.ALLOCATED,
    )
    db.session.add(alloc)
    db.session.commit()

    # 1. Overlapping window: 12:00 - 16:00 -> must return available: False
    res_overlap = client.get(
        f"/availability/check?resource_id={auditorium.id}&start=2026-09-20T12:00&end=2026-09-20T16:00"
    )
    assert res_overlap.status_code == 200
    data_overlap = res_overlap.get_json()
    assert data_overlap["available"] is False
    assert data_overlap["conflicting_window"] is not None

    # 2. Adjacent following window: 14:00 - 16:00 -> must return available: True (strict inequality)
    res_adj_after = client.get(
        f"/availability/check?resource_id={auditorium.id}&start=2026-09-20T14:00&end=2026-09-20T16:00"
    )
    assert res_adj_after.status_code == 200
    data_adj_after = res_adj_after.get_json()
    assert data_adj_after["available"] is True
    assert data_adj_after["conflicting_window"] is None

    # 3. Adjacent preceding window: 08:00 - 10:00 -> must return available: True
    res_adj_before = client.get(
        f"/availability/check?resource_id={auditorium.id}&start=2026-09-20T08:00&end=2026-09-20T10:00"
    )
    assert res_adj_before.status_code == 200
    data_adj_before = res_adj_before.get_json()
    assert data_adj_before["available"] is True
    assert data_adj_before["conflicting_window"] is None


def test_availability_check_is_strictly_read_only(client, sample_user, sample_dept):
    """
    Asserts that repeatedly querying /availability/check produces ZERO mutations
    to the database (no rows created or modified in Event, ResourceRequest, ResourceAllocation, etc.).
    """
    login(client, sample_user.email, "password123")

    auditorium = Resource(
        name="Auditorium B",
        type=ResourceType.AUDITORIUM,
        capacity=300,
        is_active=True,
        owning_department_id=sample_dept.id,
    )
    db.session.add(auditorium)
    db.session.commit()

    # Capture initial row counts
    events_count_before = Event.query.count()
    requests_count_before = ResourceRequest.query.count()
    items_count_before = ResourceRequestItem.query.count()
    allocations_count_before = ResourceAllocation.query.count()
    resources_count_before = Resource.query.count()

    # Execute several read checks
    for _ in range(5):
        res1 = client.get(
            f"/availability/check?resource_id={auditorium.id}&start=2026-09-20T10:00&end=2026-09-20T14:00"
        )
        assert res1.status_code == 200
        assert res1.get_json()["available"] is True

        res2 = client.get(
            f"/availability/timeline-data?resource_id={auditorium.id}&date=2026-09-20"
        )
        assert res2.status_code == 200

    # Assert completely unchanged database state
    assert Event.query.count() == events_count_before
    assert ResourceRequest.query.count() == requests_count_before
    assert ResourceRequestItem.query.count() == items_count_before
    assert ResourceAllocation.query.count() == allocations_count_before
    assert Resource.query.count() == resources_count_before
