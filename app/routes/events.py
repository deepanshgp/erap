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
from app.forms import EventForm
from app.models import (
    Department,
    Event,
    EventStatus,
    Organization,
    OrganizationMembership,
    OrganizationPosition,
    User,
    UserRole,
)
from app.services.allocation_service import cancel_event
from app.utils.decorators import assert_owns_event

events_bp = Blueprint("events", __name__, url_prefix="/events")


def _get_department_choices():
    departments = Department.query.order_by(Department.name.asc()).all()
    return [(0, "None / Shared Pool")] + [(d.id, f"{d.name} ({d.code})") for d in departments]


def _get_organization_choices(user):
    is_admin = user.role == UserRole.ADMIN or getattr(user.role, "value", None) == "Admin"
    if is_admin:
        orgs = Organization.query.order_by(Organization.name.asc()).all()
    else:
        # User is Coordinator or FacultyAdvisor
        allowed_positions = [OrganizationPosition.COORDINATOR, OrganizationPosition.FACULTY_ADVISOR]
        memberships = OrganizationMembership.query.filter(
            OrganizationMembership.user_id == user.id,
            OrganizationMembership.position.in_(allowed_positions),
        ).all()
        org_ids = [m.organization_id for m in memberships]
        orgs = Organization.query.filter(Organization.id.in_(org_ids)).order_by(Organization.name.asc()).all() if org_ids else []

    return [(0, "None")] + [(o.id, f"{o.name} ({o.org_type.value})") for o in orgs]


# Route 2: GET /events
@events_bp.get("")
@events_bp.get("/")
@login_required
def list_events():
    status_filter = request.args.get("status", "").strip()
    date_from_str = request.args.get("date_from", "").strip()
    date_to_str = request.args.get("date_to", "").strip()
    organizer_query = request.args.get("organizer", "").strip()
    page = request.args.get("page", 1, type=int)

    query = Event.query.join(User, Event.organizer_id == User.id)

    if status_filter:
        for st in EventStatus:
            if st.value.lower() == status_filter.lower():
                query = query.filter(Event.status == st)
                break

    if date_from_str:
        try:
            date_from = datetime.strptime(date_from_str, "%Y-%m-%d")
            query = query.filter(Event.start_time >= date_from)
        except ValueError:
            pass

    if date_to_str:
        try:
            date_to = datetime.strptime(date_to_str, "%Y-%m-%d").replace(hour=23, minute=59, second=59)
            query = query.filter(Event.start_time <= date_to)
        except ValueError:
            pass

    if organizer_query:
        query = query.filter(User.name.ilike(f"%{organizer_query}%"))

    query = query.order_by(Event.start_time.desc())
    pagination = query.paginate(page=page, per_page=10, error_out=False)

    return render_template(
        "events/list.html",
        pagination=pagination,
        events=pagination.items,
        all_statuses=[s.value for s in EventStatus],
        current_status=status_filter,
        date_from=date_from_str,
        date_to=date_to_str,
        organizer_query=organizer_query,
    )


# Route 3: GET /events/new
@events_bp.get("/new")
@login_required
def new_event():
    form = EventForm()
    form.hosting_department_id.choices = _get_department_choices()
    form.hosting_organization_id.choices = _get_organization_choices(current_user)
    return render_template("events/form.html", form=form, is_edit=False, event=None)


# Route 4: POST /events/new
@events_bp.post("/new")
@login_required
def create_event():
    form = EventForm()
    form.hosting_department_id.choices = _get_department_choices()
    form.hosting_organization_id.choices = _get_organization_choices(current_user)

    if form.validate_on_submit():
        try:
            event = Event(
                name=form.name.data.strip(),
                organizer_id=current_user.id,
                hosting_department_id=form.hosting_department_id.data or None,
                hosting_organization_id=form.hosting_organization_id.data or None,
                expected_attendance=form.expected_attendance.data,
                start_time=form.start_time.data,
                end_time=form.end_time.data,
                status=EventStatus.DRAFT,
            )
            db.session.add(event)
            db.session.commit()
            flash("Event created successfully.", "success")
            return redirect(url_for("events.detail", event_id=event.id))
        except ValueError as err:
            db.session.rollback()
            flash(str(err), "error")
    else:
        for field, errors in form.errors.items():
            for error in errors:
                flash(error, "error")

    return render_template("events/form.html", form=form, is_edit=False, event=None), 200


# Route 5: GET /events/<int:event_id>
@events_bp.get("/<int:event_id>")
@login_required
def detail(event_id: int):
    event = Event.query.get_or_404(event_id)
    return render_template("events/detail.html", event=event)


# Route 6: GET /events/<int:event_id>/edit
@events_bp.get("/<int:event_id>/edit")
@login_required
def edit_event(event_id: int):
    event = Event.query.get_or_404(event_id)
    assert_owns_event(event)

    form = EventForm(obj=event)
    form.hosting_department_id.choices = _get_department_choices()
    form.hosting_organization_id.choices = _get_organization_choices(current_user)

    if event.hosting_department_id:
        form.hosting_department_id.data = event.hosting_department_id
    if event.hosting_organization_id:
        form.hosting_organization_id.data = event.hosting_organization_id

    return render_template("events/form.html", form=form, is_edit=True, event=event)


# Route 7: POST /events/<int:event_id>/edit
@events_bp.post("/<int:event_id>/edit")
@login_required
def update_event(event_id: int):
    event = Event.query.get_or_404(event_id)
    assert_owns_event(event)

    form = EventForm()
    form.hosting_department_id.choices = _get_department_choices()
    form.hosting_organization_id.choices = _get_organization_choices(current_user)

    if form.validate_on_submit():
        try:
            event.name = form.name.data.strip()
            event.hosting_department_id = form.hosting_department_id.data or None
            event.hosting_organization_id = form.hosting_organization_id.data or None
            event.expected_attendance = form.expected_attendance.data
            event.start_time = form.start_time.data
            event.end_time = form.end_time.data
            db.session.commit()
            flash("Event updated successfully.", "success")
            return redirect(url_for("events.detail", event_id=event.id))
        except ValueError as err:
            db.session.rollback()
            flash(str(err), "error")
    else:
        for field, errors in form.errors.items():
            for error in errors:
                flash(error, "error")

    return render_template("events/form.html", form=form, is_edit=True, event=event), 200


# Route 8: POST /events/<int:event_id>/cancel
@events_bp.post("/<int:event_id>/cancel")
@login_required
def cancel_event_route(event_id: int):
    event = Event.query.get_or_404(event_id)
    assert_owns_event(event)

    cancel_event(event.id)
    flash("Event cancelled successfully.", "success")
    return redirect(url_for("events.detail", event_id=event.id))
