from datetime import datetime, time, timezone

from flask import Blueprint, render_template
from flask_login import current_user, login_required
from sqlalchemy import func

from app.extensions import db
from app.models import (
    AllocationStatus,
    ApprovalScope,
    ApprovalStatus,
    ApprovalStep,
    Department,
    Event,
    EventStatus,
    RequestStatus,
    Resource,
    ResourceAllocation,
    ResourceRequest,
    ResourceType,
    UserRole,
)

dashboard_bp = Blueprint("dashboard", __name__)


@dashboard_bp.get("/")
@login_required
def index():
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    today_start = datetime.combine(now.date(), time.min)
    today_end = datetime.combine(now.date(), time.max)

    # 1. Events counts
    total_events = Event.query.count()
    upcoming_events_count = Event.query.filter(Event.start_time >= now).count()

    events_by_status_raw = (
        db.session.query(Event.status, func.count(Event.id))
        .group_by(Event.status)
        .all()
    )
    events_by_status = {
        (s.value if hasattr(s, "value") else str(s)): count
        for s, count in events_by_status_raw
    }

    # 2. Pending resource requests count
    pending_requests_count = ResourceRequest.query.filter_by(
        status=RequestStatus.PENDING
    ).count()

    # 3. Pending approval steps (mine)
    is_admin = (
        current_user.role == UserRole.ADMIN
        or getattr(current_user.role, "value", None) == "Admin"
    )
    if is_admin:
        pending_approvals_count = ApprovalStep.query.filter_by(
            status=ApprovalStatus.PENDING
        ).count()
    elif current_user.department_id:
        pending_approvals_count = ApprovalStep.query.filter_by(
            status=ApprovalStatus.PENDING,
            approver_scope=ApprovalScope.OWNING_DEPARTMENT,
            approver_department_id=current_user.department_id,
        ).count()
    else:
        pending_approvals_count = 0

    # 4. Resource utilization
    active_resources_query = Resource.query.filter_by(is_active=True)
    total_active_resources = active_resources_query.count()

    # Resources booked today (distinct resource_ids with ALLOCATED booking today)
    booked_today_ids = {
        row[0]
        for row in db.session.query(ResourceAllocation.resource_id)
        .filter(
            ResourceAllocation.status == AllocationStatus.ALLOCATED,
            ResourceAllocation.start_time < today_end,
            ResourceAllocation.end_time > today_start,
        )
        .distinct()
        .all()
    }
    booked_today_count = len(booked_today_ids)
    utilization_rate = (
        round((booked_today_count / total_active_resources) * 100, 1)
        if total_active_resources > 0
        else 0.0
    )

    # Utilization breakdown by type (base + custom)
    all_known_types = [t.value for t in ResourceType]
    existing_resource_types = [
        row[0] for row in db.session.query(Resource.type).distinct().all() if row[0]
    ]
    for et in existing_resource_types:
        if et not in all_known_types:
            all_known_types.append(et)

    type_breakdown = []
    for r_type_name in all_known_types:
        type_active = Resource.query.filter(
            Resource.type == r_type_name,
            Resource.is_active.is_(True),
        ).count()
        type_booked = (
            Resource.query.filter(
                Resource.type == r_type_name,
                Resource.is_active.is_(True),
                Resource.id.in_(booked_today_ids),
            ).count()
            if booked_today_ids
            else 0
        )
        type_breakdown.append(
            {
                "type": r_type_name,
                "active": type_active,
                "booked": type_booked,
                "percentage": round((type_booked / type_active) * 100, 1)
                if type_active > 0
                else 0.0,
            }
        )

    # 5. Recent events (top 5)
    recent_events = (
        Event.query.order_by(Event.created_at.desc(), Event.start_time.desc())
        .limit(5)
        .all()
    )

    return render_template(
        "dashboard/index.html",
        total_events=total_events,
        upcoming_events_count=upcoming_events_count,
        events_by_status=events_by_status,
        pending_requests_count=pending_requests_count,
        pending_approvals_count=pending_approvals_count,
        total_active_resources=total_active_resources,
        booked_today_count=booked_today_count,
        utilization_rate=utilization_rate,
        type_breakdown=type_breakdown,
        recent_events=recent_events,
    )
