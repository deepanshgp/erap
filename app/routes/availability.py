from datetime import datetime, time, timedelta

from flask import Blueprint, jsonify, render_template, request
from flask_login import login_required

from app.models import (
    AllocationStatus,
    Department,
    Resource,
    ResourceAllocation,
    ResourceType,
)
from app.services.allocation_service import check_resource_availability

availability_bp = Blueprint("availability", __name__, url_prefix="/availability")


def _parse_datetime(dt_str):
    if not dt_str:
        return None
    dt_str = dt_str.strip()
    for fmt in [
        "%Y-%m-%dT%H:%M:%S",
        "%Y-%m-%dT%H:%M",
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%d %H:%M",
        "%Y-%m-%d",
    ]:
        try:
            return datetime.strptime(dt_str, fmt)
        except ValueError:
            pass
    # Fallback to fromisoformat
    try:
        return datetime.fromisoformat(dt_str)
    except ValueError:
        return None


# Route 19: GET /availability
@availability_bp.get("")
@availability_bp.get("/")
@login_required
def checker():
    resource_id = request.args.get("resource_id", type=int)
    date_str = request.args.get("date", "").strip()

    target_date = datetime.now().date()
    if date_str:
        try:
            target_date = datetime.strptime(date_str, "%Y-%m-%d").date()
        except ValueError:
            pass

    day_start = datetime.combine(target_date, time(8, 0))  # 8:00 AM
    day_end = datetime.combine(target_date, time(20, 0))  # 8:00 PM
    active_resources = (
        Resource.query.filter_by(is_active=True)
        .order_by(Resource.name.asc())
        .all()
    )
    # Only show categories in the filter dropdown that have active resources available
    active_types_set = {
        r.type.value if hasattr(r.type, "value") else str(r.type)
        for r in active_resources
    }
    all_types = sorted(list(active_types_set))

    selected_resource = None
    if resource_id:
        selected_resource = Resource.query.get(resource_id)
    elif active_resources:
        selected_resource = active_resources[0]
        resource_id = selected_resource.id

    # Booked allocations on selected resource for the selected day
    booked_segments = []
    if selected_resource:
        allocations = (
            ResourceAllocation.query.filter(
                ResourceAllocation.resource_id == selected_resource.id,
                ResourceAllocation.status == AllocationStatus.ALLOCATED,
                ResourceAllocation.start_time < day_end,
                ResourceAllocation.end_time > day_start,
            )
            .order_by(ResourceAllocation.start_time.asc())
            .all()
        )

        total_day_minutes = (day_end - day_start).total_seconds() / 60.0

        for alloc in allocations:
            seg_start = max(alloc.start_time, day_start)
            seg_end = min(alloc.end_time, day_end)

            start_offset_minutes = (seg_start - day_start).total_seconds() / 60.0
            duration_minutes = (seg_end - seg_start).total_seconds() / 60.0

            left_pct = round((start_offset_minutes / total_day_minutes) * 100, 2)
            width_pct = round((duration_minutes / total_day_minutes) * 100, 2)

            booked_segments.append(
                {
                    "id": alloc.id,
                    "event_name": alloc.event.name if alloc.event else "Booked Event",
                    "start_time": alloc.start_time.strftime("%I:%M %p"),
                    "end_time": alloc.end_time.strftime("%I:%M %p"),
                    "left_pct": left_pct,
                    "width_pct": width_pct,
                }
            )

    return render_template(
        "availability/checker.html",
        resource_types=all_types,
        active_resources=active_resources,
        selected_resource=selected_resource,
        selected_date=target_date.strftime("%Y-%m-%d"),
        booked_segments=booked_segments,
    )


# Route 20: GET /availability/check (AJAX, Read-Only)
@availability_bp.get("/check")
@login_required
def check_json():
    resource_id = request.args.get("resource_id", type=int)
    start_str = request.args.get("start", "")
    end_str = request.args.get("end", "")

    if not resource_id or not start_str or not end_str:
        return (
            jsonify({"error": "Missing required query parameters: resource_id, start, end"}),
            400,
        )

    start_dt = _parse_datetime(start_str)
    end_dt = _parse_datetime(end_str)

    if not start_dt or not end_dt:
        return jsonify({"error": "Invalid date/time format."}), 400

    if start_dt >= end_dt:
        return (
            jsonify(
                {
                    "available": False,
                    "error": "End time must be strictly after start time.",
                    "conflicting_window": None,
                }
            ),
            200,
        )

    # Strictly read-only conflict check using services.check_resource_availability
    is_available = check_resource_availability(resource_id, start_dt, end_dt)

    conflicting_window = None
    if not is_available:
        conflict = (
            ResourceAllocation.query.filter(
                ResourceAllocation.resource_id == resource_id,
                ResourceAllocation.status == AllocationStatus.ALLOCATED,
                ResourceAllocation.start_time < end_dt,
                ResourceAllocation.end_time > start_dt,
            )
            .order_by(ResourceAllocation.start_time.asc())
            .first()
        )
        if conflict:
            conflicting_window = {
                "start": conflict.start_time.strftime("%Y-%m-%dT%H:%M"),
                "end": conflict.end_time.strftime("%Y-%m-%dT%H:%M"),
                "event_name": conflict.event.name if conflict.event else "Booked Event",
            }

    return jsonify(
        {
            "available": is_available,
            "conflicting_window": conflicting_window,
        }
    )


# AJAX timeline segments fetcher for dynamic date/resource switching
@availability_bp.get("/timeline-data")
@login_required
def timeline_data():
    resource_id = request.args.get("resource_id", type=int)
    date_str = request.args.get("date", "").strip()

    if not resource_id or not date_str:
        return jsonify({"segments": []})

    target_date = _parse_datetime(date_str)
    if not target_date:
        return jsonify({"segments": []})

    target_date = target_date.date()
    day_start = datetime.combine(target_date, time(8, 0))
    day_end = datetime.combine(target_date, time(20, 0))
    total_day_minutes = (day_end - day_start).total_seconds() / 60.0

    allocations = (
        ResourceAllocation.query.filter(
            ResourceAllocation.resource_id == resource_id,
            ResourceAllocation.status == AllocationStatus.ALLOCATED,
            ResourceAllocation.start_time < day_end,
            ResourceAllocation.end_time > day_start,
        )
        .order_by(ResourceAllocation.start_time.asc())
        .all()
    )

    segments = []
    for alloc in allocations:
        seg_start = max(alloc.start_time, day_start)
        seg_end = min(alloc.end_time, day_end)
        start_offset_minutes = (seg_start - day_start).total_seconds() / 60.0
        duration_minutes = (seg_end - seg_start).total_seconds() / 60.0

        segments.append(
            {
                "id": alloc.id,
                "event_name": alloc.event.name if alloc.event else "Booked Event",
                "start_time": alloc.start_time.strftime("%I:%M %p"),
                "end_time": alloc.end_time.strftime("%I:%M %p"),
                "left_pct": round((start_offset_minutes / total_day_minutes) * 100, 2),
                "width_pct": round((duration_minutes / total_day_minutes) * 100, 2),
            }
        )

    return jsonify({"segments": segments})
