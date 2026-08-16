import os
from datetime import datetime, timezone
import pytest
from werkzeug.security import generate_password_hash

os.environ["SECRET_KEY"] = "test-secret"
os.environ["DATABASE_URL"] = "sqlite:///:memory:"
os.environ["FLASK_ENV"] = "testing"
os.environ["WTF_CSRF_ENABLED"] = "false"

from app import create_app
from app.extensions import db
from app.models import (
    Department,
    Event,
    EventStatus,
    Organization,
    OrganizationMembership,
    OrganizationPosition,
    OrganizationType,
    Resource,
    ResourceType,
    User,
    UserRole,
)


@pytest.fixture()
def app():
    app = create_app("testing")
    app.config["WTF_CSRF_ENABLED"] = False
    return app


@pytest.fixture()
def app_context(app):
    with app.app_context():
        db.create_all()
        yield app
        db.session.remove()
        db.drop_all()


@pytest.fixture()
def client(app_context):
    return app_context.test_client()


@pytest.fixture()
def sample_dept(app_context):
    dept = Department(name="Computer Science", code="CSE")
    db.session.add(dept)
    db.session.commit()
    return dept


@pytest.fixture()
def other_dept(app_context):
    dept = Department(name="Mechanical Engineering", code="MECH")
    db.session.add(dept)
    db.session.commit()
    return dept


@pytest.fixture()
def sample_user(app_context, sample_dept):
    user = User(
        name="Test Organizer",
        email="organizer@college.edu",
        password_hash=generate_password_hash("password123"),
        role=UserRole.ORGANIZER,
        department_id=sample_dept.id,
    )
    db.session.add(user)
    db.session.commit()
    return user


@pytest.fixture()
def other_user(app_context, other_dept):
    user = User(
        name="Other Organizer",
        email="other_organizer@college.edu",
        password_hash=generate_password_hash("password123"),
        role=UserRole.ORGANIZER,
        department_id=other_dept.id,
    )
    db.session.add(user)
    db.session.commit()
    return user


@pytest.fixture()
def admin_user(app_context):
    user = User(
        name="Institute Admin",
        email="admin@college.edu",
        password_hash=generate_password_hash("admin123"),
        role=UserRole.ADMIN,
    )
    db.session.add(user)
    db.session.commit()
    return user


@pytest.fixture()
def sample_event(app_context, sample_user, sample_dept):
    event = Event(
        name="Tech Symposium",
        organizer_id=sample_user.id,
        hosting_department_id=sample_dept.id,
        expected_attendance=150,
        start_time=datetime(2026, 9, 20, 10, 0),
        end_time=datetime(2026, 9, 20, 14, 0),
        status=EventStatus.APPROVED,
    )
    db.session.add(event)
    db.session.commit()
    return event
