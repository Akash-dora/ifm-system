# Stage 2 – Developer: S6 Notifications & Reminders + S5 Analytics Review

| Field | Value |
|---|---|
| Stage | 2 of 5 – Developer (Planner → Developer → Test → Security → Reviewer) |
| Date | 2026-12-30 |
| Repository | `student-performance` (IFM System, FastAPI + SQLAlchemy 2.1 + SQLite, Python 3.12) |
| Baseline commit | `09ae21d` |
| Baseline gates | 92 tests passed, Ruff clean, Black clean |

---

## 1. Summary

The Developer Agent implemented the production portion of the Planner contract:
the S6 in-app notification centre, all event hooks into existing services,
the admin-triggered maintenance reminder sweep, the new configuration setting,
S5 overview notification KPIs, router registration and database model. The
existing 92 baseline tests were used as the first regression gate. Tests for
the new behaviour were added in the following stage and are recorded in
`03-test.md`.

## 2. Files changed

| File | Change |
|---|---|
| `config/.env.example` | Added `REMINDER_LOOKAHEAD_DAYS=3`. |
| `src/config.py` | Added `reminder_lookahead_days` to `Settings` and loaded `REMINDER_LOOKAHEAD_DAYS`. |
| `src/models.py` | Added the `Notification` ORM model, CHECK constraints, unique dedupe key and three indexes. |
| `src/main.py` | Imported and registered `src.services.notifications.router`; updated the app description. |
| `src/services/analytics/schemas.py` | Appended `notifications_total`, `notifications_unread` and `notifications_high_priority_unread` to `OverviewOut`. |
| `src/services/analytics/service.py` | Counts the three notification KPIs in `get_overview`. |
| `src/services/facilities/service.py` | Added `booking_decided` notifications for approved and rejected bookings. |
| `src/services/issues/service.py` | Added issue-creation and status-change notifications, work-order assignment notifications, escalation notifications, and history flushing so status notifications have stable event identities. |
| `src/services/notifications/__init__.py` | New package marker. |
| `src/services/notifications/schemas.py` | New request/response schemas, kind/priority literals and Pydantic response models. |
| `src/services/notifications/service.py` | New helper, dedupe, inbox, unread-count, read, read-all and maintenance reminder sweep logic. |
| `src/services/notifications/router.py` | New HTTP routes for the inbox and admin-only reminder sweep. |

## 3. Plan conformance

Relevant acceptance criteria and implementation locations:

| AC | Requirement | Implementation |
|---|---|---|
| AC1 | Notification model, constraints, unique dedupe key and indexes | `src/models.py`, `Notification` class |
| AC2 | Issue creation notifies reporter | `src/services/issues/service.py::create_issue` |
| AC3 | Each issue status-history change notifies reporter | `src/services/issues/service.py::_sync_issue_status` |
| AC4 | Work-order assignment notifies technician | `src/services/issues/service.py::assign_work_order` |
| AC5 | Escalation notifies active admins and assigned technician | `src/services/issues/service.py::escalate_overdue_work_orders` |
| AC6 | Booking approval/rejection notifies owner | `src/services/facilities/service.py::approve_booking`, `reject_booking` |
| AC7 | Admin-only maintenance reminder sweep | `src/services/notifications/service.py::send_maintenance_reminders` |
| AC8 | Sweep idempotency | Dedupe key includes plan id and `next_due_date` |
| AC9–AC12 | Inbox listing, unread count, single read and read-all | `src/services/notifications/service.py`, `router.py` |
| AC13 | No arbitrary notification-creation or cross-user endpoints | Only internal helper routes are exposed; inbox queries are owner-scoped |
| AC14 | S5 overview gains notification KPIs | `src/services/analytics/schemas.py`, `service.py::get_overview` |
| AC15 | Inactive recipients are skipped | `notify_user` loads the recipient and checks `is_active` |
| AC16 | Triggering operations remain atomic | Notifications are staged on the same session before the existing `db.commit()` |
| AC17 | Gates after implementation | Baseline 92 tests, Ruff and Black passed |

## 4. Key design decisions

- Notification creation uses a recipient-scoped dedupe key of the form
  `<event_key>:user:<user_id>`.
- A session-level set is maintained in `db.info` so duplicate events inside
  the same transaction are skipped; the database unique constraint is the
  backstop.
- `_add_history` now flushes and returns the history row, giving every issue
  status change a stable event identity.
- `_sync_issue_status` stages the reporter notification for assignment,
  start, block, unblock, resolve and close transitions.
- `assign_work_order` uses `_sync_issue_status` for the issue status change
  and separately notifies the assigned technician.
- Escalation notifications go to active admins and the active assigned
  technician with `priority="high"`.
- The reminder sweep joins `Asset` and excludes retired assets.
- Inbox responses deliberately omit `user_id` and `dedupe_key`.
- Read state is stored as the pair `is_read=True` and `read_at`, enforced by a
  database CHECK constraint.

## 5. Deviations from the plan

- `list_notifications` was reordered so filters are applied before `limit`.
  This is clearer and guarantees the limit is applied after filtering.
- The reminder plan query now joins `Asset` and excludes retired assets, as
  required by the plan.
- The `.env.example` assignment line was corrected to contain
  `REMINDER_LOOKAHEAD_DAYS=3`.
- Tests were not modified by this stage; the Test Agent added the new test
  module in the next stage.

## 6. Verification results

The Developer Agent ran the existing baseline suite after the production
changes:

```text
.\venv\Scripts\python.exe -m pytest -q
92 passed, 1 warning in 9.23s
```

```text
.\venv\Scripts\python.exe -m ruff check .
All checks passed!
```

```text
.\venv\Scripts\python.exe -m black --check src tests
43 files would be left unchanged.
```

The final combined run after the Test Agent adds its tests is recorded in
`03-test.md` and gives **102 passed**.

## 7. Known limitations left for later stages

- New endpoint tests, security probes and the final reviewer verdict are
  owned by the Test, Security and Reviewer stages.
- Documentation updates for S6, the API reference and the assignment report
  are also owned by the documentation/release pass.
- Concurrent duplicate event attempts are protected by the dedupe set and
  database constraint, but the code does not add a retry/savepoint mechanism
  for a simultaneous second writer.
