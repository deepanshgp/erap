import os
from datetime import datetime, timedelta

import pytest
from sqlalchemy.exc import IntegrityError

os.environ["SECRET_KEY"] = "test-secret"
os.environ["DATABASE_URL"] = "sqlite:///:memory:"
os.environ["FLASK_ENV"] = "testing"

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
def app_context():
    app = create_app("testing")
    with app.app_context():
        db.create_all()
        yield
        db.session.remove()
        db.drop_all()


def assert_integrity_error(statement):
    with pytest.raises(IntegrityError):
        db.session.execute(statement)
        db.session.commit()
    db.session.rollback()


def create_department(name="Computer Science", code="CSE"):
    result = db.session.execute(
        db.insert(Department).values(name=name, code=code)
    )
    db.session.commit()
    return result.inserted_primary_key[0]


def create_user(department_id):
    result = db.session.execute(
        db.insert(User).values(
            name="Test Organizer",
            email="organizer@example.edu",
            password_hash="hashed-password",
            role=UserRole.ORGANIZER,
            department_id=department_id,
        )
    )
    db.session.commit()
    return result.inserted_primary_key[0]


def test_negative_event_attendance_raises_integrity_error(app_context):
    department_id = create_department()
    organizer_id = create_user(department_id)
    starts_at = datetime(2026, 9, 20, 10, 0)

    assert_integrity_error(
        db.insert(Event).values(
            name="Invalid Event",
            organizer_id=organizer_id,
            hosting_department_id=department_id,
            expected_attendance=-1,
            start_time=starts_at,
            end_time=starts_at + timedelta(hours=2),
            status=EventStatus.DRAFT,
        )
    )


def test_event_end_not_after_start_raises_integrity_error(app_context):
    department_id = create_department()
    organizer_id = create_user(department_id)
    starts_at = datetime(2026, 9, 20, 10, 0)

    assert_integrity_error(
        db.insert(Event).values(
            name="Invalid Event",
            organizer_id=organizer_id,
            hosting_department_id=department_id,
            expected_attendance=10,
            start_time=starts_at,
            end_time=starts_at,
            status=EventStatus.DRAFT,
        )
    )


def test_duplicate_resource_name_and_type_raises_integrity_error(app_context):
    db.session.execute(
        db.insert(Resource).values(
            name="Main Projector",
            type=ResourceType.PROJECTOR.value,
            capacity=None,
            is_active=True,
        )
    )
    db.session.commit()

    assert_integrity_error(
        db.insert(Resource).values(
            name="Main Projector",
            type=ResourceType.PROJECTOR.value,
            capacity=None,
            is_active=True,
        )
    )


def test_duplicate_organization_membership_raises_integrity_error(app_context):
    department_id = create_department()
    user_id = create_user(department_id)
    organization_result = db.session.execute(
        db.insert(Organization).values(
            name="Coding Club",
            org_type=OrganizationType.CLUB,
            parent_department_id=department_id,
        )
    )
    db.session.commit()
    organization_id = organization_result.inserted_primary_key[0]

    db.session.execute(
        db.insert(OrganizationMembership).values(
            user_id=user_id,
            organization_id=organization_id,
            position=OrganizationPosition.COORDINATOR,
        )
    )
    db.session.commit()

    assert_integrity_error(
        db.insert(OrganizationMembership).values(
            user_id=user_id,
            organization_id=organization_id,
            position=OrganizationPosition.MEMBER,
        )
    )
