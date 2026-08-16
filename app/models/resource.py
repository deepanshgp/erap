from datetime import datetime, timezone
from enum import Enum

from sqlalchemy import Enum as SAEnum
from sqlalchemy.orm import validates

from app.extensions import db


def _enum_values(enum_cls):
    return [item.value for item in enum_cls]


def utc_now():
    return datetime.now(timezone.utc)


class ResourceType(Enum):
    AUDITORIUM = "Auditorium"
    LABORATORY = "Laboratory"
    PROJECTOR = "Projector"
    MICROPHONE = "Microphone"
    CAMERA = "Camera"
    COMPUTER = "Computer"


class Resource(db.Model):
    __tablename__ = "resources"
    __table_args__ = (
        db.CheckConstraint(
            "capacity IS NULL OR capacity >= 0",
            name="ck_resources_capacity_nonnegative_or_null",
        ),
        db.UniqueConstraint("name", "type", name="uq_resources_name_type"),
    )

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(150), nullable=False)
    type = db.Column(
        SAEnum(
            ResourceType,
            values_callable=_enum_values,
            validate_strings=True,
            create_constraint=True,
            name="resource_type",
        ),
        nullable=False,
    )
    capacity = db.Column(db.Integer, nullable=True)
    is_active = db.Column(db.Boolean, default=True, nullable=False)
    owning_department_id = db.Column(
        db.Integer,
        db.ForeignKey("departments.id"),
        nullable=True,
    )
    created_at = db.Column(db.DateTime, default=utc_now, nullable=False)
    updated_at = db.Column(
        db.DateTime,
        default=utc_now,
        onupdate=utc_now,
        nullable=False,
    )

    owning_department = db.relationship("Department", back_populates="resources")
    request_items = db.relationship("ResourceRequestItem", back_populates="resource")
    allocations = db.relationship("ResourceAllocation", back_populates="resource")

    @validates("capacity")
    def validate_capacity(self, key, value):
        if value is not None and value < 0:
            raise ValueError("Resource capacity cannot be negative.")
        return value
