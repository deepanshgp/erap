# ERAP — College Event Resource Allocation Platform

ERAP is a production-grade, multi-role web platform designed for academic institutions to manage, schedule, and allocate campus resources (auditoriums, labs, audio-visual kits, computing equipment) conflict-free with deterministic multi-step approval workflows.

---

## 1. Quickstart & Installation

Follow these steps from a clean clone to run the application locally:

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

## 2. Seed Credentials & Roles

The seed script creates three default accounts across different roles and departments:

| Email | Password | Role | Department / Scope |
|---|---|---|---|
| `admin@erap.edu` | `admin123` | **Admin** | Campus-Wide / Institute Administrator |
| `cse.organizer@erap.edu` | `organizer123` | **Organizer** | Computer Science & Engineering (Coordinator: Coding Club) |
| `mech.organizer@erap.edu` | `organizer123` | **Organizer** | Mechanical Engineering |

---

## 3. Database Architecture & Migrations

- **Database Engine:** SQLite (stored at `instance/erap.db` or root `erap.db` per `DATABASE_URL`).
- **ORM & Migrations:** SQLAlchemy managed via `Flask-Migrate` (Alembic). All schema alterations are version-controlled in the [`migrations/`](file:///c:/Users/deepa/Documents/Codex/erap/migrations) directory.
- **Resetting the Database:**
  To reset the database to a clean state:
  ```bash
  rm instance/erap.db erap.db
  flask db upgrade
  flask seed-db
  ```

---

## 4. Core Business Logic

### How Conflict Detection Works
All booking window overlap detection is centralized in [`app/services/allocation_service.py`](file:///c:/Users/deepa/Documents/Codex/erap/app/services/allocation_service.py) within `check_resource_availability()`.

A requested window \([S_{req}, E_{req})\) conflicts with an existing confirmed allocation \([S_{exist}, E_{exist})\) if and only if:
$$\text{Start}_{req} < \text{End}_{exist} \quad \text{AND} \quad \text{End}_{req} > \text{Start}_{exist}$$

#### Why Adjacency Is NOT a Conflict
ERAP uses **half-open interval semantics** \([S, E)\). If Event A is booked from `10:00` to `14:00` and Event B is requested from `14:00` to `16:00`:
- \(\text{Start}_B (14:00) < \text{End}_A (14:00)\) is **False**.
- Because the strict inequality fails, no overlap is registered and Event B is safely booked. This allows seamless back-to-back room utilization.

---

### How Alternative Resources Are Selected
When a requested resource is unavailable (due to schedule conflict, inactive status, or insufficient capacity), ERAP queries candidate substitutes via `find_alternative_resources()`.

A resource is eligible as an alternative if it satisfies **all four criteria**:
1. **Same Resource Type:** Matches the requested type (e.g. `Auditorium` or `Laboratory`).
2. **Active Status:** `is_active == True`.
3. **Capacity Suitability:** For capacity-bearing assets (`Auditorium`, `Laboratory`, `Computer`), `capacity >= event.expected_attendance`.
4. **Availability:** Has zero overlapping `Allocated` bookings during the requested window \([S_{req}, E_{req})\).
5. **Self-Exclusion:** The failed resource itself is never suggested as its own alternative.

#### Ranking
Eligible alternatives are sorted with **smallest suitable capacity first** (`ORDER BY capacity ASC, name ASC`). This preserves larger halls for larger upcoming events.

---

### Atomic Multi-Resource Allocation
When an event requests multiple resources (e.g., Auditorium + Projector + Microphone):
- Allocation is strictly **all-or-nothing**.
- The service wraps item allocations in a database transaction with SQL Savepoints.
- If even one item in the request fails validation or hits a concurrency conflict at commit time, the entire transaction is rolled back, zero allocations are written, and alternatives are returned.

---

## 5. Important Assumptions & System Invariants

1. **User Provisioning:** There is no public self-registration. All user accounts and department assignments are provisioned by an Administrator or the institutional seed process.
2. **Single-Process SQLite Concurrency Caveat:**
   - In SQLite with multi-threaded or multi-process workers, concurrent requests are protected via nested savepoints and unique constraints (`UNIQUE(resource_id, start_time, end_time)`).
   - *Production Mitigation:* In high-throughput deployments with PostgreSQL, ERAP would use row-level pessimistic locking (`SELECT ... FOR UPDATE`) or a Redis-backed distributed lock during the allocation commit window.
3. **UI Date Policy:** A fast-fail client/form validator prevents scheduling new events or resource requests in the past (`start_time < now`), keeping event schedules strictly forward-looking.
4. **Capacity-Exempt Types:** Projectors, Microphones, and Cameras do not have meaningful seating capacity (`capacity = NULL`), and their capacity inputs are dynamically hidden in the UI.

---

## 6. Known Limitations

- **Department Scoping for Faculty Approvers:** When an organizer reviews the departmental approvals queue, permissions are mapped to their primary `department_id`. For complex multi-department joint appointments, approval duties are handled via the Institute Administrator queue.

---

## 7. Running the Automated Test Suite

ERAP includes an extensive test suite covering model constraints, the full FRS test plan (T1–T21), WTForms validation, error handling, route authorization, and the Manual QA checklist:

```bash
# Run all tests with pytest
python -m pytest -v
```

---

## 8. Deployment Configuration

- **Entrypoint:** `wsgi.py` (`app = create_app()`).
- **Production Server:** Configured for `gunicorn wsgi:app` with automatic release migration (`flask db upgrade`) via `Procfile`.
- **Environment:** `FLASK_ENV=production` ensures `DEBUG=False` and `PROPAGATE_EXCEPTIONS=False`, guaranteeing zero Python stack trace leakage.