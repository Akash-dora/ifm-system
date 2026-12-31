# Stage 4 – Security: S6 Notifications & Reminders + S5 Analytics Review

| Field | Value |
|---|---|
| Stage | 4 of 5 – Security (Planner → Developer → Test → Security → Reviewer) |
| Date | 2026-12-30 |
| Repository | `student-performance` (IFM System) |
| Baseline | `09ae21d`, 102 tests passed after the Test stage |

---

## 1. Scope and method

The security pass reviewed the complete working-tree diff for the S6 and
S5 changes, including:

- `src/models.py`
- `src/config.py`
- `src/main.py`
- `src/services/analytics/schemas.py`
- `src/services/analytics/service.py`
- `src/services/facilities/service.py`
- `src/services/issues/service.py`
- `src/services/notifications/`
- `tests/test_notifications.py`
- `config/.env.example`

It also inspected OpenAPI route metadata and the new tests for
authorization, ownership and input-boundary behaviour.

## 2. Trust-boundary and data-flow summary

Callers can only reach the notification feature through the authenticated API.

- `GET /api/v1/notifications`, `GET /api/v1/notifications/unread-count`,
  `POST /api/v1/notifications/read-all` and
  `POST /api/v1/notifications/{id}/read` require an authenticated active
  user (`CurrentUser`).
- `POST /api/v1/notifications/maintenance-reminders` requires the admin role
  (`AdminUser`).
- Every inbox query is restricted with `Notification.user_id == actor.id`;
  a missing id and an id owned by another user both produce the same `404`
  response, so the inbox does not leak ownership through error differentiation.
- There is no route to create a notification with caller-supplied title,
  message, kind, priority, user id or dedupe key.
- The reminder sweep only selects active maintenance plans whose asset is not
  retired.
- All query filters and updates use bound SQLAlchemy expressions; no string
  interpolation into SQL was found.
- Notification outputs omit `user_id` and `dedupe_key`.
- No credentials, JWT values or external delivery fields were added.

## 3. Findings

No confirmed defects were found.

| ID | Severity | Title | Status |
|---|---|---|---|
| SEC-1 | — | Missing or permissive notification route | Pass |
| SEC-2 | — | Cross-user notification access | Pass |
| SEC-3 | — | Arbitrary notification creation endpoint | Pass |
| SEC-4 | — | Invalid kind/priority/filter values | Pass |
| SEC-5 | — | Secret leakage in responses | Pass |
| SEC-6 | — | Duplicate notification creation | Pass |
| SEC-7 | — | Security-relevant regression test gap | None found |

The tests added in the Test stage cover cross-user read denial, inbox
scoping, invalid reminder-sweep role access and database constraint
rejection.

## 4. Security verdict

`PASS`

The implemented boundaries match the Planner's security requirements. External
email/SMS delivery remains out of scope and is documented as a limitation;
the delivered channel is the in-app notification centre.
