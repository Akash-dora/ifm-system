# Infrastructure and Facilities Management (IFM) System

REST API backend for campus infrastructure and facilities maintenance: facility
search and booking, complaint (issue) registration and tracking, work-order
assignment with SLA tracking and escalation, asset inventory with preventive
maintenance schedules, analytics dashboards, an in-app notification centre
with preventive maintenance reminders, and role-based authentication and
authorisation.

This repository is the implementation deliverable for the Software Engineering
Lab assignment (M.Tech Computer Engineering, VJTI, Academic Year 2026–2027).

| | |
|---|---|
| **Student** | Akash Santosh Vasavala |
| **Roll number** | 262050022 |
| **Repository** | <https://github.com/Akash-dora/ifm-system> |
| **Workflow repository** | <https://github.com/Akash-dora/ifm-agentic-workflow> |
| **Main report** | [docs/REPORT.md](docs/REPORT.md) |
| **API reference** | [docs/API.md](docs/API.md) |
| **AI engineering journal** | [AI_ENGINEERING_JOURNAL.md](AI_ENGINEERING_JOURNAL.md) |

---

## Assignment context

The preceding assignments produced the requirements and analysis artefacts for
the same domain:

- **AI-assisted requirements engineering report** – stakeholder register, 16
  user stories (`US-INF-001` … `US-INF-016`), 31 functional requirements
  (`FR-INF-001` … `FR-INF-031`), use cases, acceptance criteria and a
  requirements traceability matrix (RTM).
- **Use-case analysis and UI design report** – actors, use cases
  `UC01`–`UC07` (report issue, view facilities, book facility, approve/reject
  booking, assign maintenance task, resolve issue, manage assets) and
  entity–boundary–control analysis.

This assignment implements the **top-priority (High) services** derived from
those artifacts, together with a cross-cutting **authentication and
authorisation service**, using three ways of working: an **AI coding
assistant**, **conventional coding**, and **AI-assisted refactoring**. The full
narrative, prompts, decisions and before/after evidence are in
[docs/REPORT.md](docs/REPORT.md).

## Services implemented

| # | Service | Package | Traceability (High-priority source) |
|---|---------|---------|--------------------------------------|
| 1 | **Authentication, Users & Audit** – registration, login, JWT, role management, audit log | `src/services/auth/` | `US-INF-016`, `FR-INF-030`, `FR-INF-031` |
| 2 | **Facility & Booking** – facility catalogue search, booking requests, approval/rejection/cancellation with overlap control | `src/services/facilities/` | `UC02`–`UC04`, actor rules; supports `FR-INF-028` |
| 3 | **Issue & Work Order** – complaint registration and tracking, conversion to work order, SLA due time, technician workflow, escalation of breached work orders, feedback | `src/services/issues/` | `US-INF-001`, `002`, `004`, `005`, `006`; `FR-INF-004`, `006`, `007`, `009`–`016` |
| 4 | **Asset & Preventive Maintenance** – asset register with history, preventive-maintenance plans, due/overdue tracking and completion roll-forward | `src/services/assets/` | `US-INF-007`, `008`, `009`; `FR-INF-001`–`003`, `017`–`019` |
| 5 | **Analytics & Reporting** – role-protected dashboards: overview KPIs, issue, work-order, facility and asset analytics, plus notification load KPIs | `src/services/analytics/` | `US-INF-014`; `FR-INF-028` |
| 6 | **Notifications & Reminders** – in-app notification centre, transactional event notifications, user inbox APIs and the admin-triggered maintenance reminder sweep | `src/services/notifications/` | `US-INF-006`; `FR-INF-006`, `008`, `015`, `019`, `022` |

The API exposes **50 operations across 43 paths**; interactive documentation
is generated automatically at `/docs` (Swagger UI) and `/redoc`.

## Technology stack

- **Language:** Python 3.12
- **Web framework:** FastAPI 0.170.5 with Uvicorn 0.58.0
- **Persistence:** SQLAlchemy 2.1.10 ORM with SQLite (file database by default,
  in-memory database for tests)
- **Validation / settings:** Pydantic v2, `email-validator`, `python-dotenv`
- **Security:** PyJWT 2.15.1 (HS256 access tokens) and PBKDF2-HMAC-SHA256
  password hashing with per-password random salt (standard library `hashlib`)
- **Testing:** pytest 9.1.1 with FastAPI/httpx `TestClient`
- **Quality:** Ruff 0.17.0 (lint) and Black 26.10.1 (format)

## Architecture

The system is a **layered modular monolith**. Each domain service is a package
with the same three layers, so features can be located and tested
independently:

```text
HTTP request
   │
   ▼
router.py      FastAPI routes: HTTP verbs, paths, status codes, dependency injection
   │
   ▼
dependencies.py + authorization.py + security.py
               authentication (JWT), role checks, resource-level access policies
   │
   ▼
service.py     business rules, validation beyond schema level, transactions, audit
   │
   ▼
models.py      SQLAlchemy ORM models and database constraints
   │
   ▼
SQLite / any SQLAlchemy-supported database
```

Cross-cutting modules live directly under `src/`:

```text
student-performance/
├── config/.env.example        Environment variable template (no real secrets)
├── docs/
│   ├── API.md                 Endpoint reference with roles and status codes
│   └── REPORT.md              Assignment write-up (this deliverable)
├── src/
│   ├── main.py                App factory, exception mapping, router registration
│   ├── config.py              Typed settings from environment variables
│   ├── database.py            Engine, session factory, get_db dependency
│   ├── models.py              User, Facility, Booking, Issue, WorkOrder,
│   │                          IssueStatusHistory, Asset, MaintenancePlan,
│   │                          AssetHistory, AuditLog, Notification
│   ├── security.py            PBKDF2 password hashing and JWT helpers
│   ├── dependencies.py        Annotated FastAPI dependencies (session, current user, roles)
│   ├── authorization.py       Resource-level access policies
│   ├── exceptions.py          Domain exceptions mapped to HTTP JSON responses
│   ├── audit.py               Audit-log helper used inside service transactions
│   ├── bootstrap.py           Optional first-start administrator creation
│   ├── time_utils.py          UTC normalisation and elapsed-hours helpers
│   └── services/
│       ├── auth/              Schemas, service, router for auth/users/audit
│       ├── facilities/        Schemas, service, router for facilities/bookings
│       ├── issues/            Schemas, service, router for issues/work orders
│       ├── assets/            Schemas, service, schedule, router for assets/plans
│       ├── analytics/         Schemas, service, router for dashboards
│       └── notifications/     Schemas, service, router for notifications and reminders
├── tests/                     pytest fixtures, helpers and 7 test modules
├── AI_ENGINEERING_JOURNAL.md  Prompt/interaction log with validation notes
├── requirements.txt           Pinned dependencies
└── pyproject.toml             Black, Ruff and pytest configuration
```

## Roles and access control

Three roles are stored on the user record and embedded in the JWT:

| Role | How the account is created | Typical actor |
|------|----------------------------|---------------|
| `member` | Self-registration (`POST /api/v1/auth/register`) | Student, faculty or staff member |
| `technician` | Promoted by an administrator (`PATCH /api/v1/users/{id}`) | Maintenance technician |
| `admin` | Promoted by an existing administrator, or bootstrapped from environment variables on first start | Facilities / ERP administrator |

Authorisation is enforced on the server for every request:

- **Authentication** – a valid, unexpired JWT for an **active** user is required
  for all endpoints except `GET /`, `GET /health`, `/docs`, `/openapi.json`,
  registration and login.
- **Role checks** – declarative dependencies (`AdminUser`, `AdminOrTechnician`,
  `TechnicianUser`, `CurrentUser`) built with `Annotated`.
- **Resource-level checks** (`src/authorization.py`) – a member can read only
  their own bookings and issues; a technician can read only issues and work
  orders assigned to them; an administrator can read everything. Members and
  technicians never see another user's booking or issue.
- **Administrator-only operations** – facility/asset write operations, booking
  decisions, issue assignment, work-order closure (verification), maintenance
  plan management, user role changes, audit-log review and all analytics
  endpoints.
- **Audit trail** – create, update, assign, approve/reject/cancel, start, block,
  resolve, close, escalate, feedback, login and role-change operations write an
  `audit_logs` row with actor, action, entity type, entity id, details and
  timestamp.

## Business rules implemented

- **Facilities** – a facility name is unique within a building (case-insensitive);
  capacity must be positive; status is `available`, `under_maintenance` or
  `closed`.
- **Bookings** – must be for a future time slot (`end_time > start_time`, both
  ISO-8601 with UTC offset recommended); only `available` facilities can be
  requested; new requests start `pending`. Overlap is checked against
  **approved** bookings when requesting and re-checked when approving, so
  back-to-back bookings are allowed and two pending requests for the same slot
  can coexist until one is approved. Rejection requires a reason; pending and
  approved bookings can be cancelled by the owner or an administrator.
- **Issues (complaints)** – any authenticated user can report an issue against a
  facility with a category, description and urgency. Each issue gets a ticket
  number (`IFM-000001`), an `open` status and a status-history entry. The
  reporter can rate a resolved or closed issue exactly once (1–5).
- **Work orders and SLA** – an administrator converts an issue into a work
  order assigned to an *active* technician. Priority is chosen explicitly or
  defaults to the issue urgency. The SLA due time is
  `assigned_at + SLA_HOURS[priority]`, where the hours come from configuration
  (defaults: low 72, medium 48, high 24, critical 4). The lifecycle is
  `assigned → in_progress → blocked ⇄ in_progress → resolved → closed`; only
  the administrator may close (verify) a work order. `sla_breached` is true for
  active work orders past their due time. `POST /api/v1/work-orders/escalate-overdue`
  escalates every active, overdue, not-yet-escalated work order once
  (`escalation_level` incremented, `escalated_at` set, audit entry written) and
  is idempotent when repeated.
- **Assets** – serial number is unique per asset type; registering, relocating
  and changing status of an asset append to its history; retiring an asset
  deactivates its active maintenance plans.
- **Preventive maintenance** – plans have a frequency (`daily`, `weekly`,
  `monthly`, `quarterly`, `semi_annual`, `annual`), a start date and a next due
  date. A plan is *due* when `next_due_date <= today` and *overdue* when
  `next_due_date < today` (active plans only). Completing a plan rolls the next
  due date forward by one frequency from `max(scheduled due date, today)`, so
  completing an overdue task resets the cycle from today while an early
  completion preserves the schedule. Month-end dates are clamped
  (`31 Jan + 1 month = 28/29 Feb`).
- **Analytics** – aggregate counts use SQL `GROUP BY`; average response time is
  `assigned_at − issue.created_at`, average resolution time is
  `resolved_at − issue.created_at`, and average feedback rating is computed only
  over issues that have feedback. Empty databases return zeros and `null`
  averages instead of errors.
- **Notifications and reminders** – transactional event hooks create in-app
  notifications for issue creation, every issue status change, work-order
  assignment and overdue escalation, and for booking approval/rejection; the
  admin-triggered maintenance reminder sweep notifies active admins and
  technicians about due or overdue maintenance plans (idempotent per plan
  and recipient). Notification kinds: `issue_created`, `issue_status_changed`,
  `work_order_assigned`, `work_order_escalated`, `booking_decided`,
  `maintenance_due`. Delivery is in-app only: no external e-mail, SMS or
  push gateway is used.

## Getting started

### 1. Prerequisites

- Python 3.12+ (the project was developed and tested on Python 3.12)

### 2. Install

```powershell
cd student-performance
python -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

```bash
# Linux / macOS
cd student-performance
python3 -m venv venv
source venv/bin/activate
python -m pip install -r requirements.txt
```

### 3. Configure

```powershell
Copy-Item config\.env.example .env
```

Edit `.env` and replace the placeholder values. **Never commit `.env`** – it is
listed in `.gitignore`; only the placeholder template `config/.env.example` is
tracked.

| Variable | Default | Purpose |
|----------|---------|---------|
| `APP_NAME` | `Infrastructure and Facilities Management System` | Service title shown in OpenAPI docs |
| `DATABASE_URL` | `sqlite:///./ifm.db` | SQLAlchemy database URL |
| `JWT_SECRET_KEY` | development-only fallback | Secret used to sign JWT access tokens – **set a long random value** |
| `JWT_EXPIRE_MINUTES` | `60` | Access-token lifetime in minutes |
| `PASSWORD_HASH_ITERATIONS` | `390000` | PBKDF2-HMAC-SHA256 iteration count |
| `SLA_HOURS_LOW` | `72` | Resolution SLA hours for low-priority work orders |
| `SLA_HOURS_MEDIUM` | `48` | Resolution SLA hours for medium-priority work orders |
| `SLA_HOURS_HIGH` | `24` | Resolution SLA hours for high-priority work orders |
| `SLA_HOURS_CRITICAL` | `4` | Resolution SLA hours for critical-priority work orders |
| `REMINDER_LOOKAHEAD_DAYS` | `3` | Default look-ahead window in days for the admin-triggered maintenance reminder sweep |
| `ADMIN_EMAIL` | *(unset)* | Optional bootstrap administrator email |
| `ADMIN_PASSWORD` | *(unset)* | Optional bootstrap administrator password |
| `ADMIN_NAME` | `Facilities Administrator` | Display name of the bootstrap administrator |

> When both `ADMIN_EMAIL` and `ADMIN_PASSWORD` are set, the application creates
> that administrator on first start if the email is not already registered.
> Remove these variables (or leave them unset) when you do not want an account
> to be bootstrapped.

### 4. Run

```powershell
.\venv\Scripts\python.exe -m uvicorn src.main:app --reload
```

Open <http://127.0.0.1:8000/docs> for Swagger UI (or `/redoc`), and
<http://127.0.0.1:8000/health> for the health check. The default database file
`ifm.db` is created in the project root and is git-ignored.

A quick first call after bootstrapping an administrator:

```powershell
$body = @{ email = "admin@example.com"; password = "change-this-password" } | ConvertTo-Json
$login = Invoke-RestMethod -Uri http://127.0.0.1:8000/api/v1/auth/login -Method Post -ContentType "application/json" -Body $body
$headers = @{ Authorization = "Bearer $($login.access_token)" }
Invoke-RestMethod -Uri http://127.0.0.1:8000/api/v1/auth/me -Headers $headers
```

## Testing and quality checks

```powershell
.\venv\Scripts\python.exe -m pytest
.\venv\Scripts\python.exe -m ruff check .
.\venv\Scripts\python.exe -m black --check src tests
```

Verified results at the final commit:

| Check | Result |
|-------|--------|
| `pytest` | **102 passed** (102 collected test cases across 7 test modules), 1 third-party Starlette deprecation warning |
| `ruff check .` | All checks passed (no per-file ignores) |
| `black --check src tests` | Clean |

Tests run against an isolated in-memory SQLite database and never touch a real
database file.

| Test module | Focus |
|-------------|-------|
| `tests/test_auth.py` | Registration, login, JWT expiry/invalid tokens, inactive accounts, role changes, audit logs, bootstrap admin, OpenAPI metadata |
| `tests/test_facilities.py` | Facility CRUD and filters, booking validation, overlap race, approval/rejection/cancellation, ownership |
| `tests/test_issues.py` | Issue visibility by role, assignment rules, SLA due times for every priority, full work-order lifecycle, invalid transitions, escalation idempotency, feedback rules |
| `tests/test_assets.py` | Asset registration/history/duplicates, retirement behaviour, plan creation/filters/rescheduling/completion roll-forward |
| `tests/test_schedule.py` | Date arithmetic (month-end clamping, frequency mappings) and time helpers |
| `tests/test_analytics.py` | Overview KPIs, issue/work-order/facility/asset analytics, empty-database behaviour, admin-only access |
| `tests/test_notifications.py` | Issue/work-order/booking/escalation event notifications, maintenance reminder sweep idempotency and admin-only access, inbox scoping, unread counts, read/read-all, database constraints and dedupe key, notification KPIs in the analytics overview |

## API summary

All endpoints are prefixed with `/api/v1`. Full request/response details, roles
and example payloads are in [docs/API.md](docs/API.md).

| Area | Endpoints | Who can call |
|------|-----------|--------------|
| Auth | `POST /auth/register`, `POST /auth/login` | Public |
| Auth | `GET /auth/me` | Any authenticated user |
| Users | `GET /users`, `PATCH /users/{id}` | Admin |
| Audit | `GET /audit-logs` | Admin |
| Facilities | `GET /facilities`, `GET /facilities/{id}` | Any authenticated user |
| Facilities | `POST /facilities`, `PATCH /facilities/{id}` | Admin |
| Bookings | `POST /bookings`, `GET /bookings`, `GET /bookings/{id}`, `POST /bookings/{id}/cancel` | Owner (admin sees all) |
| Bookings | `POST /bookings/{id}/approve`, `POST /bookings/{id}/reject` | Admin |
| Issues | `POST /issues`, `GET /issues`, `GET /issues/{id}`, `GET /issues/{id}/history`, `POST /issues/{id}/feedback` | Authenticated, scoped by role/ownership |
| Issues | `POST /issues/{id}/assign` | Admin |
| Work orders | `GET /work-orders`, `GET /work-orders/{id}`, `POST /work-orders/{id}/start`, `POST /work-orders/{id}/block`, `POST /work-orders/{id}/resolve` | Admin or assigned technician |
| Work orders | `POST /work-orders/escalate-overdue`, `POST /work-orders/{id}/close` | Admin |
| Assets | `GET /assets`, `GET /assets/{id}`, `GET /maintenance-plans`, `GET /maintenance-plans/{id}` | Admin or technician |
| Assets & plans | `POST /assets`, `PATCH /assets/{id}`, `POST /assets/{id}/maintenance-plans`, `PATCH /maintenance-plans/{id}`, `POST /maintenance-plans/{id}/complete` | Admin |
| Analytics | `GET /analytics/overview`, `/analytics/issues`, `/analytics/work-orders`, `/analytics/facilities`, `/analytics/assets` | Admin |
| Notifications | `GET /notifications`, `GET /notifications/unread-count`, `POST /notifications/read-all`, `POST /notifications/{id}/read` | Any authenticated user (own notifications only) |
| Notifications | `POST /notifications/maintenance-reminders` | Admin |
| Meta | `GET /`, `GET /health` | Public |

Error responses are JSON objects with a `detail` field: `400` bad request /
invalid state input, `401` missing/invalid/expired token or inactive account,
`403` insufficient role or resource access, `404` unknown resource, `409`
conflict (duplicate, overlap, invalid workflow transition), `422` schema
validation failure.

## Deliberate scope limits and future work

The following items from the requirements catalogue are **not** implemented in
this version and are documented as future work:

- External e-mail/SMS/push delivery for status changes and reminders
  (`FR-INF-008`, `FR-INF-019`, `FR-INF-022`) and the escalation matrix
  (`FR-INF-015`) – the delivered channel is the in-app notification
  centre only.
- Complaint photo/video uploads (`FR-INF-005`), QR-code generation/scanning
  (`FR-INF-002`, `FR-INF-013`), external contractor assignment (`FR-INF-011`),
  AMC/CMC contracts, fire-equipment inventory, budgets, inspections and energy
  consumption (`FR-INF-021`–`027`, `029`), all of which are Medium/Low priority
  or outside the implemented service set.
- A front-end SPA and mobile client; the current deliverable is the REST API
  with OpenAPI documentation.
- Database migrations (Alembic) and production deployment configuration
  (PostgreSQL, HTTPS termination, secret manager).
- The default development JWT secret fallback exists only to keep local setup
  frictionless; production deployments must provide `JWT_SECRET_KEY`.

## Screenshots

Screenshots of the running API are in [`docs/screenshots/`](docs/screenshots/),
with captions and reproduction steps in
[docs/SCREENSHOTS.md](docs/SCREENSHOTS.md). They show the Swagger UI at `/docs`
(overview, auth endpoints, facilities/bookings, issues/work-orders), an
authenticated `GET /api/v1/auth/me` call returning `200 OK`, the `/health`
check, a `401 Not authenticated` response for an admin endpoint called without
a token, and the ReDoc reference at `/redoc`. Figures 9–14 cover the Service 5
and 6 increment: a live notifications inbox and unread count, the Notifications
group in ReDoc, the analytics overview with the three notification KPIs, an
idempotent maintenance reminder sweep, and the final verification gates.

![Swagger UI overview](docs/screenshots/01-swagger-overview.png)

## Documentation map

- [docs/REPORT.md](docs/REPORT.md) – assignment write-up: service prioritisation,
  architecture, use of AI coding assistant, conventional coding and AI-assisted
  refactoring, test evidence, conclusion and screenshots.
- [docs/IFM_Assignment_Report.docx](docs/IFM_Assignment_Report.docx)
  – formatted Word version of the report.
- [docs/agentic/](docs/agentic/) – the five stage artifacts
  (`01-planner.md` … `05-reviewer.md`) of the multi-agent workflow run.
- [docs/SCREENSHOTS.md](docs/SCREENSHOTS.md) – annotated screenshots of the
  running API.
- [docs/API.md](docs/API.md) – complete endpoint reference with roles, payloads
  and status codes.
- [AI_ENGINEERING_JOURNAL.md](AI_ENGINEERING_JOURNAL.md) – chronological prompt
  and validation log.
