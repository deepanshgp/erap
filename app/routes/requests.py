from datetime import datetime

from flask import (
    Blueprint,
    abort,
    flash,
    redirect,
    render_template,
    request,
    url_for,
)
from flask_login import current_user, login_required

from app.extensions import db
from app.forms import ResourceRequestForm
from app.models import (
    ApprovalScope,
    Department,
    Event,
    Organization,
    OrganizationMembership,
    OrganizationPosition,
    Resource,
    ResourceRequest,
    ResourceType,
    UserRole,
)
from app.services.allocation_service import (
    cancel_resource_request,
    validate_and_process_request,
)
from app.utils.decorators import assert_owns_event

requests_bp = Blueprint("requests", __name__)


def _get_user_organization_choices(user):
    is_admin = (
        user.role == UserRole.ADMIN
        or getattr(user.role, "value", None) == "Admin"
    )
    if is_admin:
        orgs = Organization.query.order_by(Organization.name.asc()).all()
    else:
        allowed_positions = [
            OrganizationPosition.COORDINATOR,
            OrganizationPosition.FACULTY_ADVISOR,
        ]
        memberships = OrganizationMembership.query.filter(
            OrganizationMembership.user_id == user.id,
            OrganizationMembership.position.in_(allowed_positions),
        ).all()
        org_ids = [m.organization_id for m in memberships]
        orgs = (
            Organization.query.filter(Organization.id.in_(org_ids))
            .order_by(Organization.name.asc())
            .all()
            if org_ids
            else []
        )

    return [(0, "None / Own Capacity")] + [(o.id, f"{o.name} ({o.org_type.value})") for o in orgs]


def _get_all_active_resources_by_type():
    resources = Resource.query.filter_by(is_active=True).order_by(Resource.name.asc()).all()
    grouped = {}
    for r in resources:
        t_name = r.type.value if hasattr(r.type, "value") else str(r.type)
        if t_name not in grouped:
            grouped[t_name] = []
        grouped[t_name].append(
            {
                "id": r.id,
                "name": r.name,
                "capacity": r.capacity,
                "department": r.owning_department.code if r.owning_department else "Shared",
            }
        )
    return grouped


# Route 15: GET /events/<int:event_id>/requests/new
@requests_bp.get("/events/<int:event_id>/requests/new")
@login_required
def new_request(event_id: int):
    event = Event.query.get_or_404(event_id)
    assert_owns_event(event)

    form = ResourceRequestForm()
    form.requested_start.data = event.start_time
    form.requested_end.data = event.end_time
    form.on_behalf_of_organization_id.choices = _get_user_organization_choices(current_user)

    active_resources_by_type = _get_all_active_resources_by_type()
    resource_types = list(active_resources_by_type.keys()) or [t.value for t in ResourceType]

    return render_template(
        "requests/new.html",
        event=event,
        form=form,
        resource_types=resource_types,
        active_resources_by_type=active_resources_by_type,
        failures=[],
        alternatives={},
        initial_selected_resource_ids=[],
        initial_resources_by_id={},
    )


# Route 16: POST /events/<int:event_id>/requests/new
@requests_bp.post("/events/<int:event_id>/requests/new")
@login_required
def submit_request(event_id: int):
    event = Event.query.get_or_404(event_id)
    assert_owns_event(event)

    form = ResourceRequestForm()
    form.on_behalf_of_organization_id.choices = _get_user_organization_choices(current_user)

    # Extract resource IDs from submitted form
    raw_resource_ids = request.form.getlist("resource_ids")
    if not raw_resource_ids:
        # Check FormField items
        raw_resource_ids = [
            item.resource_id.data
            for item in form.items
            if item.resource_id.data
        ]

    requested_resource_ids = []
    for rid in raw_resource_ids:
        try:
            if rid and str(rid).strip():
                requested_resource_ids.append(int(rid))
        except (ValueError, TypeError):
            pass

    # Extract window times
    requested_start = form.requested_start.data or event.start_time
    requested_end = form.requested_end.data or event.end_time
    on_behalf_of_org_id = form.on_behalf_of_organization_id.data or None

    if not requested_resource_ids:
        flash("Please select at least one resource.", "error")
        active_resources_by_type = _get_all_active_resources_by_type()
        return (
            render_template(
                "requests/new.html",
                event=event,
                form=form,
                resource_types=[t.value for t in ResourceType],
                active_resources_by_type=active_resources_by_type,
                failures=[],
                alternatives={},
                initial_selected_resource_ids=[],
            ),
            200,
        )

    # Call allocation service (FR-1 through FR-5)
    result = validate_and_process_request(
        event_id=event.id,
        requested_resource_ids=requested_resource_ids,
        on_behalf_of_organization_id=on_behalf_of_org_id,
        requested_start=requested_start,
        requested_end=requested_end,
    )

    status = result.get("status")

    if status == "allocated":
        flash("Resources allocated.", "success")
        return redirect(url_for("requests.detail", request_id=result["request_id"]))

    elif status == "pending_approval":
        # Identify approver scopes
        scope_names = []
        for step in result.get("approval_steps", []):
            if step["scope"] == ApprovalScope.OWNING_DEPARTMENT.value:
                dept = db.session.get(Department, step["department_id"])
                scope_names.append(f"{dept.name} ({dept.code}) Department" if dept else "Owning Department")
            elif step["scope"] == ApprovalScope.INSTITUTE_ADMIN.value:
                scope_names.append("Institute Admin")

        scope_str = " and ".join(scope_names) if scope_names else "appropriate authority"
        flash(f"Awaiting approval from {scope_str}.", "warning")
        return redirect(url_for("requests.detail", request_id=result["request_id"]))

    elif status == "rejected":
        failures = result.get("failures", [])
        alternatives = result.get("alternatives", {})

        # Flash summary message
        flash("Some requested resources could not be allocated. Review alternatives below.", "error")
        active_resources_by_type = _get_all_active_resources_by_type()
        resource_types = list(active_resources_by_type.keys()) or [t.value for t in ResourceType]

        # Map initial resource details so template can preselect category
        initial_resources = Resource.query.filter(Resource.id.in_(requested_resource_ids)).all()
        initial_resources_by_id = {
            r.id: {
                "id": r.id,
                "name": r.name,
                "type": r.type.value if hasattr(r.type, "value") else str(r.type),
            }
            for r in initial_resources
        }

        return (
            render_template(
                "requests/new.html",
                event=event,
                form=form,
                resource_types=resource_types,
                active_resources_by_type=active_resources_by_type,
                failures=failures,
                alternatives=alternatives,
                initial_selected_resource_ids=requested_resource_ids,
                initial_resources_by_id=initial_resources_by_id,
            ),
            200,
        )

    else:
        # Error case
        flash(result.get("message", "An unexpected error occurred processing your request."), "error")
        return redirect(url_for("events.detail", event_id=event.id))


# Route 17: GET /requests/<int:request_id>
@requests_bp.get("/requests/<int:request_id>")
@login_required
def detail(request_id: int):
    req = ResourceRequest.query.get_or_404(request_id)
    assert_owns_event(req.event)
    return render_template("requests/detail.html", req=req)


# Route 18: POST /requests/<int:request_id>/cancel
@requests_bp.post("/requests/<int:request_id>/cancel")
@login_required
def cancel_request(request_id: int):
    req = ResourceRequest.query.get_or_404(request_id)
    assert_owns_event(req.event)

    cancel_resource_request(req.id)
    flash("Resource request cancelled and resources released.", "success")
    return redirect(url_for("requests.detail", request_id=req.id))
