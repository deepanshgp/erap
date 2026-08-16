from enum import Enum

from sqlalchemy import Enum as SAEnum

from app.extensions import db


def _enum_values(enum_cls):
    return [item.value for item in enum_cls]


class ApprovalScope(Enum):
    INSTITUTE_ADMIN = "InstituteAdmin"
    OWNING_DEPARTMENT = "OwningDepartment"


class ApprovalStatus(Enum):
    PENDING = "Pending"
    APPROVED = "Approved"
    REJECTED = "Rejected"


class ApprovalStep(db.Model):
    __tablename__ = "approval_steps"

    id = db.Column(db.Integer, primary_key=True)
    resource_request_id = db.Column(
        db.Integer,
        db.ForeignKey("resource_requests.id"),
        nullable=False,
    )
    step_number = db.Column(db.Integer, nullable=False)
    approver_scope = db.Column(
        SAEnum(
            ApprovalScope,
            values_callable=_enum_values,
            validate_strings=True,
            create_constraint=True,
            name="approval_scope",
        ),
        nullable=False,
    )
    approver_department_id = db.Column(
        db.Integer,
        db.ForeignKey("departments.id"),
        nullable=True,
    )
    decided_by_user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id"),
        nullable=True,
    )
    status = db.Column(
        SAEnum(
            ApprovalStatus,
            values_callable=_enum_values,
            validate_strings=True,
            create_constraint=True,
            name="approval_status",
        ),
        nullable=False,
    )
    comments = db.Column(db.String(500), nullable=True)
    decided_at = db.Column(db.DateTime, nullable=True)

    resource_request = db.relationship(
        "ResourceRequest",
        back_populates="approval_steps",
    )
    approver_department = db.relationship(
        "Department",
        back_populates="approval_steps",
        foreign_keys=[approver_department_id],
    )
    decided_by_user = db.relationship(
        "User",
        back_populates="decided_approval_steps",
        foreign_keys=[decided_by_user_id],
    )
