from datetime import datetime, timezone
from enum import Enum

from flask_login import UserMixin
from sqlalchemy import Enum as SAEnum

from app.extensions import db


def _enum_values(enum_cls):
    return [item.value for item in enum_cls]


def utc_now():
    return datetime.now(timezone.utc)


class UserRole(Enum):
    ADMIN = "Admin"
    ORGANIZER = "Organizer"


class User(UserMixin, db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    email = db.Column(db.String(120), nullable=False, unique=True, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(
        SAEnum(
            UserRole,
            values_callable=_enum_values,
            validate_strings=True,
            create_constraint=True,
            name="user_role",
        ),
        nullable=False,
    )
    department_id = db.Column(
        db.Integer,
        db.ForeignKey("departments.id"),
        nullable=True,
    )
    created_at = db.Column(db.DateTime, default=utc_now, nullable=False)

    department = db.relationship("Department", back_populates="users")
    memberships = db.relationship("OrganizationMembership", back_populates="user")
    events = db.relationship("Event", back_populates="organizer")
    decided_approval_steps = db.relationship(
        "ApprovalStep",
        back_populates="decided_by_user",
        foreign_keys="ApprovalStep.decided_by_user_id",
    )
