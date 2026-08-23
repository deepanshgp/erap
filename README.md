# ERAP — College Event Resource Allocation Platform

ERAP is a production-grade, multi-role web platform designed for academic institutions to manage, schedule, and allocate campus resources (auditoriums, labs, audio-visual kits, computing equipment) conflict-free with deterministic multi-step approval workflows.

Built with **Flask**, **SQLAlchemy**, and **PostgreSQL** (SQLite for local development), ERAP is deployed on [Render]([https://erap-2kin.onrender.com]) and features a modern, responsive UI with real-time search, filtering, and client-side interactivity.

---

## Table of Contents

- [Features](#features)
- [Tech Stack](#tech-stack)
- [Project Structure](#project-structure)
- [Quickstart & Installation](#quickstart--installation)
- [Seed Credentials & Roles](#seed-credentials--roles)
- [Database Architecture & Migrations](#database-architecture--migrations)
- [Core Business Logic](#core-business-logic)
- [Approval Workflow](#approval-workflow)
- [Running the Automated Test Suite](#running-the-automated-test-suite)
- [Important Assumptions & System Invariants](#important-assumptions--system-invariants)
- [Known Limitations](#known-limitations)

---
## Features

- **Multi-Role Access Control** — Admin and Organizer roles with role-based route protection.
- **Full Event Lifecycle** — Draft → Pending → Approved → Completed / Cancelled / Rejected.
- **Conflict-Free Resource Booking** — Half-open interval overlap detection prevents double-booking while allowing back-to-back scheduling.
- **Multi-Resource Atomic Allocation** — All-or-nothing booking of multiple resources per event (e.g., Auditorium + Projector + Microphone).
- **Alternative Resource Suggestions** — When a resource is unavailable, the system suggests eligible substitutes ranked by smallest suitable capacity.
- **Multi-Step Approval Workflows** — Cross-department resource requests require both Institute Admin and Owning Department approval.
- **Custom Resource Types** — Admins can create custom resource types beyond the built-in set (Auditorium, Laboratory, Projector, Microphone, Camera, Computer).
- **Real-Time Availability Checker** — Interactive calendar-based tool to check resource availability before making requests.
- **Search & Filter** — Client-side instant search and type/status filtering on the resources page.
- **User Management** — Admin panel for creating, editing, and deleting user accounts.
- **Responsive UI** — Modern sidebar layout with Tailwind CSS, custom animations, and Google Fonts (Outfit, Inter).
- **CSRF Protection** — All forms protected via Flask-WTF CSRF tokens.
- **Comprehensive Error Handling** — Custom error pages for 400, 403, 404, and 500 errors with automatic session rollback on unhandled exceptions.

---

## Tech Stack

| Layer | Technology |
|---|---|
| **Backend** | Python 3.11+, Flask 3.1, SQLAlchemy, Flask-Migrate (Alembic) |
| **Database** | PostgreSQL (production on Render), SQLite (local development) |
| **Auth** | Flask-Login (session-based), Werkzeug password hashing |
| **Forms** | Flask-WTF, WTForms with server-side validation |
| **WSGI Server** | Gunicorn |
| **Frontend** | Jinja2 templates, Tailwind CSS (CDN), vanilla JavaScript |
| **Testing** | pytest, pytest-flask |
| **Deployment** | Render (render.yaml IaC blueprint) |

---

## Project Structure

```
erap/
├── app/
│   ├── __init__.py          # Flask app factory (create_app)
│   ├── config.py            # Dev / Testing / Production config classes
│   ├── extensions.py        # SQLAlchemy, Migrate, CSRF, LoginManager instances
│   ├── cli.py               # `flask seed-db` CLI command
│   ├── models/
│   │   ├── __init__.py      # Model exports
│   │   ├── user.py          # User, UserRole
│   │   ├── department.py    # Department, Organization, OrganizationMembership
│   │   ├── event.py         # Event, EventStatus
│   │   ├── resource.py      # Resource, ResourceType
│   │   ├── request.py       # ResourceRequest, ResourceRequestItem, RequestStatus
│   │   ├── allocation.py    # ResourceAllocation, AllocationStatus
│   │   ├── approval.py      # ApprovalStep, ApprovalScope, ApprovalStatus
│   │   └── custom_type.py   # CustomResourceType
│   ├── routes/
│   │   ├── admin.py         # Admin panel (user & custom type CRUD)
│   │   ├── auth.py          # Login / Logout
│   │   ├── dashboard.py     # Dashboard homepage
│   │   ├── events.py        # Event CRUD & lifecycle
│   │   ├── resources.py     # Resource CRUD & toggle active
│   │   ├── requests.py      # Resource request submission & management
│   │   ├── availability.py  # Real-time availability checker (JSON API)
│   │   └── approvals.py     # Multi-step approval workflow
│   ├── services/
│   │   └── allocation_service.py  # Core booking logic (540 lines)
│   ├── forms/               # WTForms form classes
│   ├── templates/           # Jinja2 HTML templates
│   │   ├── base.html        # Master layout with sidebar
│   │   ├── partials/        # Navbar, flash messages, status badges
│   │   ├── dashboard/       # Dashboard page
│   │   ├── events/          # Event list, detail, create/edit forms
│   │   ├── resources/       # Resource list, create/edit forms
│   │   ├── requests/        # Request list, detail, create form
│   │   ├── availability/    # Availability checker
│   │   ├── approvals/       # Approval queue
│   │   ├── admin/           # Admin panel pages
│   │   ├── auth/            # Login page
│   │   └── errors/          # 400, 403, 404, 500 error pages
│   ├── static/js/           # Client-side JavaScript
│   └── utils/
│       └── decorators.py    # @admin_required, assert_owns_event
├── migrations/              # Alembic migration versions
├── tests/                   # pytest test suite (13 test files, 78 tests)
├── scripts/                 # Utility scripts
├── wsgi.py                  # WSGI entrypoint
├── Procfile                 # Gunicorn start command
├── build.sh                 # Render build script
├── render.yaml              # Render IaC blueprint
├── requirements.txt         # Pinned Python dependencies
├── pyproject.toml           # Pyright / Pylance config
├── .env.example             # Environment variable template
└── .gitignore
```

---

## Quickstart & Installation

### Prerequisites
- Python 3.10+ (tested on Python 3.11 / 3.12 / 3.13)
- `pip` and virtual environment support (`venv`)

### Step-by-Step Setup

1. **Clone the repository and enter the directory:**
   ```bash
   git clone <repository_url>
   cd erap
   ```

2. **Create and activate a virtual environment:**
   - **Linux / macOS:**
     ```bash
     python3 -m venv venv
     source venv/bin/activate
     ```
   - **Windows (PowerShell):**
     ```powershell
     python -m venv venv
     .\venv\Scripts\Activate.ps1
     ```

3. **Install pinned dependencies:**
   ```bash
   pip install -r requirements.txt
   ```

4. **Configure Environment Variables:**
   ```bash
   cp .env.example .env
   ```
   *(On Windows Command Prompt: `copy .env.example .env`)*

5. **Run database migrations:**
   ```bash
   flask db upgrade
   ```

6. **Seed the database with demo accounts, departments, and resources:**
   ```bash
   flask seed-db
   ```

7. **Start the development server:**
   ```bash
   flask run
   ```
   The application will be live at `http://127.0.0.1:5000`.

---

## Seed Credentials & Roles

The `flask seed-db` command creates three default accounts across different roles and departments. **It is idempotent** — running it multiple times is safe; it skips seeding if data already exists.

| Email | Password | Role | Department / Scope |
|---|---|---|---|
| `admin@erap.edu` | `admin123` | **Admin** | Campus-Wide / Institute Administrator |
| `cse.organizer@erap.edu` | `organizer123` | **Organizer** | Computer Science (Coordinator: Coding Club) |
| `mech.organizer@erap.edu` | `organizer123` | **Organizer** | Mechanical Engineering |

### Seeded Resources

| Resource | Type | Capacity | Department |
|---|---|---|---|
| Main Auditorium | Auditorium | 300 | Shared Pool |
| Seminar Hall | Auditorium | 150 | Shared Pool |
| CSE Lab 1 | Laboratory | 60 | CSE |
| MECH CAD Lab | Laboratory | 45 | MECH |
| Portable Projector A | Projector | — | Shared Pool |
| Wireless Microphone Kit | Microphone | — | Shared Pool |
| Media Camera | Camera | — | Shared Pool (Inactive) |
| Computer Lab Workstation | Computer | 1 | CSE |

### Seeded Events

The seed data includes 6 events across all lifecycle states (Draft, Pending, Approved, Rejected, Cancelled, Completed), plus pre-configured resource requests, allocations, and approval steps to demonstrate the full workflow.

---

## Database Architecture & Migrations

### Entity Relationship Overview

```
Users ──────────┐
                │ organizer_id
Departments ─┬──┼── Events ─── ResourceRequests ─── ResourceRequestItems
             │  │                    │                       │
Organizations┘  │          ApprovalSteps              ResourceAllocations
                │
             Resources
```

### Database Models

| Model | Table | Purpose |
|---|---|---|
| `User` | `users` | User accounts with role (Admin / Organizer) |
| `Department` | `departments` | Academic departments (CSE, MECH, etc.) |
| `Organization` | `organizations` | Student bodies (Clubs, Councils, Committees, Cells) |
| `OrganizationMembership` | `organization_memberships` | User ↔ Organization (Member / Coordinator / FacultyAdvisor) |
| `Event` | `events` | Campus events with lifecycle status |
| `Resource` | `resources` | Bookable assets (auditoriums, labs, equipment) |
| `CustomResourceType` | `custom_resource_types` | Admin-defined resource types |
| `ResourceRequest` | `resource_requests` | Booking requests tied to events |
| `ResourceRequestItem` | `resource_request_items` | Individual resource line items in a request |
| `ResourceAllocation` | `resource_allocations` | Confirmed bookings |
| `ApprovalStep` | `approval_steps` | Multi-step approval chain |

### Engine & Migrations

- **Development:** SQLite (stored at `instance/erap.db`)
- **Production (Render):** PostgreSQL, auto-provisioned via `render.yaml`
- **Migrations:** Alembic via Flask-Migrate. All schema alterations are version-controlled in `migrations/versions/`.
- **PostgreSQL compatibility:** Migrations handle the SQLite ↔ PostgreSQL enum difference (SQLite uses CHECK constraints; PostgreSQL uses native ENUM types) via runtime dialect detection.

### Resetting the Database (Local)

```bash
# Delete local SQLite database
rm instance/erap.db erap.db 2>/dev/null

# Re-run migrations and seed
flask db upgrade
flask seed-db
```

---

## Core Business Logic

All booking logic is centralized in `app/services/allocation_service.py` (~540 lines).

### Conflict Detection

A requested window [S_req, E_req) conflicts with an existing confirmed allocation [S_exist, E_exist) if and only if:

```
Start_req < End_exist  AND  End_req > Start_exist
```

#### Why Adjacency Is NOT a Conflict

ERAP uses **half-open interval semantics** [S, E). If Event A is booked from `10:00` to `14:00` and Event B is requested from `14:00` to `16:00`:
- `Start_B (14:00) < End_A (14:00)` is **False**.
- Because the strict inequality fails, no overlap is registered and Event B is safely booked. This allows seamless back-to-back room utilization.

### Alternative Resource Selection

When a requested resource is unavailable (due to schedule conflict, inactive status, or insufficient capacity), ERAP queries candidate substitutes via `find_alternative_resources()`.

A resource is eligible as an alternative if it satisfies **all criteria**:
1. **Same Resource Type** — Matches the requested type (e.g., `Auditorium` or `Laboratory`).
2. **Active Status** — `is_active == True`.
3. **Capacity Suitability** — For capacity-bearing assets, `capacity >= event.expected_attendance`.
4. **Availability** — Has zero overlapping `Allocated` bookings during the requested window.
5. **Self-Exclusion** — The failed resource itself is never suggested as its own alternative.

**Ranking:** Eligible alternatives are sorted with **smallest suitable capacity first** (`ORDER BY capacity ASC, name ASC`). This preserves larger halls for larger upcoming events.

### Atomic Multi-Resource Allocation

When an event requests multiple resources (e.g., Auditorium + Projector + Microphone):
- Allocation is strictly **all-or-nothing**.
- The service wraps item allocations in a database transaction with SQL savepoints.
- If even one item fails validation or hits a concurrency conflict, the entire transaction is rolled back, zero allocations are written, and alternatives are returned for failed items.

---

## Approval Workflow

### Same-Department Resources
If the organizer's department matches the resource's owning department (or the resource is in the shared pool):
- **No extra approval required** — the request is auto-approved and allocated immediately.

### Cross-Department Resources
If an organizer requests a resource owned by a different department:
1. **Step 1 — Institute Admin Approval** (`ApprovalScope.INSTITUTE_ADMIN`)
2. **Step 2 — Owning Department Approval** (`ApprovalScope.OWNING_DEPARTMENT`)

Both steps must be approved for the request to proceed. If any step is rejected, the entire request is rejected.

### Approval Queue
- **Admins** see all pending `INSTITUTE_ADMIN` scoped steps.
- **Organizers** see `OWNING_DEPARTMENT` scoped steps for their department.

---
## Running the Automated Test Suite

ERAP includes 78 tests across 13 test files covering:

- **Model constraints** — Negative attendance, duplicate resources, membership uniqueness
- **Allocation service** (T1–T21) — Overlap detection, adjacency, cancellation, cross-department approval, concurrent double-submit
- **WTForms validation** — Required fields, time range validation, negative capacity
- **Route authorization** — Admin-only routes return 403 for organizers, unauthenticated access redirects to login
- **Error handling** — Custom error pages, no stack trace leakage

```bash
# Run all tests
python -m pytest -v

# Run a specific test file
python -m pytest tests/test_allocation_service.py -v

# Run with short tracebacks
python -m pytest --tb=short
```
---
## Important Assumptions & System Invariants

1. **User Provisioning:** There is no public self-registration. All user accounts and department assignments are provisioned by an Administrator or the seed process.

2. **Concurrency Model:**
   - SQLite (dev): Concurrent requests are protected via nested savepoints and unique constraints.
   - PostgreSQL (prod): Uses database-level transaction isolation for safe concurrent booking.

3. **UI Date Policy:** A client-side validator prevents scheduling events or resource requests in the past (`start_time < now`), keeping schedules strictly forward-looking.

4. **Capacity-Exempt Types:** Projectors, Microphones, Cameras (and custom types marked as exempt) do not have meaningful seating capacity (`capacity = NULL`), and their capacity inputs are dynamically hidden in the UI.

5. **Event Status Lifecycle:**
   ```
   Draft → Pending → Approved → Completed
                   ↘ Rejected
   Any state → Cancelled (except Completed)
   ```
---

## Known Limitations

- **Department Scoping for Faculty Approvers:** Approval queue is filtered by `department_id`. Multi-department joint appointments are handled via the Institute Administrator queue.
- **No Email Notifications:** Approval decisions and status changes are not emailed to users.
- **No Recurring Events:** Each event is a one-time booking; recurring schedules must be created individually.
- **Single Timezone:** All times are UTC internally; no timezone-aware display.
