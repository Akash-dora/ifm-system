# AI Engineering Journal

This journal records how the AI coding assistant was used during the Software
Engineering Lab assignment, what it produced, how the output was validated by
a human, and what was accepted, modified or rejected.

- **Part A (Interactions 1–5)** is the earlier CGPA prototype experiment. That
  prototype was archived on the local branch `archive/cgpa-services` and is not
  part of the delivered IFM System; the entries are kept here for continuity.
- **Part B (Interactions 6–14)** records the work on the **Infrastructure and
  Facilities Management (IFM) System** delivered in this repository.
- **Part C (Interactions 15–20)** records the multi-agent workflow run that
  delivered the S5 review and the S6 Notifications & Reminders service.

---

## Part A — Earlier CGPA prototype (archived)

### Interaction 1 – Code Generation

**Prompt.** Create a Python function to calculate CGPA from a list of grade
points.

**AI suggestion.** A CGPA calculation function.

**Human validation.** Reviewed manually; input validation was added to reject
invalid grade points.

**Decision.** Accepted after modification.

### Interaction 2 – Test Generation

**Prompt.** Generate pytest unit tests for the CGPA calculation function.

**AI suggestion.** Tests for normal and invalid inputs.

**Human validation.** Tests reviewed and executed with pytest.

**Result.** All tests passed.

### Interaction 3 – Code Explanation

**Prompt.** Explain the `calculate_cgpa` function line by line.

**AI suggestion.** Explanation of validation, calculation and rounding.

**Human validation.** Explanation compared with the implementation.

**Decision.** Explanation accepted.

### Interaction 4 – Debugging

**Problem.** A test failed because an incorrect calculation was introduced.

**Prompt.** Identify the likely cause of the failing test.

**AI suggestion.** Identified the incorrect calculation.

**Human action.** Corrected the code manually.

**Result.** All tests passed.

### Interaction 5 – Refactoring

**Prompt.** Suggest improvements for readability and maintainability.

**AI suggestion.** Type hints, documentation and improved code organisation.

**Human validation.** Suggestions reviewed before implementation.

**Decision.** Useful suggestions accepted.

**Outcome of Part A.** After the assignment reports for the IFM domain were
read in Interaction 6, the CGPA prototype no longer matched the project and was
archived; Part B below is the delivered work.

---

## Part B — IFM System implementation

### Interaction 6 — Requirements extraction and scope realignment

**Context and prompt.** The two assignment PDFs (the AI-assisted requirements
report and the use-case/UI report) were supplied. The assistant was asked to
extract their text and list the actors, user stories, priorities and functional
requirements relevant to implementation.

**AI suggestion.** Extract text with `pypdf`, summarise the 16 user stories,
31 functional requirements and use cases `UC01`–`UC07`, and note that the
domain is Infrastructure and Facilities Management rather than the CGPA
prototype.

**Human validation.** I checked the extracted catalogue against the PDFs:
actors are Student/Staff, Facilities Administrator and Maintenance Technician;
High-priority stories are `US-INF-001`, `002`, `004`–`008`, `010`, `011`, `014`
and `016`; the FRS table and RTM match. I selected the top-priority services
(S1 auth/users/audit, S2 facilities & bookings, S3 issues & work orders, S4
assets & preventive maintenance, S5 analytics) and recorded which FRs would be
partial or out of scope.

**Decision.** Accepted. The CGPA prototype was preserved on
`archive/cgpa-services`; the delivery was rebuilt for IFM on a clean branch.

### Interaction 7 — Architecture and data-model draft

**Prompt (excerpt).** "Act as a senior Python backend engineer. Build a FastAPI
+ SQLAlchemy 2.x REST API for the IFM System with layered packages
(schemas/service/router) for auth/users/audit, facilities & bookings, issues &
work orders, assets & preventive maintenance, and analytics. Use JWT auth with
role and ownership checks, booking overlap control, SLA due times, a strict
work-order lifecycle and month-safe maintenance scheduling. No secrets in
source; PEP 8, Black and Ruff."

**AI suggestion.** A layered modular monolith with ten SQLAlchemy models,
Pydantic v2 schemas with `Literal` enumerations, check constraints, a
`UTCDateTime` type decorator, and shared modules for security, dependencies,
authorisation, exceptions, audit and bootstrap.

**Human validation.**

- The model set was checked against the FRs: facility, booking, issue, work
  order, status history, asset, maintenance plan, asset history, audit log and
  user were sufficient for the selected scope.
- I added `escalated_at` and `escalation_level` to the work order so that
  `FR-INF-014`/`015` could be demonstrated and tested.
- I simplified the feedback check constraint to `BETWEEN 1 AND 5` after Ruff
  flagged the original long line.
- Secrets were confirmed to come only from environment variables with a
  tracked `.env.example` template.

**Decision.** Accepted with the modifications above.

### Interaction 8 — Implementation of auth and facilities services

**Prompt.** "Implement the authentication/user/audit module and the facility &
booking module on top of the shared models, with registration, login, JWT,
admin-only user management, audit-log listing, facility search and the booking
approval workflow."

**AI suggestion.** Password hashing with PBKDF2 and random salts, HS256 JWT
access tokens, `Annotated` dependencies (`CurrentUser`, `AdminUser`), a
`require_roles` factory, and facility/booking services with audit entries.

**Human validation.** I specified and verified the business rules that the
first draft did not fully capture:

- A facility name is unique within a building, compared case-insensitively.
- Only **approved** bookings block a new request; overlapping pending requests
  may coexist, and approval re-checks both overlap and facility availability.
- Rejection requires a non-blank reason; cancellation is allowed only for
  pending or approved bookings and is restricted to the owner or an admin.
- Administrators cannot demote or deactivate their own account.
- Deactivating a user invalidates existing tokens because the user is reloaded
  from the database on every request.

**Result.** Committed after tests passed (commit `7d2165a` parent chain).

### Interaction 9 — Implementation of issues, work orders and asset services

**Prompt.** "Implement issue reporting, assignment to technicians with SLA due
times per priority, the work-order lifecycle with notes and verification,
idempotent escalation of breached work orders, feedback; and asset registration
with history and preventive-maintenance plans with due/overdue tracking."

**AI suggestion.** Issue creation with initial history, role-scoped listing,
assignment that validates an active technician and computes
`sla_due_at = now + SLA_HOURS[priority]`, a four-function workflow
(`start`, `block`, `resolve`, `close`), an `escalate-overdue` bulk endpoint,
one-time feedback, asset history entries and maintenance plans with a
`complete` action.

**Human validation.**

- I defined the lifecycle transitions and the rule that only an administrator
  may close after verifying a resolved work order; technicians may only act on
  their own assignments.
- I defined the roll-forward rule for maintenance plans
  (`next_due_date(max(due, today), frequency)`) so that overdue tasks do not
  stay permanently overdue and early completions keep the schedule.
- I specified month-end clamping and checked it with unit tests including
  29 February.
- Escalation was made idempotent by selecting only work orders with
  `escalated_at IS NULL`; resolved or closed work orders are excluded.
- A helper (`src/services/issues/service.py`) initially had a function-local
  import; this was moved to module level during review.

**Result.** Implemented and covered by `tests/test_issues.py` and
`tests/test_assets.py`.

### Interaction 10 — Analytics service

**Prompt.** "Implement admin-only analytics endpoints for the overview KPIs,
issues, work orders, facilities and assets. Return zero counts and `null`
averages for an empty database, and use canonical labels for breakdowns."

**AI suggestion.** Shared `_count` and `_grouped_counts` helpers, Python-side
duration averages using the `hours_between` helper, canonical label tuples for
statuses/categories/priorities, and top-five facilities by approved bookings.

**Human validation.** I reviewed the KPI definitions against `FR-INF-028`:
`issues_open = total − resolved − closed`; average response time uses
`work_order.assigned_at − issue.created_at`; average resolution time uses
`issue.resolved_at − issue.created_at`; due/overdue maintenance and work orders
match the list-endpoint rules. I designed the seeded scenario used in
`tests/test_analytics.py` so every metric is asserted against hand-calculated
values.

**Decision.** Accepted.

### Interaction 11 — Test generation and debugging

**Prompt.** "Write pytest tests through the public API using an in-memory
SQLite database: auth and token errors, role and ownership checks, facility
filters, booking overlap races, SLA hours per priority, valid and invalid
work-order transitions, escalation idempotency, feedback rules, maintenance
due/overdue filters and roll-forward, and analytics KPIs on a seeded scenario."

**AI suggestion.** 82 test functions (92 collected cases after parametrisation)
across six test modules, with shared fixtures in `tests/conftest.py` and API
arrangement helpers in `tests/helpers.py`.

**Human validation and corrections during the test runs.**

1. Five parametrised `next_due_date` expectations failed because the expected
   dates had been written as if 28 February had 31 days. I recalculated them
   from the calendar (daily → 1 March, weekly → 7 March, monthly → 28 March,
   quarterly → 28 May, semi-annual → 28 August, annual → 28 February 2027).
   The implementation was correct; the test data was wrong.
2. `test_admin_can_promote_a_member_to_technician` failed because its audit
   query returned the older `user.registered` row instead of `user.updated`.
   I added an explicit `AuditLog.action == "user.updated"` filter.
3. Some assertions were tightened during review (for example, the booking
   overlap test now checks both the approval race and an immediate rejection of
   a new overlapping request, and cancellation frees the slot).

**Result.** `92 passed` with one unrelated Starlette/httpx deprecation warning.
Additional manual smoke test on a real SQLite file confirmed bootstrap admin,
login, facility creation, analytics and 38 OpenAPI paths (45 operations).

### Interaction 12 — Lint fix for query parameters

**Problem.** `ruff check .` reported four `B008` findings: `Query(...)` calls
were being used as default argument values in the facility, booking, issue and
work-order list routes.

**Prompt.** "Resolve the B008 findings without adding per-file ignore rules."

**AI suggestion.** Move query declarations into `typing.Annotated`:

```python
facility_status: Annotated[FacilityStatus | None, Query(alias="status")] = None
min_capacity: Annotated[int | None, Query(ge=1)] = None
```

**Human validation.** The routes still parse `?status=...` and reject
`min_capacity=0` with `422`; the existing list-filter tests passed unchanged.
No Ruff configuration was weakened.

**Result.** `ruff check .` → *All checks passed!*

### Interaction 13 — AI-assisted refactoring pass

**Prompt (excerpt).** "Review the issues service. Replace the scattered status
checks in the work-order transition functions with a declarative transition
table, extract the duplicated work-order and history lookups, and remove the
repeated overdue-work-order condition in analytics. Add missing type
annotations on private router helpers. Do not change the HTTP contract or test
behaviour."

**AI suggestion.**

- A module-level `WORK_ORDER_TRANSITIONS` mapping and an `_ensure_transition`
  guard used by `start`, `block`, `resolve` and `close`.
- A `_sync_issue_status` helper and `_get_issue_history` /
  `_get_work_order_for_issue` lookup helpers.
- `_overdue_work_order_filters(now)` shared by the two analytics counts.
- Type annotations for `_token_response` and `_asset_detail_out`.

**Human validation.** I reviewed the diff (`git show 9faa253`, 4 files,
+74/−53, no test changes), checked that error codes were preserved (`409` for
illegal transitions, `400` for missing block reason), and re-ran the full
gates: **92 passed**, Ruff clean, Black clean. I also verified that the
`block`-before-`start` and `close`-before-`resolve` tests still receive `409`.

**Decision.** Accepted and committed separately from the feature commit so the
refactor is auditable on its own.

### Interaction 14 — Documentation and publication

**Prompt.** "Produce the README, the API reference, the assignment write-up
and this journal from the actual code and test results; create the GitHub
repository and push the commits."

**AI suggestion.** Drafted `README.md`, `docs/API.md` and `docs/REPORT.md`
directly from the routes, schemas and measured results (92 tests, Ruff clean,
Black clean, 38 paths / 45 operations), plus this journal. The repository was
created as `ifm-system` under the authenticated GitHub account and the commits
were pushed to `main`.

**Human validation.** Checked the README setup steps against the pinned
`requirements.txt`, verified that endpoint tables match the OpenAPI output,
confirmed `.env` and database files are ignored by git, and confirmed the
pushed repository contents. The write-up's coverage table was checked against
the FRS to ensure partial and missing requirements are stated honestly.

**Decision.** Accepted.

## Part C — Multi-agent development workflow (services 5 and 6)

### Interaction 15 – Planner agent

**Prompt.** "Read the requirements and implement a five-stage multi-agent workflow (Planner → Developer → Test → Security → Reviewer) and use it to review service 5 (Analytics) and implement service 6 (Notifications & Reminders) for the IFM System. Produce the plan with data model, API contracts, event hooks and 17 acceptance criteria."

**AI suggestion.** A 276-line plan at `docs/agentic/01-planner.md` with the Notification model, the notification service API, the event hooks in the issue/facility services, the admin-triggered reminder sweep and the three new analytics KPIs.

**Human validation.** The plan was checked against the requirements catalogue and the existing code before any code was written.

**Decision.** Accepted.

### Interaction 16 – Developer agent

**Prompt.** "Implement only the production/config changes from the plan. Do not modify tests."

**AI suggestion.** Added the `Notification` model, config setting `REMINDER_LOOKAHEAD_DAYS`, the notifications service/router, transactional event hooks (issue creation, issue status changes, work-order assignment, escalation, booking decisions, maintenance reminder sweep) and the three notification KPIs on the analytics overview.

**Human validation.** Baseline 92 tests still passed; ruff and black clean.

**Decision.** Accepted.

### Interaction 17 – Test agent

**Prompt.** "Add behavioural tests for the new endpoints, event hooks, dedupe/idempotency and security boundaries. Do not modify production code."

**AI suggestion.** New `tests/test_notifications.py` (10 tests) plus notification KPI assertions in `tests/test_analytics.py`; full suite 102 passed, ruff and black clean.

**Human validation.** Tests were run through the public API and in-memory SQLite fixtures; counts and failures were checked.

**Decision.** Accepted.

### Interaction 18 – Security agent

**Prompt.** "Audit the complete diff for trust boundaries, IDOR, role checks, input bounds and secret leakage; add abuse tests if gaps exist."

**AI suggestion.** No defects found; the added tests already cover cross-user read denial (404), inbox scoping, admin-only sweep access and database constraint rejection.

**Human validation.** Each finding was verified against the code.

**Decision.** Accepted (PASS).

### Interaction 19 – Reviewer agent

**Prompt.** "Review the diff, stage artifacts and plan conformance; give a verdict."

**AI suggestion.** `VERDICT: APPROVE` after checking plan conformance, gates (102 passed, ruff clean, black clean) and documentation gaps.

**Human validation.** Documentation updates for README, API.md, REPORT.md and this journal were done in a follow-up pass.

**Decision.** Accepted.

### Interaction 20 – Release and publication

**Prompt.** "Update the main project docs, commit, create the GitHub repositories and push."

**AI suggestion.** Updated README/API/REPORT/journal for the sixth service and the new counts (50 operations / 43 paths, 102 tests), created the companion workflow repository with the engine, role definitions, tests, example config, report (Markdown and Word) and saved run artifacts.

**Human validation.** Commit hashes and remote links were verified.

**Decision.** Accepted.
