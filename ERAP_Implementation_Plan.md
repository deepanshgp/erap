# ERAP — Master Implementation Plan
## College Event Resource Allocation System — Build Spec for a Coding Agent

**Status of this document:** This is the execution plan sitting on top of three already-finalized specs. It does not redefine anything they already settled — it sequences the build, pins exact deliverables per layer, and defines "done" criteria so an agent (or a reviewer) can verify correctness without re-deriving logic from scratch.

**Authoritative source documents (must not be contradicted):**
1. `Technical Assignment — PCE ERAP.pdf` (§ Technical Assignment) — the graded requirements
2. `ERAP Database Schema Documentation` — 10-entity data model, normalization analysis
3. `ERAP Functional Requirements Specification & Backend Logic Blueprint` — FR-1…FR-5, `allocation_service.py` reference implementation, Test Plan T1–T21
4. `ERAP — UI/UX & Route Specification` — routes, templates, forms, JS, error handling

If anything in this plan seems to conflict with one of the four docs above, the four docs win — flag the conflict rather than silently resolving it.

---

## 1. Tech Stack (pin these versions/choices)

| Layer | Choice | Notes |
|---|---|---|
| Language | Python 3.10+ | assignment-mandated |
| Web framework | Flask 3.x | assignment-mandated |
| ORM | Flask-SQLAlchemy 3.x | assignment-mandated |
| Migrations | Flask-Migrate (Alembic) | required by submission checklist ("Database setup/migration files") |
| DB | SQLite | assignment-mandated; schema is written to be Postgres-portable later (see FRS §6) but no migration is required for submission |
| Forms/CSRF | Flask-WTF | gives WTForms + CSRF protection for free |
| Auth/session | Flask-Login | simplest session-based auth that supports `current_user`, `@login_required` |
| Templates | Jinja2 | assignment-mandated |
| CSS | Tailwind CSS | assignment-mandated; use the Tailwind CLI build (`npx tailwindcss ...`) for a real production stylesheet, not the CDN `<script>`, for the hosted deliverable |
| JS | Vanilla JS, no framework | assignment says "basic JavaScript" |
| Testing | pytest + pytest-flask | for the FRS §7 Test Plan (T1–T21) |
| Env config | python-dotenv | reads `.env` / `.env.example` |
| WSGI server (prod) | Gunicorn | for the hosted deployment |

---

## 2. Non-Negotiable Design Constraints

These are pulled directly from the three source docs. A coding agent should treat violating any of these as a bug, even if tests still pass superficially.

1. **All business validation lives in `services/allocation_service.py` only.** Overlap detection, suitability (capacity/type/active), alternative suggestion, and atomic allocation are never re-implemented or duplicated in a route, a form validator, or a template. Routes call services and render results.
2. **Overlap condition is exact and strict:** `StartA < EndB AND EndA > StartB`. Adjacent bookings (one ends exactly when the other starts) are **not** a conflict. Do not use `<=`/`>=` anywhere in this check.
3. **All-or-nothing allocation** uses a nested transaction (`db.session.begin_nested()` / SAVEPOINT). If any requested resource fails re-validation at write time, the entire savepoint rolls back — zero allocations from that request, even the ones that individually passed.
4. **`ResourceAllocation.resource_id` and `.event_id` are write-once.** They are set exactly once, at allocation time, from the same transaction that reads them off `ResourceRequestItem`/`ResourceRequest`. No route or admin action ever updates them after creation (per schema doc §5's documented BCNF exception).
5. **Cancellation is always a status flip** (`Event.status → Cancelled`, `ResourceRequest.status → Cancelled`, `ResourceAllocation.status → Cancelled`), never a row delete. Audit history must survive cancellation.
6. **Inactive resources are filtered at the query level everywhere**, not only checked once at submit time — every dropdown, every availability search, every alternative-suggestion query excludes `is_active == False`.
7. **Alternative-resource search always:** matches type, is active, meets capacity (or capacity is type-exempt), is free for the requested window, excludes the originally-failing resource's own ID, and is ranked by capacity ascending (closest-fit first).
8. **No Python traceback ever reaches the browser.** A global `Exception` handler logs server-side and renders a generic error page; `DEBUG=False` outside local dev (a Flask debug-mode traceback page bypasses error handlers entirely if left on, so this must be enforced in `config.py`, not just assumed).
9. **Every enum is enforced at the DB level via CHECK constraints**, not just validated in Python — `Event.status`, `Resource.type`, `ResourceRequest.status`, `ResourceRequestItem.status`, `ResourceAllocation.status`, `ApprovalStep.approver_scope`/`status`, `User.role`, `Organization.org_type`, `OrganizationMembership.position`.
10. **Uniqueness constraints must exist exactly as specified:** `Resource(name, type)`, `ResourceAllocation(request_item_id)`, `OrganizationMembership(user_id, organization_id)`, `ResourceRequestItem(resource_request_id, resource_id)`, `Department.name`, `Department.code`, `User.email`.
11. **"2 Microphones" = two `ResourceRequestItem` rows against two distinct `Resource` rows**, never one row with `quantity=2` against a pooled count. This is a deliberate schema decision (schema doc §3.8) that keeps conflict-checking a per-resource interval comparison.
12. **Cross-department approval routing follows FRS §4 `_requires_owning_department_approval` exactly:** a resource needs an extra `OwningDepartment` `ApprovalStep` only when `owning_department_id` is set **and** differs from the event's `hosting_department_id`. One `InstituteAdmin` step is always required regardless.

---

## 3. Build Order and Why

```
1. Project scaffold + config + extensions
2. Database models + Alembic migration + seed script      ─┐
3. Auth (User already modeled) + role decorators            │  nothing above this
4. Service layer (FRS §4, verbatim) + unit tests (T1–T21)   │  line can be tested
                                                             ─┘  meaningfully without it
5. WTForms forms
6. Routes + blueprints, wired to services (one blueprint at a time)
7. Templates (base/partials first, then per-page)
8. Static assets: Tailwind build pipeline + 3 JS files
9. Error handling & flash messaging wiring
10. Manual QA against Test Plan T1–T21 + route-level scenarios
11. README + requirements.txt + .env.example + migration packaging
12. Deployment + hosted link
```

**Rationale:** the service layer is the entire graded core of this assignment ("main focus is on functionality, backend logic, database usage, validation" per the brief) and has zero UI dependency — it should be built and unit-tested against T1–T21 *before* a single template exists. Routes are then a thin translation layer with almost no logic of their own, which is only safe to write once the service layer is already proven correct. UI/JS come last because the brief explicitly deprioritizes visual polish.

---

## 4. Layer-by-Layer Deliverables

### 4.1 Models (`app/models/`)

One file per logical group, matching the schema doc's entity list exactly. For every model, the agent must implement: fields with exact types, nullability, `CHECK` constraints (via `__table_args__` and/or `@validates`), FK relationships with sensible `backref` names, and the two indexes called out in schema doc §6.

| File | Model(s) | Key constraints to implement |
|---|---|---|
| `department.py` | `Department` | `name` unique, `code` unique |
| `department.py` | `Organization` | `org_type` enum CHECK; `parent_department_id` nullable FK |
| `department.py` | `OrganizationMembership` | `position` enum CHECK; `UNIQUE(user_id, organization_id)` |
| `user.py` | `User` | `role` enum CHECK (`Admin`/`Organizer`); `email` unique+indexed; `department_id` nullable FK; password stored as hash only (never plaintext) |
| `event.py` | `Event` | `status` enum CHECK (6 values); `expected_attendance` CHECK `>= 0`; `CHECK(start_time < end_time)`; `@validates` for both on the Python side too (defense in depth, and to produce friendly form errors before hitting the DB) |
| `resource.py` | `Resource` | `type` enum CHECK (6 values); `capacity` nullable, `CHECK(capacity IS NULL OR capacity >= 0)`; `is_active` default `True`; `UNIQUE(name, type)`; `owning_department_id` nullable FK |
| `request.py` | `ResourceRequest` | `status` enum CHECK (5 values incl. `Allocated`); `CHECK(requested_start < requested_end)`; `rejection_reason` nullable `String(500)` |
| `request.py` | `ResourceRequestItem` | `status` enum CHECK; `quantity` CHECK `>= 1`, default `1`; `UNIQUE(resource_request_id, resource_id)` |
| `allocation.py` | `ResourceAllocation` | `status` enum CHECK (`Allocated`/`Cancelled`); `CHECK(start_time < end_time)`; `request_item_id` unique FK; **index** `(resource_id, status)`; **index** `(resource_id, start_time, end_time)` |
| `approval.py` | `ApprovalStep` | `approver_scope` enum CHECK (`InstituteAdmin`/`OwningDepartment`); `status` enum CHECK; `approver_department_id` nullable (set only when scope is `OwningDepartment`); `decided_by_user_id` nullable until decided |

**Validators to implement (SQLAlchemy `@validates`), mapped to FR IDs:**
- `Event.expected_attendance` → reject negative (FR-1.1)
- `Event.end_time`, `ResourceRequest.requested_end` → reject `end <= start` (FR-1.2)
- `Resource.capacity` → reject negative when not `None`

**Definition of done for this layer:** `flask shell` can import every model, `db.create_all()` succeeds with zero errors, and attempting to insert a row that violates any CHECK/UNIQUE above raises an `IntegrityError` (verify this manually or with a throwaway script before moving on).

### 4.2 Migrations & Seed Data

- Initialize Alembic via `flask db init`, generate the first migration via `flask db migrate -m "initial schema"`, and commit both `migrations/` and the generated seed script — this satisfies the submission checklist's "Database setup/migration files."
- Write `seed.py` (or a Flask CLI command `flask seed-db`) that populates a demo dataset sufficient to exercise every feature manually:
  - 2 `Department`s (e.g. `CSE`, `Mechanical`)
  - 1 institute-wide `Organization` (no `parent_department_id`) + 1 department-owned `Organization`
  - At least 1 `Admin` `User` and 2 `Organizer` `User`s, one tied to each department
  - `OrganizationMembership` rows covering all three `position` values so the Coordinator/FacultyAdvisor gating in the UI doc §5.4/§5.6 is actually testable
  - Resources covering **all six types**, including: at least one **inactive** resource (to test FR-1.3), at least one resource with `owning_department_id` set to a department **different** from some seeded event's hosting department (to force the cross-department `ApprovalStep` path, FR-5/T18), and at least one capacity-exempt type (Projector/Microphone/Camera) with `capacity=None`
  - Events spanning **all six statuses** (`Draft, Pending, Approved, Rejected, Cancelled, Completed`) so the Events-page status filter has something to filter
  - At least one existing `ResourceAllocation` with `status='Allocated'` on a resource, timed so a new request against the same resource/overlapping window can be manually tested and rejected (T8), and another timed adjacent so it can be manually tested and allowed (T9)

**Definition of done:** running the seed command against a fresh DB is idempotent-safe (either it's guarded against re-running, or it's documented in the README as a fresh-DB-only step), and a person can log in as both the seeded Admin and an Organizer and see meaningfully different data.

### 4.3 Auth & Role-Based Access

Not explicitly detailed in the FRS, but required by the UI doc's route table (every route has a `Role` column) and by the assignment's implicit "an admin should be able to…" / "an organizer should be able to…" language.

- `User.password_hash` via Werkzeug's `generate_password_hash`/`check_password_hash` — never store or log plaintext passwords.
- `auth_bp`: `GET/POST /login`, `POST /logout`. Keep registration **out of scope** unless the agent is told otherwise — seed data provides the accounts, matching a college-internal tool where accounts are provisioned, not self-signed-up. Note this as an assumption in the README.
- Flask-Login `UserMixin` on `User`, `login_manager.user_loader`.
- Two decorators in `app/routes/__init__.py` or a shared `utils.py`:
  - `@login_required` (from Flask-Login, applied to every route in the UI doc's route table)
  - `@admin_required` (custom, checks `current_user.role == 'Admin'`, applied to routes 10–14 (resource CRUD) and used inside `approvals.dashboard`/`approvals.decide` alongside the department-scope check from UI doc §3's note on route 21)
- Ownership checks (`Org (own)` in the UI doc's role column) are **not** a decorator — they're an inline check inside the view (`if event.organizer_id != current_user.id and current_user.role != 'Admin': abort(403)`), since "own" is data-dependent, not role-dependent.

**Definition of done:** an Organizer hitting `/resources/new` gets a 403 (rendered via the `errors/403.html` template, not a traceback); an Organizer editing another organizer's event gets a 403; login/logout round-trips correctly.

### 4.4 Service Layer (`app/services/allocation_service.py`)

This is implemented **verbatim** against FRS §4 — the reference code in that document is not illustrative, it is the specification. The agent should treat every function signature, docstring, and control-flow decision in FRS §4 as fixed, adapting only import paths to match this project's actual `app/` package layout.

Required functions (do not rename, do not change signatures):
- `check_resource_availability(resource_id, start_time, end_time, exclude_allocation_id=None) -> bool`
- `get_suitability_errors(resource, expected_attendance) -> list[str]`
- `find_alternative_resources(resource_type, required_capacity, start_time, end_time, exclude_resource_id=None, limit=5) -> list[Resource]`
- `_requires_owning_department_approval(resource, event) -> bool`
- `_build_required_approval_steps(resource_request, event, resources) -> list[ApprovalStep]`
- `_attempt_allocation(resource_request) -> dict`
- `validate_and_process_request(event_id, requested_resource_ids, on_behalf_of_organization_id=None, requested_start=None, requested_end=None) -> dict`
- `approve_step(approval_step_id, approver_user_id, decision, comments=None) -> dict`
- `cancel_resource_request(resource_request_id) -> dict`

Add one function **not** spelled out in the FRS but needed for `Event.cancel` (route 8 in the UI doc): `cancel_event(event_id) -> dict` — flips `Event.status → Cancelled` and, if the event has an `Allocated` `ResourceRequest`, delegates the resource release to the existing `cancel_resource_request()` rather than reimplementing the release logic.

**Unit tests (`tests/test_allocation_service.py`):** implement **one pytest function per row of FRS §7's Test Plan (T1–T21)**, named `test_t1_negative_attendance`, `test_t2_end_before_start`, … `test_t21_concurrent_double_submit`. Each test's assertion should match that row's "Expected Result" column exactly. T21 (concurrency) is the hardest to simulate honestly on SQLite in a single test process — acceptable approaches: (a) two threads each with their own DB session hitting `_attempt_allocation` on the same resource/window, asserting exactly one succeeds; or (b) if true concurrency isn't feasible in the test harness, a documented unit test that directly forces the `IntegrityError` path and asserts the fallback handling in `_attempt_allocation`'s `except IntegrityError` block behaves correctly, with a comment explaining the simplification.

**Definition of done:** all 21 tests pass; test T12/T13 in particular must assert that after a partial failure, the resources that *did* pass validation are **not** present in `ResourceAllocation` at all (not just marked cancelled — never written).

### 4.5 Forms (`app/forms/`)

WTForms classes, Layer-1 validation only (per UI doc §6) — no business rules here.

| File | Class | Fields (validators) |
|---|---|---|
| `event_forms.py` | `EventForm` | `name` (DataRequired, Length≤200), `hosting_department_id` (optional select), `hosting_organization_id` (optional select), `expected_attendance` (DataRequired, NumberRange(min=0)), `start_time`/`end_time` (DataRequired, `DateTimeLocalField`), custom `validate_end_time` cross-field check |
| `resource_forms.py` | `ResourceForm` | `name` (DataRequired), `type` (SelectField, DataRequired), `capacity` (Optional, NumberRange(min=0)), `owning_department_id` (optional select), `is_active` (BooleanField) |
| `request_forms.py` | `ResourceRequestForm` | `requested_start`/`requested_end` (DataRequired + cross-field), `on_behalf_of_organization_id` (optional select, populated per-user), `items` = `FieldList(FormField(ResourceRequestItemForm), min_entries=1)` |
| `request_forms.py` | `ResourceRequestItemForm` | `resource_id` (DataRequired, SelectField dynamically populated) |
| `approval_forms.py` | `ApprovalDecisionForm` | `decision` (SelectField: approved/rejected), `comments` (Optional unless decision==rejected — custom validator) |
| `auth_forms.py` | `LoginForm` | `email` (DataRequired, Email), `password` (DataRequired) |

**Definition of done:** submitting any of these forms with missing required fields re-renders the form with inline errors and preserves already-entered values (standard WTForms re-render behavior) — no data loss on a failed submit.

### 4.6 Routes & Blueprints (`app/routes/`)

Implement the **22-route table from the UI/UX & Route Specification §3 verbatim** — same paths, same HTTP methods, same blueprint/view names, same role gates. Do not invent additional pages beyond the two small AJAX helper endpoints the UI doc calls out (`GET /resources/by-type/<type>` in §8, and route 20 `GET /availability/check`).

**Hard rule for every view function:** a route may call model queries directly only for **read** operations that involve no business rule (e.g. listing events with a status filter, listing resources). Any operation touching suitability, overlap, allocation, approval, or cancellation **must** call the corresponding `allocation_service` function and simply translate its returned `dict` into a flash message + redirect/template, per the branching tables already specified in UI doc §5.4 and §5.6. A route that reimplements even one `if` condition from FR-1–FR-5 is a bug.

**Definition of done:** every route in the table returns the correct status code for an unauthenticated user (redirect to login), a wrong-role user (403), and a valid user (200/302 as specified); Postman/curl smoke test each POST route with both a valid and an intentionally-invalid payload.

### 4.7 Templates (`app/templates/`)

Build `base.html` and the four partials (`_navbar`, `_flash_messages`, `_status_badge`, `_pagination`) first — every other template depends on them. Then implement one page at a time in this order (matches route dependency, not visual importance): `errors/*` → `dashboard/index.html` → `events/*` → `resources/*` → `requests/*` → `availability/checker.html` → `approvals/dashboard.html`.

Each page template must satisfy the field/element list already specified in UI doc §5 for that page — do not re-derive layout from scratch; that document is the spec. Two cross-cutting rules:
- Every status value shown anywhere (`Event`, `ResourceRequest`, `ResourceRequestItem`, `ResourceAllocation`, `ApprovalStep`) renders through the shared `_status_badge` partial, never a one-off colored `<span>`.
- Every form template renders both WTForms field errors (Layer 1) and any flashed business-rule errors (Layer 2) — a failed submit must never look identical to a successful one.

### 4.8 Static Assets

- Tailwind: set up `tailwind.config.js` with `content` pointing at `app/templates/**/*.html`, compile to `app/static/css/tailwind.css` via the CLI (`npx tailwindcss -i ./src/input.css -o ./app/static/css/tailwind.css --minify` for the production build).
- `request-form.js`: implements the dynamic add/remove resource row behavior and the "swap to alternative" chip click handler, both described in UI doc §5.4/§8. Must call `GET /resources/by-type/<type>` to repopulate the resource dropdown when the type select changes.
- `availability.js`: debounced (~300–500ms) calls to `GET /availability/check`, updates the timeline highlight per the JSON contract shown in UI doc §5.5.
- `flash-autodismiss.js`: fades/removes `.flash-message` elements after ~5s; must not interfere with a user still reading a longer error message — pause-on-hover is a reasonable enhancement but not required.

### 4.9 Error Handling & Flash Messaging

Implement exactly the global handler shown in UI doc §7, plus dedicated `404`/`403` handlers rendering their own templates. Confirm `app.config['DEBUG'] = False` and `app.config['PROPAGATE_EXCEPTIONS'] = False` are enforced by the non-dev config class in `config.py` — this is the actual mechanism satisfying the assignment's "Do not show Python tracebacks to users," so it must be verified by deliberately triggering a 500 (e.g. temporarily raising inside a test route) and confirming the generic page renders instead of Werkzeug's debugger.

Wire the **error-case-to-flash-message table from UI doc §7** verbatim for: double-booking, insufficient capacity, inactive resource, invalid/past dates, missing required info, and duplicate resource name+type.

---

## 5. Testing & Acceptance

### 5.1 Automated
- `tests/test_allocation_service.py` — T1–T21 from FRS §7, one test per row (see §4.4 above).
- `tests/test_routes_smoke.py` — for every route in the table: correct redirect/403/200 by role; POST routes reject malformed payloads with a 200+flash (not a 500).

### 5.2 Manual QA checklist (run once automated tests are green)
- [ ] Create an event with negative attendance → rejected with a clear message, no crash
- [ ] Create an event with end before start → rejected
- [ ] Request 3 resources where 1 is inactive → all 3 rejected, zero allocated, alternatives shown for the inactive one
- [ ] Request a hall smaller than expected attendance → rejected, alternatives shown, smallest-suitable-first
- [ ] Book Auditorium 10:00–14:00, then request 12:00–16:00 → rejected (overlap)
- [ ] Book Auditorium 10:00–14:00, then request 14:00–16:00 → allowed (adjacent)
- [ ] Cross-department resource request → extra `ApprovalStep` appears, allocation withheld until both steps approved
- [ ] Reject one of two approval steps → whole request rejected, no allocation
- [ ] Cancel an allocated request → resource immediately bookable again for that slot
- [ ] Deactivate a resource that has a future allocation → warning shown, existing allocation untouched, but it can no longer be newly requested
- [ ] Force a server error (e.g. temporarily break a DB connection) → generic error page shown, nothing resembling a traceback

### 5.3 Final acceptance checklist (maps to the assignment's 9 Required Features)
- [ ] 1. Event Management — create/view/edit/cancel/filter, all 6 statuses, date+attendance validated
- [ ] 2. Resource Management — add/edit/activate/deactivate, capacity conditional on type
- [ ] 3. Request Resources — existence/active/time-validity/suitability all checked
- [ ] 4. Double-booking prevention — strict overlap rule, backend-enforced
- [ ] 5. Resource suitability — capacity and type both checked
- [ ] 6. Alternative resources — active, correct type, meets capacity, available, explained in README
- [ ] 7. Approval & allocation — Pending→Approved→Allocated / Rejected workflow; cancellation releases resources; atomic multi-resource allocation
- [ ] 8. Basic UI — all 6 pages present and usable
- [ ] 9. Validation & error handling — all 8 listed error cases produce clear messages, no tracebacks

---

## 6. README Requirements (write this **last**)

Per the assignment's Submission section, `README.md` must briefly explain:
- How to install and run the application (venv, `pip install -r requirements.txt`, `.env` setup, `flask db upgrade`, `flask seed-db`, `flask run`)
- Database setup (SQLite file location, how migrations are structured, how to reset)
- **How conflict detection works** — summarize the `StartA < EndB AND EndA > StartB` rule and why adjacency isn't a conflict, in plain English, pointing at `services/allocation_service.check_resource_availability`
- **How alternative resources are selected** — summarize the 4 conditions + capacity-ascending ranking from FR-4, pointing at `find_alternative_resources`
- Important assumptions — explicitly list: no self-registration (accounts are seeded/admin-provisioned), single-process/SQLite concurrency caveat (FRS §6) and what the production mitigation would be, any UI-policy additions not in the FRS (e.g. "past dates" rejection — see UI doc §7)

Because this is written last, it should be **descriptive of what was actually built**, not aspirational — if any deliverable in this plan was descoped for time, say so explicitly in an "Known Limitations" subsection rather than silently omitting it.

---

## 7. Deployment Checklist

- `.env.example` includes at minimum: `SECRET_KEY`, `DATABASE_URL` (default `sqlite:///erap.db`), `FLASK_ENV`
- `requirements.txt` pinned (not loose ranges) so the hosted build is reproducible
- `Procfile` or platform-specific config (`gunicorn wsgi:app`) for whichever host is chosen (Render/Railway/PythonAnywhere/Fly.io are all reasonable for a SQLite-backed Flask app of this size)
- Migrations run automatically on deploy (`flask db upgrade` as a release step) — do not ship a hand-edited `.db` file
- Confirm the hosted instance also enforces `DEBUG=False` (a common deploy mistake is leaving a dev config active) before submitting the hosted link

---

## 8. Top-Level Definition of Done

The build is complete when: every checkbox in §5.3 is checked, all pytest tests pass, the manual QA checklist in §5.2 has been run once against the hosted deployment (not just localhost), `README.md` is accurate to the shipped code, and the GitHub repo contains everything listed in the assignment's Submission section (source, README, requirements.txt, migration files, `.env.example`, hosted link).
