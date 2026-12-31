# Stage 3 – Test: S6 Notifications & Reminders + S5 Analytics Review

| Field | Value |
|---|---|
| Stage | 3 of 5 – Test (Planner → Developer → Test → Security → Reviewer) |
| Date | 2026-12-30 |
| Repository | `student-performance` (IFM System) |
| Baseline | `09ae21d`, 92 tests passed |

---

## 1. Summary

The Test Agent added `tests/test_notifications.py` and extended the existing
analytics test coverage for the new notification KPIs. The tests are public
API and database tests using the existing isolated in-memory SQLite
fixtures. No production code was modified by this stage.

## 2. Test matrix

| # | Test | Verifies |
|---|---|---|
| 1 | `test_issue_creation_creates_reporter_notification` | Issue creation creates exactly one `issue_created` notification for the reporter; response omits internal fields. |
| 2 | `test_issue_workflow_creates_one_status_notification_per_history_change` | Assignment, start, block, unblock, resolve and close create one `issue_status_changed` notification per status-history row; work-order assignment creates one notification for the technician. |
| 3 | `test_booking_decisions_create_owner_notifications` | Rejection and approval create `booking_decided` notifications for the booking owner; no cancellation notification is expected. |
| 4 | `test_escalation_creates_high_priority_notifications_for_admin_and_technician` | Overdue work-order escalation creates a `work_order_escalated`, `high`-priority notification for every active admin and the active assigned technician. |
| 5 | `test_maintenance_reminder_sweep_is_idempotent` | A due/overdue maintenance plan creates one notification per active recipient; an immediate second sweep creates none and reports the duplicate count. |
| 6 | `test_notification_inbox_is_scoped_limited_and_readable` | Inbox is owner-scoped, limit is applied after filtering, unread count is correct, single read is idempotent, another user's notification id returns 404, and other users have an empty inbox. |
| 7 | `test_read_all_marks_only_caller_unread` | `POST /notifications/read-all` marks only the caller's unread rows and reports the correct remaining unread count. |
| 8 | `test_analytics_overview_includes_notification_kpis` | S5 overview exposes total, unread and high-priority-unread notification counts. |
| 9 | `test_notification_database_constraints_and_dedupe_key` | Duplicate `dedupe_key` and invalid `kind` are rejected by database constraints. |
| 10 | `test_maintenance_reminder_sweep_requires_admin` | The reminder sweep requires authentication; members and technicians receive `403`. |

## 3. Files changed

| File | Change |
|---|---|
| `tests/test_notifications.py` | New test module for S6 and the S5 notification KPIs. |
| Existing test files | No production code or existing tests were changed. |

## 4. Verification results

The complete suite was run from the repository root with the project virtual
environment:

```powershell
.\venv\Scripts\python.exe -m pytest
```

Observed result:

```text
102 passed, 1 warning in 9.40s
```

Quality gates:

```text
.\venv\Scripts\python.exe -m ruff check .
All checks passed!
```

```text
.\venv\Scripts\python.exe -m black --check src tests
48 files would be left unchanged.
```

The one warning is the pre-existing Starlette/httpx TestClient deprecation
notice.

## 5. Defects found

No test defects or production defects were found in the new tests.
The initial draft of the duplicate-key constraint test needed a rollback
between duplicate and invalid-kind assertions; that test was corrected in the
test file.

## 6. Coverage notes

- The notification lifecycle test intentionally exercises the full issue and
  work-order state sequence, including repeated `blocked -> in_progress`
  cycles, and asserts the expected count per status-history row.
- The reminder sweep test verifies overdue classification, idempotency and
  duplicate counting.
- The inbox test verifies ownership isolation, limit behaviour and idempotent
  read actions without relying on private service functions.
