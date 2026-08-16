from datetime import datetime, timezone
from enum import Enum

from sqlalchemy import Enum as SAEnum
from sqlalchemy.orm import validates

from app.extensions import db


def _enum_values(enum_cls):
    return [item.value for item in enum_cls]


def utc_now():
    return datetime.now(timezone.utc)


class RequestStatus(Enum):
    PENDING = "Pending"
    APPROVED = "Approved"
    REJECTED = "Rejected"
    CANCELLED = "Cancelled"
    ALLOCATED = "Allocated"


class ResourceRequest(db.Model):
    __tablename__ = "resource_requests"
    __table_args__ = (
        db.CheckConstraint(
            "requested_start < requested_end",
            name="ck_resource_requests_start_before_end",
        ),
    )

    id = db.Column(db.Integer, primary_key=True)
    event_id = db.Column(db.Integer, db.ForeignKey("events.id"), nullable=False)
    on_behalf_of_organization_id = db.Column(
        db.Integer,
        db.ForeignKey("organizations.id"),
        nullable=True,
    )
    requested_start = db.Column(db.DateTime, nullable=False)
    requested_end = db.Column(db.DateTime, nullable=False)
    status = db.Column(
        SAEnum(
            RequestStatus,
            values_callable=_enum_values,
            validate_strings=True,
            create_constraint=True,
            name="request_status",
        ),
        nullable=False,
    )
    rejection_reason = db.Column(db.String(500), nullable=True)
    created_at = db.Column(db.DateTime, default=utc_now, nullable=False)
    updated_at = db.Column(
        db.DateTime,
        default=utc_now,
        onupdate=utc_now,
        nullable=False,
    )

    event = db.relationship("Event", back_populates="resource_requests")
    on_behalf_of_organization = db.relationship(
        "Organization",
        back_populates="resource_requests",
    )
    items = db.relationship("ResourceRequestItem", back_populates="resource_request")
    approval_steps = db.relationship("ApprovalStep", back_populates="resource_request")

    @validates("requested_start", "requested_end")
    def validate_requested_window(self, key, value):
        requested_start = value if key == "requested_start" else self.requested_start
        requested_end = value if key == "requested_end" else self.requested_end
        if (
            requested_start is not None
            and requested_end is not None
            and requested_start >= requested_end
        ):
            raise ValueError("Requested start time must be before requested end time.")
        return value


class ResourceRequestItem(db.Model):
    __tablename__ = "resource_request_items"
    __table_args__ = (
        db.CheckConstraint("quantity >= 1", name="ck_resource_request_items_quantity_positive"),
        db.UniqueConstraint(
            "resource_request_id",
            "resource_id",
            name="uq_resource_request_items_request_resource",
        ),
    )

    id = db.Column(db.Integer, primary_key=True)
    resource_request_id = db.Column(
        db.Integer,
        db.ForeignKey("resource_requests.id"),
        nullable=False,
    )
    resource_id = db.Column(db.Integer, db.ForeignKey("resources.id"), nullable=False)
    quantity = db.Column(db.Integer, nullable=False, default=1)
    status = db.Column(
        SAEnum(
            RequestStatus,
            values_callable=_enum_values,
            validate_strings=True,
            create_constraint=True,
            name="resource_request_item_status",
        ),
        nullable=False,
    )

    resource_request = db.relationship("ResourceRequest", back_populates="items")
    resource = db.relationship("Resource", back_populates="request_items")
    allocation = db.relationship(
        "ResourceAllocation",
        back_populates="request_item",
        uselist=False,
    )

    @validates("quantity")
    def validate_quantity(self, key, value):
        if value is not None and value < 1:
            raise ValueError("Resource request item quantity must be at least 1.")
        return value
