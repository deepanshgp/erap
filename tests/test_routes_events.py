from datetime import datetime, timedelta
import pytest
from app.extensions import db
from app.models import Event, EventStatus, Resource, ResourceAllocation, ResourceType, AllocationStatus


def login(client, email="organizer@college.edu", password="password123"):
    client.post("/logout", follow_redirects=True)
    return client.post(
        "/login",
        data={"email": email, "password": password},
        follow_redirects=True,
    )


def test_dashboard_renders_for_logged_in_user(client, sample_user, sample_event):
    login(client, sample_user.email, "password123")
    response = client.get("/")
    assert response.status_code == 200
    content = response.get_data(as_text=True)
    assert "Operations Dashboard" in content
    assert sample_event.name in content


def test_events_list_page_and_status_filter(client, sample_user, sample_dept):
    login(client, sample_user.email, "password123")

    # Create two events with different statuses
    draft_event = Event(
        name="Draft Event Unique",
        organizer_id=sample_user.id,
        hosting_department_id=sample_dept.id,
        expected_attendance=50,
        start_time=datetime(2026, 9, 21, 10, 0),
        end_time=datetime(2026, 9, 21, 12, 0),
        status=EventStatus.DRAFT,
    )
    approved_event = Event(
        name="Approved Event Unique",
        organizer_id=sample_user.id,
        hosting_department_id=sample_dept.id,
        expected_attendance=80,
        start_time=datetime(2026, 9, 22, 10, 0),
        end_time=datetime(2026, 9, 22, 12, 0),
        status=EventStatus.APPROVED,
    )
    db.session.add_all([draft_event, approved_event])
    db.session.commit()

    # All events
    response_all = client.get("/events")
    assert response_all.status_code == 200
    data_all = response_all.get_data(as_text=True)
    assert "Draft Event Unique" in data_all
    assert "Approved Event Unique" in data_all

    # Filter Draft
    response_draft = client.get("/events?status=Draft")
    assert response_draft.status_code == 200
    data_draft = response_draft.get_data(as_text=True)
    assert "Draft Event Unique" in data_draft
    assert "Approved Event Unique" not in data_draft

    # Filter Approved
    response_approved = client.get("/events?status=Approved")
    assert response_approved.status_code == 200
    data_approved = response_approved.get_data(as_text=True)
    assert "Approved Event Unique" in data_approved
    assert "Draft Event Unique" not in data_approved


def test_create_event_rejects_negative_attendance(client, sample_user, sample_dept):
    login(client, sample_user.email, "password123")

    response = client.post(
        "/events/new",
        data={
            "name": "Invalid Attendance Event",
            "hosting_department_id": str(sample_dept.id),
            "expected_attendance": "-10",
            "start_time": "2026-09-20T10:00",
            "end_time": "2026-09-20T14:00",
        },
        follow_redirects=True,
    )
    # Must reject with 200 + flash/form error, NOT 500
    assert response.status_code == 200
    content = response.get_data(as_text=True)
    assert "Expected attendance must be non-negative" in content or "negative" in content
    assert Event.query.filter_by(name="Invalid Attendance Event").first() is None


def test_create_event_rejects_end_before_or_equal_to_start(client, sample_user, sample_dept):
    login(client, sample_user.email, "password123")

    # End before start
    response = client.post(
        "/events/new",
        data={
            "name": "Invalid Time Event",
            "hosting_department_id": str(sample_dept.id),
            "expected_attendance": "100",
            "start_time": "2026-09-20T14:00",
            "end_time": "2026-09-20T10:00",
        },
        follow_redirects=True,
    )
    assert response.status_code == 200
    content = response.get_data(as_text=True)
    assert "End time must be strictly after start time" in content or "after start" in content
    assert Event.query.filter_by(name="Invalid Time Event").first() is None


def test_create_event_success_redirects_to_detail(client, sample_user, sample_dept):
    login(client, sample_user.email, "password123")

    response = client.post(
        "/events/new",
        data={
            "name": "Robotics Championship",
            "hosting_department_id": str(sample_dept.id),
            "expected_attendance": "200",
            "start_time": "2026-09-25T09:00",
            "end_time": "2026-09-25T17:00",
        },
        follow_redirects=False,
    )
    assert response.status_code == 302
    created = Event.query.filter_by(name="Robotics Championship").first()
    assert created is not None
    assert response.headers["Location"].endswith(f"/events/{created.id}")


def test_edit_event_respects_ownership(client, sample_event, other_user, admin_user):
    # Other organizer trying to access GET /edit -> 403
    login(client, other_user.email, "password123")
    res_get = client.get(f"/events/{sample_event.id}/edit")
    assert res_get.status_code == 403

    # Other organizer trying to POST /edit -> 403
    res_post = client.post(
        f"/events/{sample_event.id}/edit",
        data={
            "name": "Hijacked Event",
            "expected_attendance": "150",
            "start_time": "2026-09-20T10:00",
            "end_time": "2026-09-20T14:00",
        },
    )
    assert res_post.status_code == 403

    # Admin CAN access and edit
    login(client, admin_user.email, "admin123")
    res_admin_get = client.get(f"/events/{sample_event.id}/edit")
    assert res_admin_get.status_code == 200

    res_admin_post = client.post(
        f"/events/{sample_event.id}/edit",
        data={
            "name": "Admin Renamed Symposium",
            "expected_attendance": "160",
            "start_time": "2026-09-20T10:00",
            "end_time": "2026-09-20T14:00",
        },
        follow_redirects=True,
    )
    assert res_admin_post.status_code == 200
    db.session.refresh(sample_event)
    assert sample_event.name == "Admin Renamed Symposium"


def test_cancel_event_flips_status_without_deleting_row(client, sample_user, sample_event, other_user):
    # Other user cannot cancel -> 403
    login(client, other_user.email, "password123")
    res_other = client.post(f"/events/{sample_event.id}/cancel")
    assert res_other.status_code == 403

    # Owner can cancel
    login(client, sample_user.email, "password123")
    res_cancel = client.post(f"/events/{sample_event.id}/cancel", follow_redirects=True)
    assert res_cancel.status_code == 200

    # Assert row still exists in DB, but status is Cancelled
    event_in_db = db.session.get(Event, sample_event.id)
    assert event_in_db is not None
    assert event_in_db.status == EventStatus.CANCELLED
