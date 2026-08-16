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


def login(client, email="admin@college.edu", password="admin123"):
    client.post("/logout", follow_redirects=True)
    return client.post(
        "/login",
        data={"email": email, "password": password},
        follow_redirects=True,
    )


def test_resource_list_role_filtering(client, sample_user, admin_user, sample_dept):
    # Create 1 active and 1 inactive resource
    active_res = Resource(
        name="Active Auditorium A",
        type=ResourceType.AUDITORIUM,
        capacity=200,
        is_active=True,
        owning_department_id=sample_dept.id,
    )
    inactive_res = Resource(
        name="Inactive Auditorium B",
        type=ResourceType.AUDITORIUM,
        capacity=150,
        is_active=False,
        owning_department_id=sample_dept.id,
    )
    db.session.add_all([active_res, inactive_res])
    db.session.commit()

    # Organizer sees only active
    login(client, sample_user.email, "password123")
    res_org = client.get("/resources")
    assert res_org.status_code == 200
    content_org = res_org.get_data(as_text=True)
    assert "Active Auditorium A" in content_org
    assert "Inactive Auditorium B" not in content_org

    # Admin sees both active and inactive
    login(client, admin_user.email, "admin123")
    res_admin = client.get("/resources")
    assert res_admin.status_code == 200
    content_admin = res_admin.get_data(as_text=True)
    assert "Active Auditorium A" in content_admin
    assert "Inactive Auditorium B" in content_admin


def test_non_admin_gets_403_on_mutating_routes(client, sample_user, sample_dept):
    login(client, sample_user.email, "password123")

    res = Resource(
        name="Sample Lab",
        type=ResourceType.LABORATORY,
        capacity=30,
        is_active=True,
        owning_department_id=sample_dept.id,
    )
    db.session.add(res)
    db.session.commit()

    assert client.get("/resources/new").status_code == 403
    assert client.post("/resources/new", data={"name": "New Res", "type": "Projector"}).status_code == 403
    assert client.get(f"/resources/{res.id}/edit").status_code == 403
    assert client.post(f"/resources/{res.id}/edit", data={"name": "Updated Res", "type": "Laboratory"}).status_code == 403
    assert client.post(f"/resources/{res.id}/toggle-active").status_code == 403


def test_create_resource_rejects_duplicate_name_and_type_with_flash(client, admin_user, sample_dept):
    login(client, admin_user.email, "admin123")

    # First creation
    res1 = client.post(
        "/resources/new",
        data={
            "name": "Central Projector 1",
            "type": "Projector",
            "owning_department_id": str(sample_dept.id),
            "is_active": "y",
        },
        follow_redirects=True,
    )
    assert res1.status_code == 200
    assert Resource.query.filter_by(name="Central Projector 1", type=ResourceType.PROJECTOR.value).count() == 1

    # Second creation with duplicate (name, type) -> must flash error, not raise 500
    res2 = client.post(
        "/resources/new",
        data={
            "name": "Central Projector 1",
            "type": "Projector",
            "owning_department_id": str(sample_dept.id),
            "is_active": "y",
        },
        follow_redirects=True,
    )
    assert res2.status_code == 200
    content2 = res2.get_data(as_text=True)
    assert "already exists" in content2
    assert Resource.query.filter_by(name="Central Projector 1", type=ResourceType.PROJECTOR.value).count() == 1


def test_capacity_exempt_types_saved_as_none_capacity(client, admin_user):
    login(client, admin_user.email, "admin123")

    response = client.post(
        "/resources/new",
        data={
            "name": "Ceiling Mic 1",
            "type": "Microphone",
            "capacity": "50",  # should be ignored/forced to None for Microphone
            "is_active": "y",
        },
        follow_redirects=True,
    )
    assert response.status_code == 200
    mic = Resource.query.filter_by(name="Ceiling Mic 1").first()
    assert mic is not None
    assert mic.capacity is None


def test_deactivating_resource_with_future_allocation_leaves_allocation_untouched(
    client, admin_user, sample_user, sample_dept
):
    login(client, admin_user.email, "admin123")

    res = Resource(
        name="Booked Auditorium",
        type=ResourceType.AUDITORIUM,
        capacity=200,
        is_active=True,
        owning_department_id=sample_dept.id,
    )
    db.session.add(res)
    db.session.commit()

    future_start = datetime.now() + timedelta(days=5)
    future_end = future_start + timedelta(hours=3)

    event = Event(
        name="Future Workshop",
        organizer_id=sample_user.id,
        hosting_department_id=sample_dept.id,
        expected_attendance=100,
        start_time=future_start,
        end_time=future_end,
        status=EventStatus.APPROVED,
    )
    db.session.add(event)
    db.session.commit()

    req = ResourceRequest(
        event_id=event.id,
        requested_start=future_start,
        requested_end=future_end,
        status=RequestStatus.ALLOCATED,
    )
    db.session.add(req)
    db.session.flush()

    item = ResourceRequestItem(
        resource_request_id=req.id,
        resource_id=res.id,
        quantity=1,
        status=RequestStatus.ALLOCATED,
    )
    db.session.add(item)
    db.session.flush()

    alloc = ResourceAllocation(
        request_item_id=item.id,
        resource_id=res.id,
        event_id=event.id,
        start_time=future_start,
        end_time=future_end,
        status=AllocationStatus.ALLOCATED,
    )
    db.session.add(alloc)
    db.session.commit()

    # Toggle active to False
    toggle_res = client.post(f"/resources/{res.id}/toggle-active", follow_redirects=True)
    assert toggle_res.status_code == 200

    db.session.refresh(res)
    assert res.is_active is False

    # Check that existing allocation was NOT cancelled
    db.session.refresh(alloc)
    assert alloc.status == AllocationStatus.ALLOCATED


def test_deactivated_resource_excluded_from_by_type_query(client, sample_user, sample_dept):
    login(client, sample_user.email, "password123")

    active_mic = Resource(
        name="Wireless Mic 1",
        type=ResourceType.MICROPHONE,
        capacity=None,
        is_active=True,
        owning_department_id=sample_dept.id,
    )
    inactive_mic = Resource(
        name="Broken Mic 2",
        type=ResourceType.MICROPHONE,
        capacity=None,
        is_active=False,
        owning_department_id=sample_dept.id,
    )
    db.session.add_all([active_mic, inactive_mic])
    db.session.commit()

    res = client.get("/resources/by-type/Microphone")
    assert res.status_code == 200
    data = res.get_json()
    names = [r["name"] for r in data["resources"]]
    assert "Wireless Mic 1" in names
    assert "Broken Mic 2" not in names
