from datetime import datetime, timezone
from enum import Enum

from sqlalchemy import Enum as SAEnum
from sqlalchemy.orm import validates

from app.extensions import db


def _enum_values(enum_cls):
    return [item.value for item in enum_cls]


def utc_now():
    return datetime.now(timezone.utc)


class EventStatus(Enum):
    DRAFT = "Draft"
    PENDING = "Pending"
    APPROVED = "Approved"
    REJECTED = "Rejected"
    CANCELLED = "Cancelled"
    COMPLETED = "Completed"


class Event(db.Model):
    __tablename__ = "events"
    __table_args__ = (
        db.CheckConstraint("expected_attendance >= 0", name="ck_events_attendance_nonnegative"),
        db.CheckConstraint("start_time < end_time", name="ck_events_start_before_end"),
    )

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(200), nullable=False)
    organizer_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    hosting_department_id = db.Column(
        db.Integer,
        db.ForeignKey("departments.id"),
        nullable=True,
    )
    hosting_organization_id = db.Column(
        db.Integer,
        db.ForeignKey("organizations.id"),
        nullable=True,
    )
    expected_attendance = db.Column(db.Integer, nullable=False)
    start_time = db.Column(db.DateTime, nullable=False)
    end_time = db.Column(db.DateTime, nullable=False)
    status = db.Column(
        SAEnum(
            EventStatus,
            values_callable=_enum_values,
            validate_strings=True,
            create_constraint=True,
            name="event_status",
        ),
        nullable=False,
    )
    created_at = db.Column(db.DateTime, default=utc_now, nullable=False)
    updated_at = db.Column(
        db.DateTime,
        default=utc_now,
        onupdate=utc_now,
        nullable=False,
    )

    def __init__(self, **kwargs):
        super().__init__(**kwargs)

    organizer = db.relationship("User", back_populates="events")
    hosting_department = db.relationship(
        "Department",
        back_populates="hosted_events",
        foreign_keys=[hosting_department_id],
    )
    hosting_organization = db.relationship("Organization", back_populates="hosted_events")
    resource_requests = db.relationship("ResourceRequest", back_populates="event")
    allocations = db.relationship("ResourceAllocation", back_populates="event")

    @validates("expected_attendance")
    def validate_expected_attendance(self, key, value):
        if value is not None and value < 0:
            raise ValueError("Expected attendance cannot be negative.")
        return value

    @validates("start_time", "end_time")
    def validate_time_window(self, key, value):
        start_time = value if key == "start_time" else self.start_time
        end_time = value if key == "end_time" else self.end_time
        if start_time is not None and end_time is not None and start_time >= end_time:
            raise ValueError("Event start time must be before end time.")
        return value
