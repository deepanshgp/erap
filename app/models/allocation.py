from datetime import datetime, timezone
from enum import Enum

from sqlalchemy import Enum as SAEnum
from sqlalchemy.orm import validates

from app.extensions import db


def _enum_values(enum_cls):
    return [item.value for item in enum_cls]


def utc_now():
    return datetime.now(timezone.utc)


class AllocationStatus(Enum):
    ALLOCATED = "Allocated"
    CANCELLED = "Cancelled"


class ResourceAllocation(db.Model):
    __tablename__ = "resource_allocations"
    __table_args__ = (
        db.CheckConstraint(
            "start_time < end_time",
            name="ck_resource_allocations_start_before_end",
        ),
        db.UniqueConstraint("request_item_id", name="uq_resource_allocations_request_item"),
        db.Index("ix_resource_allocations_resource_status", "resource_id", "status"),
        db.Index(
            "ix_resource_allocations_resource_time_window",
            "resource_id",
            "start_time",
            "end_time",
        ),
    )

    id = db.Column(db.Integer, primary_key=True)
    request_item_id = db.Column(
        db.Integer,
        db.ForeignKey("resource_request_items.id"),
        nullable=False,
    )
    resource_id = db.Column(db.Integer, db.ForeignKey("resources.id"), nullable=False)
    event_id = db.Column(db.Integer, db.ForeignKey("events.id"), nullable=False)
    start_time = db.Column(db.DateTime, nullable=False)
    end_time = db.Column(db.DateTime, nullable=False)
    status = db.Column(
        SAEnum(
            AllocationStatus,
            values_callable=_enum_values,
            validate_strings=True,
            create_constraint=True,
            name="allocation_status",
        ),
        nullable=False,
    )
    created_at = db.Column(db.DateTime, default=utc_now, nullable=False)

    request_item = db.relationship("ResourceRequestItem", back_populates="allocation")
    resource = db.relationship("Resource", back_populates="allocations")
    event = db.relationship("Event", back_populates="allocations")

    @validates("start_time", "end_time")
    def validate_time_window(self, key, value):
        start_time = value if key == "start_time" else self.start_time
        end_time = value if key == "end_time" else self.end_time
        if start_time is not None and end_time is not None and start_time >= end_time:
            raise ValueError("Allocation start time must be before end time.")
        return value
