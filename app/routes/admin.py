from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from sqlalchemy.exc import IntegrityError
from werkzeug.security import generate_password_hash

from app.extensions import db
from app.forms import (
    DepartmentForm,
    OrganizationForm,
    ResourceTypeForm,
    UserCreateForm,
    UserEditForm,
)
from app.models import (
    CustomResourceType,
    Department,
    Organization,
    OrganizationType,
    User,
    UserRole,
)
from app.utils.decorators import admin_required

admin_bp = Blueprint("admin", __name__, url_prefix="/admin")


def _get_department_choices():
    departments = Department.query.order_by(Department.name.asc()).all()
    return [(0, "— None —")] + [(d.id, f"{d.name} ({d.code})") for d in departments]


# ──────────────────────────────────────────────────────────
# Admin home
# ──────────────────────────────────────────────────────────
@admin_bp.get("")
@admin_bp.get("/")
@admin_required
def index():
    depts = Department.query.order_by(Department.name.asc()).all()
    orgs = Organization.query.order_by(Organization.name.asc()).all()
    custom_types = CustomResourceType.query.order_by(CustomResourceType.name.asc()).all()
    users = User.query.order_by(User.name.asc()).all()
    return render_template(
        "admin/index.html",
        departments=depts,
        organizations=orgs,
        custom_types=custom_types,
        users=users,
    )



# ──────────────────────────────────────────────────────────
# Department CRUD
# ──────────────────────────────────────────────────────────
@admin_bp.get("/departments/new")
@admin_required
def new_department():
    form = DepartmentForm()
    return render_template("admin/department_form.html", form=form, is_edit=False)


@admin_bp.post("/departments/new")
@admin_required
def create_department():
    form = DepartmentForm()
    if form.validate_on_submit():
        try:
            dept = Department(
                name=form.name.data.strip(),
                code=form.code.data.strip().upper(),
            )
            db.session.add(dept)
            db.session.commit()
            flash(f"Department '{dept.name}' created successfully.", "success")
            return redirect(url_for("admin.index"))
        except IntegrityError:
            db.session.rollback()
            flash("A department with that name or code already exists.", "error")
    else:
        for field, errors in form.errors.items():
            for err in errors:
                flash(err, "error")
    return render_template("admin/department_form.html", form=form, is_edit=False), 200


@admin_bp.get("/departments/<int:dept_id>/edit")
@admin_required
def edit_department(dept_id: int):
    dept = Department.query.get_or_404(dept_id)
    form = DepartmentForm(obj=dept)
    return render_template("admin/department_form.html", form=form, is_edit=True, dept=dept)


@admin_bp.post("/departments/<int:dept_id>/edit")
@admin_required
def update_department(dept_id: int):
    dept = Department.query.get_or_404(dept_id)
    form = DepartmentForm()
    if form.validate_on_submit():
        try:
            dept.name = form.name.data.strip()
            dept.code = form.code.data.strip().upper()
            db.session.commit()
            flash(f"Department '{dept.name}' updated.", "success")
            return redirect(url_for("admin.index"))
        except IntegrityError:
            db.session.rollback()
            flash("A department with that name or code already exists.", "error")
    else:
        for field, errors in form.errors.items():
            for err in errors:
                flash(err, "error")
    return render_template("admin/department_form.html", form=form, is_edit=True, dept=dept), 200


# ──────────────────────────────────────────────────────────
# Organization CRUD
# ──────────────────────────────────────────────────────────
@admin_bp.get("/organizations/new")
@admin_required
def new_organization():
    form = OrganizationForm()
    form.parent_department_id.choices = _get_department_choices()
    return render_template("admin/organization_form.html", form=form, is_edit=False)


@admin_bp.post("/organizations/new")
@admin_required
def create_organization():
    form = OrganizationForm()
    form.parent_department_id.choices = _get_department_choices()
    if form.validate_on_submit():
        try:
            # Resolve org_type from string
            org_type = next(
                (t for t in OrganizationType if t.value == form.org_type.data), None
            )
            if org_type is None:
                flash("Invalid organization type.", "error")
                return render_template("admin/organization_form.html", form=form, is_edit=False), 200

            org = Organization(
                name=form.name.data.strip(),
                org_type=org_type,
                parent_department_id=form.parent_department_id.data or None,
            )
            db.session.add(org)
            db.session.commit()
            flash(f"Organization '{org.name}' created successfully.", "success")
            return redirect(url_for("admin.index"))
        except IntegrityError:
            db.session.rollback()
            flash("An organization with that name already exists.", "error")
    else:
        for field, errors in form.errors.items():
            for err in errors:
                flash(err, "error")
    return render_template("admin/organization_form.html", form=form, is_edit=False), 200


@admin_bp.get("/organizations/<int:org_id>/edit")
@admin_required
def edit_organization(org_id: int):
    org = Organization.query.get_or_404(org_id)
    form = OrganizationForm(obj=org)
    form.parent_department_id.choices = _get_department_choices()
    form.org_type.data = org.org_type.value
    if org.parent_department_id:
        form.parent_department_id.data = org.parent_department_id
    return render_template("admin/organization_form.html", form=form, is_edit=True, org=org)


@admin_bp.post("/organizations/<int:org_id>/edit")
@admin_required
def update_organization(org_id: int):
    org = Organization.query.get_or_404(org_id)
    form = OrganizationForm()
    form.parent_department_id.choices = _get_department_choices()
    if form.validate_on_submit():
        try:
            org_type = next(
                (t for t in OrganizationType if t.value == form.org_type.data), None
            )
            if org_type is None:
                flash("Invalid organization type.", "error")
                return render_template("admin/organization_form.html", form=form, is_edit=True, org=org), 200

            org.name = form.name.data.strip()
            org.org_type = org_type
            org.parent_department_id = form.parent_department_id.data or None
            db.session.commit()
            flash(f"Organization '{org.name}' updated.", "success")
            return redirect(url_for("admin.index"))
        except IntegrityError:
            db.session.rollback()
            flash("An organization with that name already exists.", "error")
    else:
        for field, errors in form.errors.items():
            for err in errors:
                flash(err, "error")
    return render_template("admin/organization_form.html", form=form, is_edit=True, org=org), 200


# ──────────────────────────────────────────────────────────
# Resource Type CRUD
# ──────────────────────────────────────────────────────────
@admin_bp.get("/resource-types/new")
@admin_required
def new_resource_type():
    form = ResourceTypeForm()
    return render_template("admin/resource_type_form.html", form=form, is_edit=False)


@admin_bp.post("/resource-types/new")
@admin_required
def create_resource_type():
    form = ResourceTypeForm()
    if form.validate_on_submit():
        try:
            ct = CustomResourceType(
                name=form.name.data.strip(),
                description=form.description.data.strip() if form.description.data else None,
                is_capacity_exempt=form.is_capacity_exempt.data,
            )
            db.session.add(ct)
            db.session.commit()
            flash(f"Resource type '{ct.name}' created.", "success")
            return redirect(url_for("admin.index"))
        except IntegrityError:
            db.session.rollback()
            flash("A resource type with that name already exists.", "error")
    else:
        for field, errors in form.errors.items():
            for err in errors:
                flash(err, "error")
    return render_template("admin/resource_type_form.html", form=form, is_edit=False), 200


@admin_bp.get("/resource-types/<int:ct_id>/edit")
@admin_required
def edit_resource_type(ct_id: int):
    ct = CustomResourceType.query.get_or_404(ct_id)
    form = ResourceTypeForm(obj=ct)
    return render_template("admin/resource_type_form.html", form=form, is_edit=True, ct=ct)


@admin_bp.post("/resource-types/<int:ct_id>/edit")
@admin_required
def update_resource_type(ct_id: int):
    ct = CustomResourceType.query.get_or_404(ct_id)
    form = ResourceTypeForm()
    if form.validate_on_submit():
        try:
            ct.name = form.name.data.strip()
            ct.description = form.description.data.strip() if form.description.data else None
            ct.is_capacity_exempt = form.is_capacity_exempt.data
            db.session.commit()
            flash(f"Resource type '{ct.name}' updated.", "success")
            return redirect(url_for("admin.index"))
        except IntegrityError:
            db.session.rollback()
            flash("A resource type with that name already exists.", "error")
    else:
        for field, errors in form.errors.items():
            for err in errors:
                flash(err, "error")
    return render_template("admin/resource_type_form.html", form=form, is_edit=True, ct=ct), 200


# ──────────────────────────────────────────────────────────
# User Management CRUD
# ──────────────────────────────────────────────────────────
@admin_bp.get("/users/new")
@admin_required
def new_user():
    form = UserCreateForm()
    form.department_id.choices = _get_department_choices()
    return render_template("admin/user_form.html", form=form, is_edit=False)


@admin_bp.post("/users/new")
@admin_required
def create_user():
    form = UserCreateForm()
    form.department_id.choices = _get_department_choices()
    if form.validate_on_submit():
        role_enum = UserRole.ADMIN if form.role.data == "Admin" else UserRole.ORGANIZER
        email_clean = form.email.data.strip().lower()

        existing_user = User.query.filter_by(email=email_clean).first()
        if existing_user:
            flash(f"A user with email '{email_clean}' already exists.", "error")
            return render_template("admin/user_form.html", form=form, is_edit=False), 200

        try:
            user = User(
                name=form.name.data.strip(),
                email=email_clean,
                password_hash=generate_password_hash(form.password.data.strip()),
                role=role_enum,
                department_id=form.department_id.data or None,
            )
            db.session.add(user)
            db.session.commit()
            flash(f"User '{user.name}' ({user.email}) created successfully.", "success")
            return redirect(url_for("admin.index"))
        except IntegrityError:
            db.session.rollback()
            flash("Failed to create user. Email may already be registered.", "error")
    else:
        for field, errors in form.errors.items():
            for err in errors:
                flash(err, "error")
    return render_template("admin/user_form.html", form=form, is_edit=False), 200


@admin_bp.get("/users/<int:user_id>/edit")
@admin_required
def edit_user(user_id: int):
    user = User.query.get_or_404(user_id)
    form = UserEditForm(obj=user)
    form.department_id.choices = _get_department_choices()
    form.role.data = user.role.value
    if user.department_id:
        form.department_id.data = user.department_id
    return render_template("admin/user_form.html", form=form, is_edit=True, user=user)


@admin_bp.post("/users/<int:user_id>/edit")
@admin_required
def update_user(user_id: int):
    user = User.query.get_or_404(user_id)
    form = UserEditForm()
    form.department_id.choices = _get_department_choices()
    if form.validate_on_submit():
        email_clean = form.email.data.strip().lower()
        existing_user = User.query.filter(User.email == email_clean, User.id != user.id).first()
        if existing_user:
            flash(f"A user with email '{email_clean}' already exists.", "error")
            return render_template("admin/user_form.html", form=form, is_edit=True, user=user), 200

        try:
            user.name = form.name.data.strip()
            user.email = email_clean
            user.role = UserRole.ADMIN if form.role.data == "Admin" else UserRole.ORGANIZER
            user.department_id = form.department_id.data or None

            # Only update password if a new one is provided
            if form.password.data and form.password.data.strip():
                user.password_hash = generate_password_hash(form.password.data.strip())

            db.session.commit()
            flash(f"User '{user.name}' updated successfully.", "success")
            return redirect(url_for("admin.index"))
        except IntegrityError:
            db.session.rollback()
            flash("An error occurred while updating the user.", "error")
    else:
        for field, errors in form.errors.items():
            for err in errors:
                flash(err, "error")
    return render_template("admin/user_form.html", form=form, is_edit=True, user=user), 200


@admin_bp.post("/users/<int:user_id>/delete")
@admin_required
def delete_user(user_id: int):
    user = User.query.get_or_404(user_id)
    if current_user.is_authenticated and current_user.id == user.id:
        flash("You cannot delete your own admin account.", "error")
        return redirect(url_for("admin.index"))

    try:
        user_name = user.name
        db.session.delete(user)
        db.session.commit()
        flash(f"User '{user_name}' deleted successfully.", "success")
    except IntegrityError:
        db.session.rollback()
        flash(f"Cannot delete user '{user.name}' because they have associated events, requests, or approvals.", "error")
    except Exception as exc:
        db.session.rollback()
        flash(f"Failed to delete user: {str(exc)}", "error")

    return redirect(url_for("admin.index"))

