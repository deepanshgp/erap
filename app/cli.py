from datetime import datetime, timedelta

import click
from werkzeug.security import generate_password_hash

from app.extensions import db
from app.models import (
    AllocationStatus,
    ApprovalScope,
    ApprovalStatus,
    ApprovalStep,
    Department,
    Event,
    EventStatus,
    Organization,
    OrganizationMembership,
    OrganizationPosition,
    OrganizationType,
    RequestStatus,
    Resource,
    ResourceAllocation,
    ResourceRequest,
    ResourceRequestItem,
    ResourceType,
    User,
    UserRole,
)


SEED_CREDENTIALS = {
    "admin@erap.edu": "admin123",
    "cse.organizer@erap.edu": "organizer123",
    "mech.organizer@erap.edu": "organizer123",
}


def register_cli(app):
    app.cli.add_command(seed_db_command)


def _print_credentials():
    click.echo("Seed credentials:")
    for email, password in SEED_CREDENTIALS.items():
        click.echo(f"  {email} / {password}")


def _database_has_seed_data():
    seed_tables = (Department, Organization, User, Resource, Event, ResourceAllocation)
    return any(db.session.query(model.id).first() is not None for model in seed_tables)


@click.command("seed-db")
def seed_db_command():
    """Populate the database with ERAP demo data."""
    if _database_has_seed_data():
        click.echo("Database already contains seed-bearing rows; skipping seed insert.")
        _print_credentials()
        return

    cse = Department(name="Computer Science", code="CSE")
    mech = Department(name="Mechanical Engineering", code="MECH")

    student_council = Organization(
        name="Student Council",
        org_type=OrganizationType.COUNCIL,
        parent_department=None,
    )
    coding_club = Organization(
        name="Coding Club",
        org_type=OrganizationType.CLUB,
        parent_department=cse,
    )

    admin = User(
        name="ERAP Admin",
        email="admin@erap.edu",
        password_hash=generate_password_hash(SEED_CREDENTIALS["admin@erap.edu"]),
        role=UserRole.ADMIN,
        department_id=None,
    )
    cse_organizer = User(
        name="CSE Organizer",
        email="cse.organizer@erap.edu",
        password_hash=generate_password_hash(SEED_CREDENTIALS["cse.organizer@erap.edu"]),
        role=UserRole.ORGANIZER,
        department=cse,
    )
    mech_organizer = User(
        name="Mechanical Organizer",
        email="mech.organizer@erap.edu",
        password_hash=generate_password_hash(SEED_CREDENTIALS["mech.organizer@erap.edu"]),
        role=UserRole.ORGANIZER,
        department=mech,
    )

    memberships = [
        OrganizationMembership(
            user=cse_organizer,
            organization=coding_club,
            position=OrganizationPosition.COORDINATOR,
        ),
        OrganizationMembership(
            user=mech_organizer,
            organization=student_council,
            position=OrganizationPosition.MEMBER,
        ),
        OrganizationMembership(
            user=admin,
            organization=student_council,
            position=OrganizationPosition.FACULTY_ADVISOR,
        ),
    ]

    main_auditorium = Resource(
        name="Main Auditorium",
        type=ResourceType.AUDITORIUM,
        capacity=300,
        is_active=True,
    )
    seminar_hall = Resource(
        name="Seminar Hall",
        type=ResourceType.AUDITORIUM,
        capacity=150,
        is_active=True,
    )
    cse_lab = Resource(
        name="CSE Lab 1",
        type=ResourceType.LABORATORY,
        capacity=60,
        is_active=True,
        owning_department=cse,
    )
    mech_lab = Resource(
        name="MECH CAD Lab",
        type=ResourceType.LABORATORY,
        capacity=45,
        is_active=True,
        owning_department=mech,
    )
    projector = Resource(
        name="Portable Projector A",
        type=ResourceType.PROJECTOR,
        capacity=None,
        is_active=True,
    )
    microphone = Resource(
        name="Wireless Microphone Kit",
        type=ResourceType.MICROPHONE,
        capacity=None,
        is_active=True,
    )
    camera = Resource(
        name="Media Camera",
        type=ResourceType.CAMERA,
        capacity=None,
        is_active=False,
    )
    computer = Resource(
        name="Computer Lab Workstation",
        type=ResourceType.COMPUTER,
        capacity=1,
        is_active=True,
        owning_department=cse,
    )

    starts_at = datetime(2026, 9, 20, 9, 0)
    events = [
        Event(
            name="Draft Coding Orientation",
            organizer=cse_organizer,
            hosting_department=cse,
            hosting_organization=coding_club,
            expected_attendance=80,
            start_time=starts_at,
            end_time=starts_at + timedelta(hours=2),
            status=EventStatus.DRAFT,
        ),
        Event(
            name="Pending Robotics Workshop",
            organizer=cse_organizer,
            hosting_department=cse,
            hosting_organization=coding_club,
            expected_attendance=55,
            start_time=starts_at + timedelta(days=1),
            end_time=starts_at + timedelta(days=1, hours=3),
            status=EventStatus.PENDING,
        ),
        Event(
            name="Approved CAD Bootcamp",
            organizer=mech_organizer,
            hosting_department=mech,
            expected_attendance=40,
            start_time=starts_at + timedelta(days=2),
            end_time=starts_at + timedelta(days=2, hours=3),
            status=EventStatus.APPROVED,
        ),
        Event(
            name="Rejected Drone Demo",
            organizer=mech_organizer,
            hosting_department=mech,
            hosting_organization=student_council,
            expected_attendance=120,
            start_time=starts_at + timedelta(days=3),
            end_time=starts_at + timedelta(days=3, hours=2),
            status=EventStatus.REJECTED,
        ),
        Event(
            name="Cancelled Freshers Hall Booking",
            organizer=cse_organizer,
            hosting_department=cse,
            expected_attendance=220,
            start_time=starts_at + timedelta(days=4),
            end_time=starts_at + timedelta(days=4, hours=4),
            status=EventStatus.CANCELLED,
        ),
        Event(
            name="Completed Student Council Meetup",
            organizer=mech_organizer,
            hosting_department=mech,
            hosting_organization=student_council,
            expected_attendance=90,
            start_time=starts_at - timedelta(days=10),
            end_time=starts_at - timedelta(days=10) + timedelta(hours=2),
            status=EventStatus.COMPLETED,
        ),
    ]

    booking_start = datetime(2026, 9, 25, 10, 0)
    booking_end = datetime(2026, 9, 25, 14, 0)
    allocated_request = ResourceRequest(
        event=events[1],
        on_behalf_of_organization=coding_club,
        requested_start=booking_start,
        requested_end=booking_end,
        status=RequestStatus.ALLOCATED,
    )
    allocated_item = ResourceRequestItem(
        resource_request=allocated_request,
        resource=main_auditorium,
        quantity=1,
        status=RequestStatus.ALLOCATED,
    )
    allocated_booking = ResourceAllocation(
        request_item=allocated_item,
        resource=main_auditorium,
        event=events[1],
        start_time=booking_start,
        end_time=booking_end,
        status=AllocationStatus.ALLOCATED,
    )

    cross_department_request = ResourceRequest(
        event=events[0],
        on_behalf_of_organization=coding_club,
        requested_start=starts_at,
        requested_end=starts_at + timedelta(hours=2),
        status=RequestStatus.PENDING,
    )
    cross_department_item = ResourceRequestItem(
        resource_request=cross_department_request,
        resource=mech_lab,
        quantity=1,
        status=RequestStatus.PENDING,
    )
    approval_steps = [
        ApprovalStep(
            resource_request=cross_department_request,
            step_number=1,
            approver_scope=ApprovalScope.INSTITUTE_ADMIN,
            status=ApprovalStatus.PENDING,
        ),
        ApprovalStep(
            resource_request=cross_department_request,
            step_number=2,
            approver_scope=ApprovalScope.OWNING_DEPARTMENT,
            approver_department=mech,
            status=ApprovalStatus.PENDING,
        ),
    ]

    db.session.add_all(
        [
            cse,
            mech,
            student_council,
            coding_club,
            admin,
            cse_organizer,
            mech_organizer,
            *memberships,
            main_auditorium,
            seminar_hall,
            cse_lab,
            mech_lab,
            projector,
            microphone,
            camera,
            computer,
            *events,
            allocated_request,
            allocated_item,
            allocated_booking,
            cross_department_request,
            cross_department_item,
            *approval_steps,
        ]
    )
    db.session.commit()

    click.echo("Seed database populated.")
    click.echo(
        "Manual conflict fixture: Main Auditorium is allocated on "
        "2026-09-25 from 10:00 to 14:00."
    )
    click.echo("A same-resource request from 12:00 to 16:00 should conflict.")
    click.echo("A same-resource request from 14:00 to 16:00 should be adjacent.")
    _print_credentials()
