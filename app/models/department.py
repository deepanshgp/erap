from datetime import datetime, timezone
from enum import Enum

from sqlalchemy import Enum as SAEnum
from sqlalchemy.orm import validates

from app.extensions import db


def _enum_values(enum_cls):
    return [item.value for item in enum_cls]


def utc_now():
    return datetime.now(timezone.utc)


class OrganizationType(Enum):
    COMMITTEE = "Committee"
    CLUB = "Club"
    CELL = "Cell"
    COUNCIL = "Council"


class OrganizationPosition(Enum):
    MEMBER = "Member"
    COORDINATOR = "Coordinator"
    FACULTY_ADVISOR = "FacultyAdvisor"


class Department(db.Model):
    __tablename__ = "departments"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(150), nullable=False, unique=True)
    code = db.Column(db.String(20), nullable=False, unique=True)
    created_at = db.Column(db.DateTime, default=utc_now, nullable=False)

    users = db.relationship("User", back_populates="department")
    organizations = db.relationship("Organization", back_populates="parent_department")
    resources = db.relationship("Resource", back_populates="owning_department")
    hosted_events = db.relationship(
        "Event",
        back_populates="hosting_department",
        foreign_keys="Event.hosting_department_id",
    )
    approval_steps = db.relationship(
        "ApprovalStep",
        back_populates="approver_department",
        foreign_keys="ApprovalStep.approver_department_id",
    )


class Organization(db.Model):
    __tablename__ = "organizations"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(150), nullable=False)
    org_type = db.Column(
        SAEnum(
            OrganizationType,
            values_callable=_enum_values,
            validate_strings=True,
            create_constraint=True,
            name="organization_type",
        ),
        nullable=False,
    )
    parent_department_id = db.Column(
        db.Integer,
        db.ForeignKey("departments.id"),
        nullable=True,
    )
    created_at = db.Column(db.DateTime, default=utc_now, nullable=False)

    parent_department = db.relationship("Department", back_populates="organizations")
    memberships = db.relationship("OrganizationMembership", back_populates="organization")
    hosted_events = db.relationship("Event", back_populates="hosting_organization")
    resource_requests = db.relationship(
        "ResourceRequest",
        back_populates="on_behalf_of_organization",
    )


class OrganizationMembership(db.Model):
    __tablename__ = "organization_memberships"
    __table_args__ = (
        db.UniqueConstraint(
            "user_id",
            "organization_id",
            name="uq_organization_memberships_user_organization",
        ),
    )

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    organization_id = db.Column(
        db.Integer,
        db.ForeignKey("organizations.id"),
        nullable=False,
    )
    position = db.Column(
        SAEnum(
            OrganizationPosition,
            values_callable=_enum_values,
            validate_strings=True,
            create_constraint=True,
            name="organization_position",
        ),
        nullable=False,
    )
    joined_at = db.Column(db.DateTime, default=utc_now, nullable=False)

    user = db.relationship("User", back_populates="memberships")
    organization = db.relationship("Organization", back_populates="memberships")
