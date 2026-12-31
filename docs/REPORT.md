# Assignment Report — Implementing the Top-Priority IFM Services with AI Assistance

**Course:** Software Engineering Lab  
**Programme:** M.Tech Computer Engineering, VJTI, Mumbai  
**Student:** Akash Santosh Vasavala (Roll No. 262050022)  
**Academic Year:** 2026–2027  
**Repository:** <https://github.com/Akash-dora/ifm-system>

---

## Contents

1. [Aim and deliverables](#1-aim-and-deliverables)
2. [Service prioritisation and traceability](#2-service-prioritisation-and-traceability)
3. [Architecture and design decisions](#3-architecture-and-design-decisions)
4. [Security and authorisation design](#4-security-and-authorisation-design)
5. [Ways of working](#5-ways-of-working)
   - 5.1 [AI coding assistant](#51-ai-coding-assistant)
   - 5.2 [Conventional coding](#52-conventional-coding)
   - 5.3 [AI-assisted refactoring](#53-ai-assisted-refactoring)
6. [Requirements coverage](#6-requirements-coverage)
7. [Testing and quality evidence](#7-testing-and-quality-evidence)
8. [Challenges and how they were resolved](#8-challenges-and-how-they-were-resolved)
9. [Limitations and future work](#9-limitations-and-future-work)
10. [Conclusion](#10-conclusion)
11. [Appendix: commit history and reproduction](#11-appendix-commit-history-and-reproduction)
12. [Screenshots](#12-screenshots)

---

## 1. Aim and deliverables

The aim of this assignment was to take the top-priority services identified in
the earlier requirements engineering and use-case analysis work for the
**Infrastructure and Facilities Management (IFM) System** and build a working,
tested implementation of those services together with an authentication and
authorisation service. The implementation had to demonstrate three ways of
working: an **AI coding assistant**, **conventional coding**, and **AI-assisted
refactoring**.

The deliverables are:

| Deliverable | Where it lives |
|-------------|----------------|
| Working backend implementation of six services | `src/` |
| Automated test suite | `tests/` (102 collected tests) |
| Public GitHub repository | <https://github.com/Akash-dora/ifm-system> |
| This write-up | `docs/REPORT.md` |
| Endpoint reference | `docs/API.md` |
| AI interaction log with validation notes | `AI_ENGINEERING_JOURNAL.md` |
| Project overview and setup guide | `README.md` |

The result is a FastAPI REST service with **50 operations across 43 paths**,
backed by SQLAlchemy 2.x and SQLite, with JWT authentication, role- and
ownership-based authorisation, an audit trail, and generated OpenAPI
documentation. The final state passes **102 tests**, `ruff check .` with zero
findings (and no per-file ignore rules), and `black --check src tests`.

## 2. Service prioritisation and traceability

The two earlier reports for this domain provide the requirements baseline:

- The **AI-assisted requirements engineering report** contains the stakeholder
  register, 16 user stories (`US-INF-001` … `US-INF-016`) with priorities and
  dependencies, 31 functional requirements (`FR-INF-001` … `FR-INF-031`) with
  priorities, detailed use cases, acceptance criteria and the traceability
  matrix.
- The **use-case analysis and UI design report** contains actors (Student /
  Staff, Facilities Administrator, Maintenance Technician), use cases
  `UC01`–`UC07`, entity–boundary–control analysis and UI designs.

The stories marked **High** and having no unresolved dependency were selected
as the top-priority scope. They group naturally into five domain services, to
which the mandatory cross-cutting authentication and authorisation service is
added:

| Service | User stories and functional requirements | Why it is top priority |
|---------|------------------------------------------|------------------------|
| **S1 – Authentication, Users & Audit** | `US-INF-016`; `FR-INF-030`, `FR-INF-031` | Every other service depends on it; it enforces the access rules and records who changed what. |
| **S2 – Facility & Booking** | `UC02`–`UC04` (view facilities, book facility, approve/reject booking); `FR-INF-028` metrics | Entry point for campus users; approval workflow is a core High-priority process in the use-case report. |
| **S3 – Issue & Work Order** | `US-INF-001`, `002`, `004`, `005`, `006`; `FR-INF-004`, `006`, `007`, `009`–`016` | The largest High-priority cluster: complaint logging, tracking, assignment, technician workflow, SLA and escalation. |
| **S4 – Asset & Preventive Maintenance** | `US-INF-007`, `008`, `009`; `FR-INF-001`–`003`, `017`–`019` | High-priority asset register and preventive-maintenance scheduling that the work-order process and KPIs build on. |
| **S5 – Analytics & Reporting** | `US-INF-014` (split into `014A`–`014C`); `FR-INF-028` | High-priority management dashboard that aggregates the data produced by S2–S4. |
| **S6 – Notifications & Reminders** | `FR-INF-006`, `FR-INF-008`, `FR-INF-015`, `FR-INF-019`, `FR-INF-022`; in-app notification kinds; reminder sweep | High-priority operational communication: complainants and technicians/admins are notified in-app about issue progress, assignment, escalation and booking decisions, and due preventive maintenance. |

Lower-priority or dependent items (photo uploads, QR code generation, AMC/CMC
contracts, fire-safety inventory, budgets, inspection checklists, energy
monitoring, external e-mail/SMS notification delivery) were deliberately left out of this
increment. Section 6 gives a requirement-by-requirement status so that the
partial coverage is explicit rather than implied.

The S5 review and the new S6 service were delivered with a five-stage
multi-agent workflow (Planner → Developer → Test → Security → Reviewer).
Each stage produced a Markdown artifact in `docs/agentic/`; the reusable
workflow engine and role definitions are published in the companion
repository <https://github.com/Akash-dora/ifm-agentic-workflow>.

## 3. Architecture and design decisions

### 3.1 Layered modular monolith

I chose a **modular monolith** rather than microservices: the assignment
requires several clearly separated services, but the available time, single
deployment target and shared database make a monolith with strict per-service
packages the lower-risk option. Each service lives in its own package under
`src/services/` and follows the same three layers:

```text
router.py   →  HTTP concerns: paths, verbs, status codes, dependency wiring
service.py  →  business rules, validation beyond the schema, transactions, audit
models.py   →  shared SQLAlchemy ORM entities and database constraints
schemas.py  →  Pydantic request/response contracts (separate from ORM models)
```

Cross-cutting concerns are shared modules: `security.py` (hashing, JWT),
`dependencies.py` (authentication and role dependencies), `authorization.py`
(resource-level policies), `exceptions.py` (domain errors mapped to JSON
responses in `main.py`), `audit.py`, `time_utils.py` and `bootstrap.py`.

This structure keeps routers thin and makes each service testable through the
public HTTP API without mocking internal functions.

### 3.2 Data model

Eleven tables capture the domain:

- `users` – email, password hash, name, role (`admin`, `technician`, `member`),
  active flag.
- `facilities` – building, name, type, capacity, status; unique name per
  building; positive capacity enforced by a check constraint.
- `bookings` – facility, requester, purpose, start/end, status, decision
  metadata; `end_time > start_time` check constraint.
- `issues` – reporter, facility, category, description, urgency, status,
  resolution timestamp, feedback fields; constraints on category, urgency,
  status and the 1–5 rating range.
- `work_orders` – one-to-one with an issue, technician, priority, status, SLA
  and lifecycle timestamps, resolution details, escalation state; constraints on
  priority and status.
- `issue_status_history` – append-only status trail with actor and note.
- `assets` – type, serial number, facility, location detail, status, purchase
  and warranty dates; unique `(asset_type, serial_number)`.
- `maintenance_plans` – asset, task, frequency, start/next-due dates, active
  flag, last completion.
- `asset_history` – append-only history of registration, relocation, status
  change and maintenance events.
- `audit_logs` – actor, action, entity type and id, details, timestamp.
- `notifications` – in-app notification centre rows: recipient, kind, title,
  message, priority, entity link, read state and a unique dedupe key.

Dates and times are stored through a small `UTCDateTime` type decorator so that
SQLite's naive timestamps behave as UTC-aware values in Python. SQLite foreign
keys are enabled on every connection.

### 3.3 Key business rules

The rules that needed the most careful design were:

1. **Booking overlap.** Two intervals overlap when
   `existing.start < new.end` and `existing.end > new.start` (strict
   inequalities, so back-to-back bookings are allowed). Only **approved**
   bookings block a request. Competing pending requests may coexist; approving
   one makes approval of the other fail with `409`. Approval re-checks both
   overlap and facility availability, because a facility may have been taken
   out of service while a request was pending.
2. **Work-order lifecycle.** A work order moves through
   `assigned → in_progress → blocked ⇄ in_progress → resolved → closed`.
   Blocking requires a reason; resolution requires notes; only an administrator
   can close (verify) a resolved work order. Each transition is mirrored onto
   the parent issue and appended to the status history.
3. **SLA and escalation.** `sla_due_at = assigned_at + SLA_HOURS[priority]` with
   configurable hours (72/48/24/4 by default). `sla_breached` is computed for
   active work orders only. The escalation endpoint selects active overdue work
   orders that have never been escalated, increments `escalation_level`, stamps
   `escalated_at` and writes an audit entry; calling it twice in a row returns
   an empty list the second time, which makes it safe to schedule repeatedly.
4. **Preventive maintenance roll-forward.** Completing a plan advances its due
   date by one frequency from `max(scheduled due date, today)`. An overdue task
   therefore restarts its cycle from the completion day, while an early
   completion preserves the existing schedule. Month arithmetic clamps to the
   end of the target month (`31 Jan + 1 month` is `28 Feb` in 2026 and `29 Feb`
   in 2028).
5. **Feedback.** Only the reporter of a resolved or closed issue may submit
   feedback, and only once.

## 4. Security and authorisation design

- **Passwords** are hashed with PBKDF2-HMAC-SHA256 using a random 16-byte salt
  and a configurable iteration count (390,000 by default, lowered only in
  tests). Verification uses `hmac.compare_digest`. Plain-text passwords are
  never stored or returned.
- **Tokens** are HS256 JWTs signed with `JWT_SECRET_KEY`, carrying the user id
  (`sub`), role, issued-at and expiry. On every request the user is re-loaded
  from the database, so deactivating an account or changing its role takes
  effect immediately even for previously issued tokens.
- **Secrets** are read only from environment variables (`.env` locally). The
  repository ships `config/.env.example` with placeholders; `.env` and database
  files are git-ignored. No credential appears in the source tree or tests.
- **Authentication** is a single dependency (`get_current_user`) that validates
  the Bearer token and rejects missing, malformed, expired or inactive-user
  tokens with `401` and a `WWW-Authenticate: Bearer` header.
- **Role checks** use reusable dependencies built with `typing.Annotated`:
  `CurrentUser`, `AdminUser`, `AdminOrTechnician`, `TechnicianUser` and a
  `require_roles(...)` factory.
- **Resource-level checks** are centralised in `src/authorization.py`:
  `get_booking_with_access`, `get_issue_with_access` and
  `get_work_order_with_access`. A member can access only their own bookings and
  reported issues; a technician can access only work orders assigned to them
  and the issues behind those work orders; an admin can access everything.
- **Audit logging** is part of the service transaction for every state-changing
  operation, including login and role changes.

## 5. Ways of working

### 5.1 AI coding assistant

I used an AI coding assistant (an agentic coding model operating on the
repository through a chat interface) as a **pair programmer for scaffolding
and first drafts**, not as an unreviewed code generator. The working pattern
was: give the assistant the relevant requirements and project rules in the
prompt, let it draft a module, then review every file, run the quality gates,
and correct anything that did not match the rules.

The assistant was most useful for:

- Turning the requirement IDs into a consistent package skeleton (schemas,
  service, router) for all services in one pass.
- Drafting the SQLAlchemy models with check constraints and the corresponding
  Pydantic schemas.
- Drafting the first version of the pytest fixtures and the large table of
  positive/negative test cases.
- Proposing the refactor described in Section 5.3.

Representative prompts (the full chronological log is in
`AI_ENGINEERING_JOURNAL.md`):

> **Prompt A – implementation drafting.** "Act as a senior Python backend
> engineer. Build a FastAPI + SQLAlchemy 2.x REST API for the Infrastructure
> and Facilities Management System. Implement these top-priority services:
> auth/users/audit, facilities & bookings, issues & work orders, assets &
> preventive maintenance, analytics. Use the user stories and FR IDs from the
> attached requirements report. Rules: layered packages with schemas/service/
> router; JWT auth with role and ownership checks; bookings need overlap
> control; work orders need SLA due time, a strict lifecycle and verification
> before closing; maintenance dates must clamp month-ends; no secrets in
> source; follow PEP 8, Black and Ruff."

> **Prompt B – test generation.** "Write pytest tests through the public API
> using an in-memory SQLite database. Cover: registration/login/token errors;
> role and ownership checks; booking overlap where pending requests coexist but
> approval is exclusive; SLA hours for every priority; every valid and invalid
> work-order transition; idempotent escalation; feedback rules; maintenance
> due/overdue filters and roll-forward; analytics KPIs on a seeded scenario."

> **Prompt C – refactoring.** "Review the issues service. Replace the scattered
> status checks in the work-order transition functions with a declarative
> transition table, extract the duplicated work-order and history lookups, and
> remove the repeated overdue-work-order condition in analytics. Do not change
> the HTTP contract or test behaviour."

**Validation of AI output.** Every generated file was read and checked against
the requirements and project conventions. The assistant made mistakes that were
caught during review and testing rather than accepted:

- A first run of the models used an over-long SQL check constraint that
  violated the 88-character Ruff limit; I rewrote the constraint as
  `BETWEEN 1 AND 5`.
- The assistant's first test expectations for `next_due_date` were off by one
  day for daily/weekly intervals and treated 28 February as if it were a
  month-end; I recalculated them from the calendar and fixed the tests (the
  implementation was correct).
- A test asserted that an audit row existed but did not constrain the action,
  so it picked up the earlier `user.registered` row instead of `user.updated`.
  I added the action filter.
- Default values calling `Query(...)` directly triggered Ruff `B008`; instead of
  suppressing the rule, the query parameters were rewritten with `Annotated`.
- The assistant initially wrote `create_issue` with a function-local import
  and left two untyped router helpers; these were cleaned up in the refactor
  pass.

### 5.2 Conventional coding

Not everything was delegated. The parts where I worked directly from the
requirements, with the assistant only checking my reasoning, were:

- **Selecting and de-scoping requirements.** I mapped each user story and FR to
  High/Medium/Low and decided which items form the "top-priority four services
  plus auth", recording partial coverage up front (Section 6). The assistant's
  initial scaffold did not distinguish implemented from out-of-scope FRs; the
  coverage table is my own analysis.
- **Encoding business rules precisely.** I specified and manually verified the
  overlap predicate, the "pending requests coexist, first approval wins" rule,
  the approval re-check of facility availability, the exact transition table,
  the escalation idempotency condition and the `max(due, today)` roll-forward
  rule. These decisions were made from the use-case and acceptance-criteria
  documents, then expressed in code and tests.
- **Designing the test scenarios.** I chose the scenario-based analytics test
  (one resolved issue with feedback, one open issue, one overdue and escalated
  work order, one overdue and one future plan, one paused plan) and the
  boundary cases for bookings and maintenance dates, so that happy paths alone
  could not make the suite pass.
- **Conventional development practices.** Small commits with conventional
  prefixes, PEP 8 naming, type hints on functions, docstrings, explicit HTTP
  status codes, a hand-written `README.md` and `docs/API.md`, and running the
  three gates (Black, Ruff, pytest) after every change.

### 5.3 AI-assisted refactoring

After the feature commit and the test commit were green, I asked the assistant
for a focused refactoring pass, with the constraint that the public API and all
tests must stay unchanged. The refactor was committed separately (commit
`9faa253`, *"refactor: make work-order transitions explicit and deduplicate
lookups"*) so that the before/after difference can be reviewed in isolation.
It changed four source files (74 insertions, 53 deletions) and no test files.

**Refactor 1 – work-order state machine as data instead of scattered `if`s.**

Before, each transition function repeated its own status list:

```python
def start_work_order(db, actor, work_order_id, note):
    work_order = get_work_order_with_access(db, actor, work_order_id)
    if work_order.status not in ("assigned", "blocked"):
        raise ConflictError(
            f"Cannot start a work order in status '{work_order.status}'"
        )
    ...

def block_work_order(db, actor, work_order_id, note):
    work_order = get_work_order_with_access(db, actor, work_order_id)
    if work_order.status != "in_progress":
        raise ConflictError("Only in-progress work orders can be blocked")
    ...

def resolve_work_order(db, actor, work_order_id, payload):
    work_order = get_work_order_with_access(db, actor, work_order_id)
    if work_order.status not in ("in_progress", "blocked"):
        raise ConflictError(
            f"Cannot resolve a work order in status '{work_order.status}'"
        )
    ...

def close_work_order(db, actor, work_order_id, note):
    work_order = get_work_order_with_access(db, actor, work_order_id)
    if work_order.status != "resolved":
        raise ConflictError("Only resolved work orders can be closed")
    ...
```

After, the legal moves are declared once and a single guard enforces them:

```python
WORK_ORDER_TRANSITIONS: dict[str, frozenset[str]] = {
    "assigned": frozenset({"in_progress"}),
    "in_progress": frozenset({"blocked", "resolved"}),
    "blocked": frozenset({"in_progress", "resolved"}),
    "resolved": frozenset({"closed"}),
    "closed": frozenset(),
}

def _ensure_transition(work_order: WorkOrder, target_status: str) -> None:
    """Raise a conflict when the work-order state machine forbids the move."""
    allowed = WORK_ORDER_TRANSITIONS.get(work_order.status, frozenset())
    if target_status not in allowed:
        raise ConflictError(
            f"Cannot move a work order from '{work_order.status}' "
            f"to '{target_status}'"
        )
```

The four transition functions now call `_ensure_transition(...)`, and the
repeated "set issue status + append history" pair was extracted into
`_sync_issue_status(...)`. The error message for an illegal transition is now
uniform (`Cannot move a work order from 'X' to 'Y'`); the HTTP status code
(`409`) and all other behaviour are unchanged.

**Refactor 2 – deduplicated lookups.** `get_issue_detail` and
`list_issue_history` both repeated the same history query, and
`assign_work_order` used a differently shaped query for the same existence
check as `get_issue_detail`. These became `_get_issue_history(db, issue_id)` and
`_get_work_order_for_issue(db, issue_id)`.

**Refactor 3 – shared overdue predicate in analytics.** The two-condition
filter for "active work order past its SLA" appeared in both `get_overview` and
`get_work_order_analytics`; it is now produced by
`_overdue_work_order_filters(now)` and passed to the shared `_count` helper.

**Refactor 4 – type annotations.** The private router helpers
`_token_response(user)` and `_asset_detail_out(asset, history, plans)` received
proper `User`, `Asset`, `list[AssetHistory]` and `list[MaintenancePlan]`
annotations.

**Evidence that the refactor preserved behaviour.** The test suite was run
after the refactor with no test changes: **92 passed** (the same result as
before), `ruff check .` reported *All checks passed!* and `black --check src
tests` was clean. The refactor commit contains only the four source files.
Reviewing the diff with `git show 9faa253` shows the transition table and helper
extractions directly.

## 6. Requirements coverage

The assignment asked for the top-priority services; it did not require every
FR in the catalogue. The table below records the actual status of each
functional requirement so the boundaries of the increment are clear.

| FR | Short description | Status in this increment |
|----|-------------------|--------------------------|
| FR-INF-001 | Register asset with type, location, installation/warranty dates | **Implemented** (facility + location detail, purchase date, warranty expiry); useful life and replacement cost are not stored |
| FR-INF-002 | Unique asset ID/code and QR code; reject duplicate serial per type | Unique `asset_code` and duplicate rejection **implemented**; QR code generation **not implemented** |
| FR-INF-003 | Time-stamped history of maintenance, transfer, status changes | **Implemented** (`asset_history`) |
| FR-INF-004 | Register complaint with category, location, description | **Implemented** (location via facility; eight categories) |
| FR-INF-005 | Attach photos/videos up to configured limits | Not implemented |
| FR-INF-006 | Unique complaint ID and acknowledgement on submission | Unique ticket ID **implemented**; acknowledgement is the synchronous `201` response (no e-mail/SMS) |
| FR-INF-007 | Display current status to complainant | **Implemented** (`GET /issues/{id}`, history, status timeline) |
| FR-INF-008 | Notify complainant on every status change | **Implemented as an in-app notification**: every issue status change creates an `issue_status_changed` notification for the reporter; no external e-mail/SMS delivery |
| FR-INF-009 | One feedback entry with rating per resolved complaint | **Implemented** (rating 1–5, one entry, only after resolved/closed) |
| FR-INF-010 | Convert complaint to work order with priority and severity | **Implemented** (assignment with explicit or default priority) |
| FR-INF-011 | Assign to internal technician or external contractor with valid contract | Internal active technician **implemented**; external contractor/contracts not implemented |
| FR-INF-012 | Technician updates status, completion notes, photos from mobile | Status, notes, time and parts **implemented**; photo upload not implemented (client-agnostic REST API) |
| FR-INF-013 | Scan asset QR, display details, link asset to open work order | Not implemented (QR scanning/linking) |
| FR-INF-014 | SLA response/resolution due time per priority; breach flag | **Implemented** (configurable hours per priority, `sla_breached`, `overdue_only` filter) |
| FR-INF-015 | Escalate breached work order to next authority and notify | Escalation state, level, timestamp and audit **implemented** via `POST /work-orders/escalate-overdue`; in-app `work_order_escalated` notifications to active admins and the active assigned technician; the escalation matrix (notifying further authorities) is not implemented |
| FR-INF-016 | Close work order only after verification by authorised verifier | **Implemented** (admin-only `/close`, only from `resolved`) |
| FR-INF-017 | Define PM schedule (task, frequency, start date) per asset | **Implemented** (per asset; asset-type-level templates not implemented) |
| FR-INF-018 | Generate PM work order automatically on each due date | **Partially**: plans become due/overdue and are queryable, but no scheduler creates work orders automatically |
| FR-INF-019 | Reminder before preventive task is due | **Implemented as an in-app notification**: the admin-triggered maintenance reminder sweep creates `maintenance_due` notifications for active admins and technicians (default window from `REMINDER_LOOKAHEAD_DAYS`); no external delivery |
| FR-INF-020 | Record inspection findings, flag for major repair/replacement | Not implemented |
| FR-INF-021–027, 029 | AMC/CMC contracts, fire equipment, budgets, inspection checklists, energy | Not implemented (outside selected top-priority services) |
| FR-INF-028 | Role-based dashboards: pending complaints, average response/resolution time, PM compliance, AMC/CMC status, expenditure | **Partially implemented**: complaint KPIs, average response/resolution time, feedback rating, work-order backlog/escalations, PM due/overdue, facility and booking metrics; AMC/CMC and budget expenditure are absent because those modules are out of scope |
| FR-INF-030 | Restrict each function and data item to authorised roles | **Implemented** (role dependencies + resource-level policies) |
| FR-INF-031 | Audit user, action, object, timestamp for create/update/assign/escalate/close | **Implemented** for all state-changing operations, including login and role changes |

Use cases from the second report map as follows: `UC01` (report issue) and
`UC06` (resolve issue) → S3; `UC02`–`UC04` (view/book/approve booking) → S2;
`UC05` (assign maintenance task) → S3; `UC07` (manage assets) → S4. The
administrator dashboard is covered by S5.

## 7. Testing and quality evidence

The test suite is run with `pytest` against an isolated in-memory SQLite
database, using FastAPI's dependency override for `get_db`. Tests exercise the
API through HTTP, so routing, dependencies, serialisation, status codes and
persistence are all covered together.

| Test module | Test functions | What it proves |
|-------------|----------------|----------------|
| `tests/test_auth.py` | 18 | Registration, duplicate/invalid input, login failures, expired/invalid tokens, inactive accounts, role promotion, self-protection rules, audit filters, bootstrap admin idempotency, OpenAPI paths |
| `tests/test_facilities.py` | 19 | Facility creation/permissions/validation/duplicates, all list filters, booking validation (past, reversed, zero-length), unavailable facility, overlap and approval race, reject/cancel rules, ownership, audit entries |
| `tests/test_issues.py` | 20 | Issue creation and validation, role-scoped listing and detail access, assignment rules, SLA due time for all four priorities (parametrised), full lifecycle, every invalid transition, mandatory notes/reasons, feedback rules, escalation idempotency and exclusion of resolved work orders |
| `tests/test_assets.py` | 13 | Asset creation, read/write permissions, duplicate serial per type, filters, relocation/status history, retirement deactivating plans, plan creation, due/overdue filters, rescheduling, roll-forward on completion (overdue and early), inactive plan rejection |
| `tests/test_schedule.py` | 5 | `add_months` clamping (leap and non-leap), all six frequencies, invalid frequency, UTC normalisation, elapsed-hours rounding |
| `tests/test_analytics.py` | 7 | The seeded scenario asserts every field of the overview and the four breakdown endpoints, zero-state behaviour, admin-only access for all five endpoints |
| `tests/test_notifications.py` | 10 | Issue creation and status-change notifications, work-order assignment and escalation notifications, booking decision notifications, idempotent admin-triggered maintenance reminder sweep, inbox scoping/limit/read state, database constraints and dedupe key, admin-only sweep access, notification KPIs in the analytics overview |
| **Total** | **92 functions → 102 collected** | |

Final gate results (run from the repository root):

```text
> .\venv\Scripts\python.exe -m pytest
102 passed, 1 warning in 9.40s

> .\venv\Scripts\python.exe -m ruff check .
All checks passed!

> .\venv\Scripts\python.exe -m black --check src tests
48 files would be left unchanged.
```

The single warning is a third-party Starlette deprecation notice about the
`httpx` test client, unrelated to project code. A manual smoke test with a real
SQLite database file confirmed that application startup creates the schema and
the bootstrap administrator, that the administrator can log in, register a
facility and read the dashboard, and that `/docs`, `/redoc` and `/openapi.json`
(43 paths, 50 operations) are served.

## 8. Challenges and how they were resolved

1. **Naive vs aware datetimes in SQLite.** SQLite does not preserve timezone
   information. A `UTCDateTime` type decorator normalises values to UTC on the
   way in and re-attaches UTC on the way out, and `as_utc` normalises request
   datetimes. Without this, comparing a stored `sla_due_at` with `utc_now()`
   raised `TypeError` or silently compared the wrong instant.
2. **Overlap semantics.** The first draft blocked a new request whenever any
   pending request overlapped. That made two users unable to compete for the
   same slot and produced surprising deadlocks. The rule was changed so only
   approved bookings block, and approval performs the authoritative check;
   this is covered by a dedicated test.
3. **Audit assertions picking the wrong row.** Because registration and role
   change both write a `user` audit entry, a broad query returned the older
   row. The fix was to filter on the action, which also documents intent.
4. **Test expectations for calendar arithmetic.** The implementation clamped
   correctly, but my initial expected values treated 28 February as a
   month-end. Re-deriving the expectations for 2026 (non-leap) and adding
   explicit leap-year cases in `test_add_months_clamps_to_last_valid_day`
   resolved it and strengthened the test.
5. **Ruff `B008` on FastAPI query parameters.** Calling `Query(...)` in a
   default argument is flagged by the bugbear rules. Rather than adding a
   per-file ignore, the parameters were moved to
   `Annotated[Type | None, Query(alias="status")] = None`, which removes the
   warning and keeps the global rule set intact.
6. **Empty analytics results.** Averages over an empty table would raise or
   return `None` inconsistently in SQLite. Helpers return `None` explicitly and
   the empty-database test pins the behaviour to zeros and `null` averages.

## 9. Limitations and future work

- **Partial FR coverage** as listed in Section 6, most notably external notification delivery,
  file uploads, QR codes, automatic PM work-order generation, AMC/CMC and
  budget modules.
- **No background scheduler.** SLA breach flags are computed on read, and
  escalation is an explicit administrator action; a production deployment would
  call the escalation endpoint on a schedule and send notifications.
- **SQLite default.** The code uses standard SQLAlchemy constructs and SQLite
  specifics only for date arithmetic in tests; PostgreSQL would be the
  recommended production database, with Alembic migrations added.
- **Token lifetime and revocation.** Short-lived access tokens without refresh
  tokens are sufficient here; a refresh-token flow and an explicit revocation
  list would be needed for a longer-lived deployment.
- **No pagination.** List endpoints return complete filtered result sets,
  which is acceptable for the assignment's data volume; cursor or page
  parameters are the next addition for large datasets.

## 10. Conclusion

The assignment set out to implement the top-priority IFM services with an
authentication and authorisation service and to demonstrate AI coding
assistance, conventional coding and AI-assisted refactoring. The delivered
backend implements six services and 50 operations with a consistent layered
structure, database-enforced constraints, role- and ownership-based
authorisation and an audit trail. The 102-test suite, a clean Ruff run with no
suppressions and Black formatting are the objective evidence that the final
state behaves as described.

The main lesson from combining the three ways of working is that the AI
assistant was most valuable when the prompt contained precise requirements and
an explicit definition of done, and when its output was treated as a draft to
be verified by tests and review. The refactoring pass showed the complementary
strength: once behaviour was pinned by tests, the assistant could restructure
the code for readability with confidence. Conversely, the business rules,
scope decisions and test scenarios needed human ownership, because those are
where the requirements are interpreted rather than transcribed.

## 11. Appendix: commit history and reproduction

```text
9faa253  refactor: make work-order transitions explicit and deduplicate lookups
6fcce84  test: add unit and API tests for all IFM services
7d2165a  feat: implement facilities, issues, assets, analytics and auth services
686af5b  chore: configure Python tooling and environment template for IFM system
```

A follow-up `docs:` commit adds this report, `docs/API.md`, the README and the
AI engineering journal. To reproduce the verification:

```powershell
git clone https://github.com/Akash-dora/ifm-system.git
cd ifm-system
python -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m pytest
python -m ruff check .
python -m black --check src tests
```

To inspect the refactor in isolation: `git show 9faa253`. To inspect the
implementation before the refactor: `git show 6fcce84:src/services/issues/service.py`.

## 12. Screenshots

Screenshots of the running service were captured from a locally running
instance (`http://127.0.0.1:8000` for the original captures in Figures 1–8 and
`http://127.0.0.1:8010` for the Service 5 and 6 captures in Figures 9–13) and
are stored in [`docs/screenshots/`](screenshots/). A standalone index with
the reproduction steps is in [`docs/SCREENSHOTS.md`](SCREENSHOTS.md).

**Figure 1 – Swagger UI overview (`/docs`).**

![Swagger UI overview](screenshots/01-swagger-overview.png)

**Figure 2 – Authentication, users and audit endpoints, with padlock icons for
token-protected operations.**

![Auth endpoints](screenshots/02-auth-endpoints.png)

**Figure 3 – Facility and booking endpoints.**

![Facility and booking endpoints](screenshots/03-facilities-bookings.png)

**Figure 4 – Issue, work-order and SLA escalation endpoints.**

![Issue and work-order endpoints](screenshots/04-issues-work-orders.png)

**Figure 5 – Authenticated `GET /api/v1/auth/me` returning `200 OK` for the
logged-in user (bearer token redacted in the curl preview).**

![Authenticated request](screenshots/05-authenticated-request.png)

**Figure 6 – Health check (`GET /health`).**

![Health check](screenshots/06-health-check.png)

**Figure 7 – Authorisation enforced: `GET /api/v1/users` without a token
returns `401 Not authenticated`.**

![Unauthenticated request rejected](screenshots/07-unauthenticated-401.png)

**Figure 8 — ReDoc API reference (`/redoc`) listing every service group.**

![ReDoc overview](screenshots/08-redoc-overview.png)

**Figure 9 — Notifications inbox executed live in Swagger UI as the member
user: `GET /api/v1/notifications` returns `200 OK` with the issue-created
acknowledgement and a notification for every issue status change.**

![Notifications inbox live response](screenshots/09-notifications-inbox-response.png)

**Figure 10 — ReDoc Notifications section listing the five new endpoints:
list notifications, unread count, mark all read, mark one read and the
admin-only maintenance reminder sweep.**

![ReDoc notifications section](screenshots/10-redoc-notifications.png)

**Figure 11 — `GET /api/v1/analytics/overview` live response (`200 OK`) showing
the three notification KPIs added during the Service 5 review at the end of the
payload: `notifications_total`, `notifications_unread` and
`notifications_high_priority_unread`.**

![Analytics overview with notification KPIs](screenshots/11-analytics-overview-notification-kpis.png)

**Figure 12 — `GET /api/v1/notifications/unread-count` live response for the
administrator (`unread: 2`, `high_priority_unread: 1`, `total: 2`).**

![Unread count live response](screenshots/12-unread-count-response.png)

**Figure 13 — Idempotent maintenance reminder sweep: repeating
`POST /api/v1/notifications/maintenance-reminders?within_days=3` creates 0 new
notifications and skips all 4 duplicates.**

![Idempotent maintenance reminder sweep](screenshots/13-maintenance-reminders-idempotent.png)

**Figure 14 — Final verification gates after adding Service 6 and the Service 5
KPIs: 102 tests passed, `ruff check .` clean and `black --check src tests`
clean.**

![Final verification gates](screenshots/14-verification-gates.png)
