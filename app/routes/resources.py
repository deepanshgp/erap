from datetime import datetime, timezone

from flask import (
    Blueprint,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    url_for,
)
from flask_login import current_user, login_required
from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.forms import ResourceForm
from app.models import (
    AllocationStatus,
    CustomResourceType,
    Department,
    Resource,
    ResourceAllocation,
    ResourceType,
    UserRole,
)
from app.utils.decorators import admin_required

resources_bp = Blueprint("resources", __name__, url_prefix="/resources")

CAPACITY_EXEMPT_TYPES = {
    ResourceType.PROJECTOR.value,
    ResourceType.MICROPHONE.value,
    ResourceType.CAMERA.value,
}


def _get_exempt_types():
    exempt = set(CAPACITY_EXEMPT_TYPES)
    custom_exempt = CustomResourceType.query.filter_by(is_capacity_exempt=True).all()
    for ct in custom_exempt:
        exempt.add(ct.name)
    return list(exempt)


def _get_department_choices():
    departments = Department.query.order_by(Department.name.asc()).all()
    return [(0, "Shared / institute pool")] + [
        (d.id, f"{d.name} ({d.code})") for d in departments
    ]


def _get_type_choices():
    # Base types
    types = [t.value for t in ResourceType]
    # Custom types
    custom_types = [ct.name for ct in CustomResourceType.query.order_by(CustomResourceType.name.asc()).all()]
    for ct in custom_types:
        if ct not in types:
            types.append(ct)
    return [(t, t) for t in types]


def _parse_resource_type(type_val):
    if isinstance(type_val, ResourceType):
        return type_val.value
    type_str = str(type_val).strip()
    for t in ResourceType:
        if t.value.lower() == type_str.lower():
            return t.value
    # Check custom types
    custom = CustomResourceType.query.filter(db.func.lower(CustomResourceType.name) == type_str.lower()).first()
    if custom:
        return custom.name
    return type_str


# Route 9: GET /resources
@resources_bp.get("")
@resources_bp.get("/")
@login_required
def list_resources():
    is_admin = (
        current_user.role == UserRole.ADMIN
        or getattr(current_user.role, "value", None) == "Admin"
    )

    query = Resource.query
    if not is_admin:
        query = query.filter(Resource.is_active.is_(True))

    resources = query.order_by(Resource.name.asc()).all()

    now = datetime.now(timezone.utc).replace(tzinfo=None)

    # Precompute which resources have future ALLOCATED bookings
    future_allocations = (
        db.session.query(ResourceAllocation.resource_id)
        .filter(
            ResourceAllocation.status == AllocationStatus.ALLOCATED,
            ResourceAllocation.start_time > now,
        )
        .distinct()
        .all()
    )
    resources_with_future_bookings = {row[0] for row in future_allocations}

    # Collect distinct type values for the filter dropdown
    type_choices = sorted({r.type for r in resources})

    return render_template(
        "resources/list.html",
        resources=resources,
        resources_with_future_bookings=resources_with_future_bookings,
        is_admin=is_admin,
        type_choices=type_choices,
    )


# Route 10: GET /resources/new
@resources_bp.get("/new")
@admin_required
def new_resource():
    form = ResourceForm()
    form.type.choices = _get_type_choices()
    form.owning_department_id.choices = _get_department_choices()
    return render_template(
        "resources/form.html",
        form=form,
        is_edit=False,
        resource=None,
        exempt_types=_get_exempt_types(),
    )


# Route 11: POST /resources/new
@resources_bp.post("/new")
@admin_required
def create_resource():
    form = ResourceForm()
    form.type.choices = _get_type_choices()
    form.owning_department_id.choices = _get_department_choices()

    if form.validate_on_submit():
        try:
            r_type = _parse_resource_type(form.type.data)
            type_str = r_type.value if hasattr(r_type, "value") else str(r_type)
            
            # Check capacity exemption
            is_exempt = type_str in CAPACITY_EXEMPT_TYPES
            if not is_exempt:
                custom_ct = CustomResourceType.query.filter(db.func.lower(CustomResourceType.name) == type_str.lower()).first()
                if custom_ct and custom_ct.is_capacity_exempt:
                    is_exempt = True

            capacity = None if is_exempt else form.capacity.data

            resource = Resource(
                name=form.name.data.strip(),
                type=type_str,
                capacity=capacity,
                owning_department_id=form.owning_department_id.data or None,
                is_active=form.is_active.data,
            )
            db.session.add(resource)
            db.session.commit()
            flash("Resource created successfully.", "success")
            return redirect(url_for("resources.list_resources"))
        except IntegrityError:
            db.session.rollback()
            flash(
                f"A resource named '{form.name.data.strip()}' of type {form.type.data} already exists.",
                "error",
            )
        except ValueError as err:
            db.session.rollback()
            flash(str(err), "error")
    else:
        for field, errors in form.errors.items():
            for error in errors:
                flash(error, "error")

    return render_template(
        "resources/form.html",
        form=form,
        is_edit=False,
        resource=None,
        exempt_types=_get_exempt_types(),
    ), 200


# Route 12: GET /resources/<int:resource_id>/edit
@resources_bp.get("/<int:resource_id>/edit")
@admin_required
def edit_resource(resource_id: int):
    resource = Resource.query.get_or_404(resource_id)
    form = ResourceForm(obj=resource)
    form.type.choices = _get_type_choices()
    form.owning_department_id.choices = _get_department_choices()
    form.type.data = resource.type.value if hasattr(resource.type, "value") else str(resource.type)

    if resource.owning_department_id:
        form.owning_department_id.data = resource.owning_department_id

    return render_template(
        "resources/form.html",
        form=form,
        is_edit=True,
        resource=resource,
        exempt_types=_get_exempt_types(),
    )


# Route 13: POST /resources/<int:resource_id>/edit
@resources_bp.post("/<int:resource_id>/edit")
@admin_required
def update_resource(resource_id: int):
    resource = Resource.query.get_or_404(resource_id)
    form = ResourceForm()
    form.type.choices = _get_type_choices()
    form.owning_department_id.choices = _get_department_choices()

    if form.validate_on_submit():
        try:
            r_type = _parse_resource_type(form.type.data)
            type_str = r_type.value if hasattr(r_type, "value") else str(r_type)

            is_exempt = type_str in CAPACITY_EXEMPT_TYPES
            if not is_exempt:
                custom_ct = CustomResourceType.query.filter(db.func.lower(CustomResourceType.name) == type_str.lower()).first()
                if custom_ct and custom_ct.is_capacity_exempt:
                    is_exempt = True

            capacity = None if is_exempt else form.capacity.data

            resource.name = form.name.data.strip()
            resource.type = type_str
            resource.capacity = capacity
            resource.owning_department_id = form.owning_department_id.data or None
            resource.is_active = form.is_active.data
            db.session.commit()
            flash("Resource updated successfully.", "success")
            return redirect(url_for("resources.list_resources"))
        except IntegrityError:
            db.session.rollback()
            flash(
                f"A resource named '{form.name.data.strip()}' of type {form.type.data} already exists.",
                "error",
            )
        except ValueError as err:
            db.session.rollback()
            flash(str(err), "error")
    else:
        for field, errors in form.errors.items():
            for error in errors:
                flash(error, "error")

    return render_template(
        "resources/form.html",
        form=form,
        is_edit=True,
        resource=resource,
        exempt_types=_get_exempt_types(),
    ), 200


# Route 14: POST /resources/<int:resource_id>/toggle-active
@resources_bp.post("/<int:resource_id>/toggle-active")
@admin_required
def toggle_active(resource_id: int):
    resource = Resource.query.get_or_404(resource_id)
    resource.is_active = not resource.is_active
    db.session.commit()
    status_str = "activated" if resource.is_active else "deactivated"
    flash(f"Resource '{resource.name}' has been {status_str}.", "success")
    return redirect(url_for("resources.list_resources"))


# AJAX helper: GET /resources/by-type/<type>
@resources_bp.get("/by-type/<string:resource_type>")
@login_required
def by_type(resource_type: str):
    matched_type_str = None
    for t in ResourceType:
        if t.value.lower() == resource_type.lower():
            matched_type_str = t.value
            break

    if not matched_type_str:
        custom_t = CustomResourceType.query.filter(
            db.func.lower(CustomResourceType.name) == resource_type.lower()
        ).first()
        if custom_t:
            matched_type_str = custom_t.name

    if not matched_type_str:
        # Fallback to direct string match
        matched_type_str = resource_type

    resources = (
        Resource.query.filter(
            db.func.lower(Resource.type) == matched_type_str.lower(),
            Resource.is_active.is_(True),
        )
        .order_by(Resource.name.asc())
        .all()
    )

    return jsonify(
        {
            "resources": [
                {
                    "id": r.id,
                    "name": r.name,
                    "type": r.type.value if hasattr(r.type, "value") else str(r.type),
                    "capacity": r.capacity,
                    "department": r.owning_department.code if r.owning_department else "Shared",
                }
                for r in resources
            ]
        }
    )
