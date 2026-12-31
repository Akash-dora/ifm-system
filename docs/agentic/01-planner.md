# Stage 1 – Planner: S6 Notifications & Reminders + S5 Analytics Review

| Field | Value |
|-------|-------|
| Stage | 1 of 5 – Planner (Planner → Developer → Test → Security → Reviewer) |
| Date | 2026-12-30 |
| Repository | `student-performance` (IFM System, FastAPI + SQLAlchemy 2 + SQLite, Python 3.12) |
| Baseline commit | `09ae21d` |
| Baseline gates | `pytest` 92 passed, `ruff check .` clean, `black --check src tests` clean |

---

## 1. Problem statement

S5 (Analytics) reports operational KPIs but has no visibility into notification load.
S6 does not exist: reporters, technicians, booking owners and administrators are never
told about issue progress, work-order assignment/escalation, booking decisions or
upcoming preventive maintenance. This increment hardens S5 with three read-only
notification KPIs and delivers S6 as an **in-app notification centre** fed by
transactional event hooks inside the existing service layer. No e-mail/SMS/push
gateway is in scope; the schema records only what was stored for in-app reading.

## 2. Scope

In scope:
1. `notifications` table + ORM model `Notification` in `src/models.py`; existing tables untouched.
2. New package `src/services/notifications/` (`__init__.py`, `schemas.py`, `service.py`, `router.py`).
3. Event hooks in `issues/service.py` and `facilities/service.py`, and a manual maintenance-reminder sweep in `notifications/service.py`.
4. User-scoped inbox APIs and one admin-only sweep endpoint; no public notification-creation or cross-user read endpoint.
5. Three new fields on `GET /api/v1/analytics/overview`; all existing fields and endpoints unchanged.
6. Later-stage documentation updates (Section 11).

Non-goals: external delivery (e-mail, SMS, push, webhooks), delivery receipts/retry
queues, outbound schedulers (the sweep is triggered manually by an admin or by an
external cron hitting the endpoint), WebSocket/SSE, per-user notification preferences
or mute, notification deletion, mark-as-unread, offset/cursor pagination, reassignment
of work orders, schema migrations for existing databases (no Alembic in the project).

## 3. Data model and migration note

`Migration note:` table creation relies on `Base.metadata.create_all(bind=engine)` in
`create_app()` (`src/main.py`) and in the `db_engine` test fixture. `create_all` creates
missing tables only; an existing `ifm.db` from commit `09ae21d` gains `notifications`
automatically on next start because no existing table changes. There is no downgrade
path; dropping the feature locally means deleting `ifm.db` or `DROP TABLE notifications`.

`class Notification(Base)` – `__tablename__ = "notifications"`:

| Column | Type | Rules |
|--------|------|-------|
| `id` | Integer PK | |
| `user_id` | FK `users.id` `ondelete="CASCADE"`, `index=True`, not null | recipient; CASCADE (not RESTRICT) because a notification is derived per-user data, not an auditable business record (audit trail lives in `audit_logs`) |
| `kind` | String(40), not null | CHECK `ck_notifications_kind`: `IN ('issue_created','issue_status_changed','work_order_assigned','work_order_escalated','booking_decided','maintenance_due')` |
| `title` | String(150), not null | helper truncates |
| `message` | String(500), not null | helper truncates |
| `priority` | String(10), not null, default `'normal'` | CHECK `ck_notifications_priority`: `IN ('normal','high','critical')` (`critical` reserved; no rule emits it yet) |
| `entity_type` | String(40), nullable | `'issue'`, `'work_order'`, `'booking'`, `'maintenance_plan'`; no CHECK so future entity types need no table change |
| `entity_id` | Integer, nullable | id in the referenced table; no FK (polymorphic, same pattern as `audit_logs.entity_id`) |
| `is_read` | Boolean, not null, default `False` | Python-side default like other models |
| `read_at` | `UTCDateTime()`, nullable | set only when marked read |
| `dedupe_key` | String(200), nullable, UNIQUE (`uq_notifications_dedupe_key`) | NULLs are never deduplicated; stored value already includes the recipient scope `…:user:{user_id}` |
| `created_at` | `UTCDateTime()`, not null, default `utc_now` | |

Constraints / indexes in `__table_args__`:
- `UniqueConstraint("dedupe_key", name="uq_notifications_dedupe_key")`.
- `CheckConstraint("(is_read = TRUE AND read_at IS NOT NULL) OR (is_read = FALSE AND read_at IS NULL)", name="ck_notifications_read_state")` (`TRUE`/`FALSE` literals are accepted by SQLite ≥ 3.23 and PostgreSQL; avoids dialect-specific `0/1`).
- `Index("ix_notifications_user_created", "user_id", "created_at")` – inbox listing (newest first).
- `Index("ix_notifications_user_unread", "user_id", "is_read", "priority")` – unread count and priority filter.
- `Index("ix_notifications_entity", "entity_type", "entity_id")` – traceability lookups.

No ORM `relationship()` is added (consistent with the rest of `models.py`).
`src/config.py`: add `reminder_lookahead_days: int` to `Settings`, read from
`REMINDER_LOOKAHEAD_DAYS` (default `3`). Also add the variable to `config/.env.example`.

## 4. API contract

All paths are under `/api/v1`. Errors use the existing `{"detail": …}` envelope
(`AppError` handler in `src/main.py`). Roles use existing dependencies in
`src/dependencies.py` (`CurrentUser`, `AdminUser`).

### 4.1 `GET /notifications` — own inbox
- **Role:** any authenticated active user (`CurrentUser`). No `user_id` parameter exists; scope is always `user_id == current_user.id`.
- **Query:** `unread_only: bool = False`; `kind: NotificationKind | None`; `priority: NotificationPriority | None`; `limit: int = 50` (`Query(ge=1, le=200)`).
- **200:** JSON array of `NotificationOut`, newest first (`created_at DESC, id DESC`), at most `limit` items. No total/cursor is returned (limit is the pagination mechanism).
- **Errors:** `401` unauthenticated/inactive; `422` invalid `kind`, `priority`, `limit` (`0`, `201`, non-int) or `unread_only`.

`NotificationOut` (fields never include `user_id` or `dedupe_key`):
`id, kind, title, message, priority, entity_type, entity_id, is_read, read_at, created_at`.

### 4.2 `GET /notifications/unread-count` — own counters
- **Role:** `CurrentUser`. **200:** `UnreadCountOut` = `{ "unread": int, "high_priority_unread": int, "total": int }`, where `total` is all notifications owned by the caller, `unread` is own `is_read = false`, `high_priority_unread` is own unread with `priority IN ('high','critical')`. `401` only.

### 4.3 `POST /notifications/{notification_id}/read` — mark one own notification read
- **Role:** `CurrentUser`. No body. Declared **after** the static routes above.
- **200:** `NotificationOut` of the notification. First call sets `is_read=true`, `read_at=utc_now()`; repeating it returns the same body with the original `read_at` (idempotent, no second write).
- **404:** `{"detail": "Notification not found"}` for both a non-existent id and an id owned by another user (identical response, no existence leak). `401` unauthenticated; `422` non-integer id.

### 4.4 `POST /notifications/read-all` — mark all own unread as read
- **Role:** `CurrentUser`. No body.
- **200:** `ReadAllOut` = `{ "marked_read": int, "unread": int }` (`marked_read` = rows changed by this call, `unread` = remaining unread count for the caller, always 0). Calling again returns `marked_read: 0, unread: 0`; never touches other users' rows. `401` only.

### 4.5 `POST /notifications/maintenance-reminders` — run the reminder sweep
- **Role:** `AdminUser`. No request body.
- **Query:** `within_days: int | None = Query(default=None, ge=0, le=30)`; when omitted uses `min(30, max(0, get_settings().reminder_lookahead_days))`.
- **200:** `MaintenanceRemindersOut`:

| Field | Meaning |
|-------|---------|
| `within_days` | effective window used |
| `window_end` | `date` (`today + within_days`, UTC date) |
| `plans_scanned` | active plans with `next_due_date <= window_end` (overdue included) |
| `notifications_created` | notification rows actually inserted by this call |
| `duplicates_skipped` | `(plan, active recipient)` pairs skipped because the dedupe key already existed |
| `overdue_plans` | matched plans with `next_due_date < today` |

- **Errors:** `401` unauthenticated; `403` member or technician; `422` `within_days` outside `0..30` or non-integer.
- Idempotent for the same plan + `next_due_date`: a second call returns `notifications_created: 0` and `duplicates_skipped` equal to the previous `notifications_created` (assuming recipient set unchanged).

### 4.6 Changed: `GET /analytics/overview` (admin-only, unchanged path/role)
Adds three integer fields at the end of `OverviewOut`: `notifications_total`,
`notifications_unread`, `notifications_high_priority_unread` (same definitions as 4.2,
system-wide across all users). All 19 existing fields unchanged.

### 4.7 Explicitly absent endpoints
No `POST /notifications`, no arbitrary `PATCH`/`PUT`/`DELETE`, no `GET /notifications/{id}`,
no way to list or mark another user's notifications, no unread→unread toggle, no endpoint
that reports external delivery status.

## 5. Event-to-notification matrix

Helpers live in `src/services/notifications/service.py` and are imported by the event
services; they never import `issues`, `facilities` or `assets` services (no cycles).

- `notify_user(db, *, user_id: int, kind: str, title: str, message: str, priority: str = "normal", entity_type: str | None = None, entity_id: int | None = None, event_key: str | None = None) -> Notification | None` – stages one `Notification` on `db` without committing. Returns `None` when the recipient is missing/inactive or the dedupe key already exists.
- `notify_users(db, recipients: Iterable[User], **same) -> list[Notification]` – loops `notify_user`, returns only created rows.
- `active_users_with_roles(db, roles: tuple[str, ...]) -> list[User]` – `is_active IS TRUE AND role IN roles ORDER BY id`.
- Dedupe: stored key = `f"{event_key}:user:{user_id}"` (`event_key` is the event identity without recipient). Before staging, the helper checks (a) a per-session set of keys already staged in `db.info["notification_dedupe_keys"]` (the session uses `autoflush=False`, so a pending row is not yet visible to a query) and (b) `SELECT Notification.id WHERE dedupe_key = <scoped key>`. The UNIQUE constraint is the final guard.

| Trigger (exact function) | Kind | Recipients | Priority | `event_key` (before `:user:{id}`) | Where the hook goes |
|---|---|---|---|---|---|
| `create_issue` (`issues/service.py`) | `issue_created` | issue reporter (`actor`) | `normal` | `issue_created:issue:{issue.id}` | after `record_audit(..., "issue.created", ...)`; title/message include `issue.ticket_number`; also acts as the "open" status notification |
| `_sync_issue_status(db, issue, status, actor, note)` called from `assign_work_order` (assigned), `start_work_order` (in_progress), `block_work_order` (blocked), `resolve_work_order` (resolved), `close_work_order` (closed) | `issue_status_changed` | issue reporter (`issue.reporter_id`) | `normal` | `issue_status_changed:issue:{issue.id}:history:{history.id}` | `_add_history` is changed to `db.add(entry); db.flush(); return entry`; `_sync_issue_status` returns that history row and stages the notification. History id makes every repeated `blocked → in_progress` cycle unique. `assign_work_order` replaces its direct `_add_history(...)` call with `_sync_issue_status(db, issue, "assigned", actor, note or default_note)`. `create_issue` keeps calling `_add_history` directly, so creation never emits `issue_status_changed`. |
| `assign_work_order` (`issues/service.py`) | `work_order_assigned` | `work_order.technician_id` (existing code already rejects non-technician/inactive) | `normal` | `work_order_assigned:work_order:{work_order.id}` | after `record_audit(..., "work_order.assigned", ...)`, alongside the `issue_status_changed` from the line above; message: `work_order.work_order_number`, ticket number, priority, SLA due |
| `escalate_overdue_work_orders` (`issues/service.py`) | `work_order_escalated` | every active admin (`active_users_with_roles(db, ("admin",))`, computed once before the loop, **includes the acting admin**) plus `db.get(User, work_order.technician_id)` if active | `high` | `work_order_escalated:work_order:{work_order.id}:level:{work_order.escalation_level}` (level read after the existing `+= 1`) | inside the `for work_order in overdue:` loop, after `record_audit(..., "work_order.escalated", ...)`; the existing `escalated_at IS NULL` filter means a repeated call finds nothing and creates no notifications |
| `approve_booking` (`facilities/service.py`) | `booking_decided` | `booking.user_id` (owner) | `normal` | `booking_decided:booking:{booking.id}:approved` | after `record_audit(..., "booking.approved", ...)`, before `db.commit()`; message includes `booking.reference` and optional reason |
| `reject_booking` (`facilities/service.py`) | `booking_decided` | `booking.user_id` (owner) | `normal` | `booking_decided:booking:{booking.id}:rejected` | after `record_audit(..., "booking.rejected", ...)`; message includes `booking.reference` and the mandatory reason |
| `send_maintenance_reminders(db, actor, within_days=None)` (new, `notifications/service.py`) | `maintenance_due` | every active admin + every active technician (`active_users_with_roles(db, ("admin", "technician"))`, includes the triggering admin) | `high` if `plan.next_due_date < today` else `normal` | `maintenance_due:maintenance_plan:{plan.id}:next_due:{plan.next_due_date.isoformat()}` | new admin endpoint 4.5; message includes asset `name` / `asset_code`, `task_name`, due date, overdue wording |

Explicitly **not** notified: `cancel_booking`, `update_plan` (until swept again for the
new date), `complete_plan`, `create_plan`, `create_facility`, `create_booking`,
`add_feedback`, asset changes, login/role changes. Title/message are plain text built by
each call site; the helper truncates to 150/500 characters.

## 6. Business rules and edge cases

1. **Atomicity:** every hook stages rows before the existing `db.commit()` in the same function; trigger change, audit row and notification commit or roll back together. There is no `commit()`/`flush()` on failure and no best-effort background write. If staging raises, the triggering operation fails (no silent loss, no partial state).
2. **Inactive recipients:** `notify_user` loads the recipient with `db.get(User, user_id)`; `None` or `is_active is False` returns `None` without creating a row. Deactivating a user later does not remove existing notifications, but the user cannot authenticate (`get_current_user` rejects inactive accounts).
3. **Dedupe:** same `kind + event identity + recipient` never produces two rows, including when a helper is called twice in one transaction. A new `IssueStatusHistory` id, a new escalation level, a new decision or a new `next_due_date` is a new event. `dedupe_key` is nullable so ad-hoc/future notifications without an event key still work.
4. **Empty/populated DB:** `create_all` creates `notifications` even when no other data exists; all list/count/sweep responses are `[]` / zeros / `plans_scanned: 0` on an empty database; overview KPIs are `0`.
5. **Sweep window:** `today = utc_now().date()`; a plan matches when `is_active` and `next_due_date <= today + within_days` (so `within_days=0` means due today or overdue; overdue always included). Inactive plans and plans of retired assets (already deactivated by `update_asset`) never match. Config values outside `0..30` are clamped when used as the default.
6. **Sweep idempotency and counting:** one sweep is one transaction; `duplicates_skipped = Σ_plans (len(active_recipients) − len(created_for_plan))`. Completing a plan rolls `next_due_date` forward (`complete_plan`), so the next sweep for the new date creates fresh reminders; completing it early (same due date) keeps the key and the next sweep skips. Pausing a plan removes it from the next sweep; its existing notifications remain.
7. **Escalation idempotency:** existing query requires `escalated_at IS NULL`; the second `POST /work-orders/escalate-overdue` returns `[]` and adds nothing. If all admins are inactive and the technician is inactive, escalation still succeeds with zero notifications.
8. **Self-notification:** an admin who approves/rejects their own booking, escalates an overdue order or runs a sweep as an active admin receives the corresponding notification; this is intended (one code path, no actor exclusion).
9. **Read state:** marking read sets `is_read = true` and `read_at = utc_now()` together; the CHECK constraint forbids half-states. `read-all` uses one `UPDATE … WHERE user_id = :me AND is_read = FALSE` with a single timestamp. Read actions are not audited (they are inbox housekeeping, not business state changes, and the audit log is admin-readable); the sweep is audited.
10. **Ordering:** `created_at DESC, id DESC` gives deterministic newest-first order when several notifications share a timestamp.
11. **History ordering in `assign_work_order`:** `_add_history` now flushes, which flushes the pending `WorkOrder` too; ids and the existing audit details are unchanged. Callers that ignore the return value are unaffected.
12. **Audit entry for the sweep:** `record_audit(db, actor.id, "notifications.maintenance_reminders", "notification", None, "within_days=… plans=… created=… duplicates=…")`, written on every authorized sweep call including zero-result sweeps, committed with the notifications.

## 7. Security and privacy requirements

- **Authentication:** every `/notifications*` route uses `CurrentUser` or `AdminUser`; no public route is added.
- **Ownership enforced in the query, not after it:** `list_notifications`, `get_unread_count`, `mark_notification_read`, `mark_all_notifications_read` take `actor: User` (or a `user_id` taken from it) and always filter `Notification.user_id == actor.id`. No service function accepts a caller-supplied `user_id`.
- **No existence leak:** missing id and another user's id both give `404 Notification not found`; another user's rows are never counted in `unread-count`/`read-all` responses.
- **No arbitrary notification creation:** `notify_user`/`notify_users` are internal helpers, not exposed as routes; schemas only define response models and query enums. No route accepts `kind`, `title`, `message`, `user_id`, `dedupe_key` from the client.
- **No open redirect/HTML:** titles/messages are plain text derived from validated fields (ticket numbers, ids, notes already length-limited and stripped by existing schemas); the helper truncates. No URLs, no HTML, no user-supplied template strings.
- **No external delivery claims:** the table has no `channel`, `sent_at`, `delivered_at`, `delivery_status` or recipient e-mail column. Documentation must say "in-app only; no e-mail/SMS/push".
- **Sweep authorization:** admin only (`AdminUser`); technicians and members get `403`; the triggering admin must be active (enforced by `get_current_user`).
- **Least data in responses:** `NotificationOut` omits `user_id` and `dedupe_key` (internal event identity); `dedupe_key` never appears in any response. `entity_id`/`entity_type` are references the recipient can already resolve under existing authorization, or would get `403/404` from the owning resource endpoint if not.
- **Injection/concurrency:** all filters use bound SQLAlchemy expressions; `LIKE` is not used. The sweep is single-writer; the UNIQUE constraint on `dedupe_key` is the backstop (see risks).

## 8. Analytics changes (`src/services/analytics/`)

- `schemas.py` → `OverviewOut`: append `notifications_total: int`, `notifications_unread: int`, `notifications_high_priority_unread: int`.
- `service.py` → `get_overview`: import `Notification` from `src.models`; append
  `notifications_total=_count(db, Notification)`,
  `notifications_unread=_count(db, Notification, Notification.is_read.is_(False))`,
  `notifications_high_priority_unread=_count(db, Notification, Notification.is_read.is_(False), Notification.priority.in_(("high", "critical")))`
  as keyword arguments (all fields set by keyword; field order follows the schema). Update the docstring.
- No other analytics endpoint or query changes. `router.py` unchanged. Counts are system-wide and admin-only, matching existing KPIs.

## 9. File-by-file implementation checklist

| # | File | Action |
|---|------|--------|
| 1 | `src/models.py` | Add `Notification` model, imports (`Index`), constraints and indexes as in Section 3; do not touch existing models |
| 2 | `src/config.py` | Add `reminder_lookahead_days: int` to `Settings` and load `REMINDER_LOOKAHEAD_DAYS` (default 3) |
| 3 | `config/.env.example` | Add commented `REMINDER_LOOKAHEAD_DAYS=3` entry |
| 4 | `src/services/notifications/__init__.py` | New; one-line docstring matching other packages |
| 5 | `src/services/notifications/schemas.py` | New; `NotificationKind`, `NotificationPriority` Literals; `NotificationOut` (`from_attributes=True`), `UnreadCountOut`, `ReadAllOut`, `MaintenanceRemindersOut` |
| 6 | `src/services/notifications/service.py` | New; helpers (`notify_user`, `notify_users`, `active_users_with_roles`, internal scoped-key/dedupe) and user APIs (`list_notifications`, `get_unread_count`, `mark_notification_read`, `mark_all_notifications_read`) and `send_maintenance_reminders`; imports only `src.audit`, `src.config`, `src.exceptions`, `src.models`, `src.time_utils`-free stdlib, own schemas |
| 7 | `src/services/notifications/router.py` | New; `router = APIRouter(prefix="/notifications", tags=["notifications"])`, five routes of Section 4, static paths before `/{notification_id}/read` |
| 8 | `src/main.py` | Import and register `notifications_router` in the router tuple (after `work_orders_router`); optionally extend app `description` to mention in-app notifications |
| 9 | `src/services/issues/service.py` | `_add_history` add+flush+return; `_sync_issue_status` returns history and stages `issue_status_changed`; `assign_work_order` uses `_sync_issue_status` and stages `work_order_assigned`; `create_issue` stages `issue_created`; `escalate_overdue_work_orders` stages `work_order_escalated`; all before existing `db.commit()` |
| 10 | `src/services/facilities/service.py` | Stage `booking_decided` in `approve_booking` and `reject_booking` before `db.commit()`; leave `cancel_booking` alone |
| 11 | `src/services/analytics/schemas.py`, `service.py` | Add three KPI fields / counts (Section 8) |
| 12 | `docs/agentic/01-planner.md` | This file (the only file the Planner writes; later stages add their own files) |
| 13 | Documentation (later agents) | Section 11 |

Relative import convention to follow: services import helpers as
`from src.services.notifications.service import notify_user, notify_users` (absolute
`src.…` imports, as the repo already does); routers import `from src.services.notifications import service`.

## 10. Acceptance criteria and required test scenarios

### 10.1 Acceptance criteria (numbered, testable)

- **AC1** `notifications` table exists with the columns, CHECK constraints, UNIQUE `dedupe_key` and three indexes of Section 3; all pre-existing tables/columns are unchanged and the baseline 92 tests still pass.
- **AC2** `POST /api/v1/issues` creates exactly one `issue_created` notification for the reporter (`priority=normal`, `entity_type=issue`, `entity_id=issue.id`), containing the ticket number; `is_read=false`, `read_at=null`; no `dedupe_key`/`user_id` in API output.
- **AC3** Each of assignment, start, block, resolve and close creates one `issue_status_changed` notification for the reporter; a full `blocked → in_progress → blocked → in_progress` sequence yields one notification per status-history row; issue creation alone yields none.
- **AC4** `POST /api/v1/issues/{id}/assign` creates one `work_order_assigned` notification for the assigned technician (normal priority, `entity_type=work_order`), none for other technicians; a technician who is not assigned receives nothing.
- **AC5** `POST /api/v1/work-orders/escalate-overdue` creates one high-priority `work_order_escalated` notification for every active admin and the assigned technician per escalated work order; inactive admins are skipped; the acting admin is included; a second call returns `[]` and adds no notifications/audit rows; work orders that are not overdue, already escalated, or resolved/closed produce none.
- **AC6** Approving a booking creates one `booking_decided` notification (`…:approved`) for the owner with the reference; rejecting creates one (`…:rejected`) with the reason; cancelling creates none; overlapping/duplicate decisions (`409`) create no extra notification.
- **AC7** `POST /api/v1/notifications/maintenance-reminders` is `200` for an active admin, `403` for technician/member, `401` unauthenticated, `422` for `within_days` = -1 or 31. With default settings it behaves as `within_days=3`; it matches active plans with `next_due_date <= today + within_days` (overdue included, inactive plans excluded), notifies each active admin and active technician once per plan, sets `high` for overdue plans and `normal` otherwise, reports `plans_scanned`, `notifications_created`, `duplicates_skipped`, `overdue_plans`, `within_days`, `window_end`, and writes one `notifications.maintenance_reminders` audit row (including zero-result sweeps).
- **AC8** Sweep idempotency: an immediate second identical sweep returns `notifications_created=0` with `duplicates_skipped` equal to the first call's created count and adds no rows/audit duplicates beyond its own single audit row; after `complete_plan` moves `next_due_date`, the next sweep creates fresh reminders for active recipients; two plans never share a key; two recipients never share a key.
- **AC9** `GET /api/v1/notifications` returns only the caller's notifications, newest first (`created_at DESC, id DESC`), defaults to at most 50, accepts `limit` 1..200, filters `unread_only`, `kind`, `priority` correctly, ignores nothing silently (`kind=booking_decided` on a member's issue notifications returns `[]`), and returns `[]` for a fresh user; `limit=0`/`201`/unknown `kind`/`priority` → `422`.
- **AC10** `GET /api/v1/notifications/unread-count` returns correct `unread`, `high_priority_unread` (counts `high` and `critical`) and `total` per caller and does not change them.
- **AC11** `POST /api/v1/notifications/{id}/read` marks own notification read with `read_at` set, returns `200`; repeating returns `200` with unchanged `read_at`; another user's id and a non-existent id both return `404` with identical body; unauthenticated `401`.
- **AC12** `POST /api/v1/notifications/read-all` marks only the caller's unread rows read, returns `{marked_read, unread: 0}`; second call returns `{0, 0}`; another user's unread count and rows are untouched.
- **AC13** No route exists that lets a client create an arbitrary notification or read/modify another user's notifications (OpenAPI inspection + probes in §10.2).
- **AC14** `GET /api/v1/analytics/overview` (admin only) returns the 19 existing fields plus correct `notifications_total`, `notifications_unread`, `notifications_high_priority_unread`; all zeros on an empty DB; members/technicians still get `403`, unauthenticated `401`; no other analytics response shape changes.
- **AC15** Inactive recipients never receive new notifications (deactivated technician/admin/owner/reporter cases), while historical notifications remain intact.
- **AC16** Transactionality: a failure inside a triggering service after the notification is staged leaves neither the business change nor the notification nor the audit row after rollback.
- **AC17** Gates after implementation: `pytest` all green (baseline 92 + new tests), `ruff check .` clean, `black --check src tests` clean; documentation reflects actual counts.

### 10.2 Test scenarios for Test / Security agents

- **Test agent – `tests/test_notifications.py` (new), plus additions to `tests/test_analytics.py` / `tests/test_issues.py` / `tests/test_facilities.py`:**
  1. Issue lifecycle end-to-end: create → assign → start → block → start → block → start → resolve → close; assert reporter's inbox has 1 `issue_created` + one `issue_status_changed` per history entry after creation (including the repeated `blocked`/`in_progress` cycles), each with the right `entity_id` and distinct `dedupe_key` in DB; technician has 1 `work_order_assigned`.
  2. Rollback: service-level test with `db_session`, monkeypatch `Session.commit` on the session instance to raise, call `assign_work_order`, expect the exception, rollback, assert zero `WorkOrder`, zero `Notification`, zero new `AuditLog`; direct helper test `notify_user(...); db.rollback()` → 0 rows.
  3. Dedupe: calling `notify_user` twice with the same `event_key` and recipient in one session returns a row then `None`; two recipients share an event key and both get rows with distinct stored keys; raw DB insert of the same `dedupe_key` raises `IntegrityError`.
  4. Inactive recipients: deactivate technician before assign → existing `400` from assignment (already covered) and no notification; deactivate an admin before escalation → skipped; deactivate owner after booking and then approve → no `booking_decided`; deactivate reporter after issue creation, then assign → `issue_status_changed` skipped while technician is still notified; an escalation with all admins inactive still returns the work order.
  5. Booking decisions: approve/reject notifications, no notification on cancel, no duplicate on `409` re-approval; approving own booking notifies the admin once.
  6. Escalation: multiple admins (one inactive), two overdue work orders sharing one technician → per work order: active admins + technician each once; second call idempotent; messages contain work-order number/level/due.
  7. Sweep: empty DB (`plans_scanned: 0`, audit row exists); plans due today, overdue, inside window, outside window, inactive; `within_days` 0, explicit 7, >30 → 422, -1 → 422, omitted → default from `get_settings()` (monkeypatch env + `get_settings.cache_clear()`, restore in teardown, or assert against the clamped settings value); recipients = active admins + active technicians only (inactive user excluded; member never notified); priority `high` vs `normal`; second sweep duplicates; complete overdue plan then sweep → new reminder for rolled date; `PATCH` reschedule to a new date then sweep → new reminder (document as intended).
  8. Inbox API: three notifications for user, `limit=2` returns the two newest in order; `unread_only`, `kind`, `priority` filters individually and combined; unknown `kind` → 422; `limit` boundaries 1/50/200 valid, 0/201 invalid; empty inbox `[]`.
  9. Unread count and read flows: mixed priorities incl. a manually inserted `critical` row (counts in `high_priority_unread`); mark read once/repeat; mark-all with other users' rows present; read-all on empty inbox.
  10. Analytics: overview on empty DB has three new zeros; after the `populated` fixture the three KPIs equal counts from the notifications table (compute from DB rather than hard-coding fragile totals); existing assertions untouched; baseline analytics tests still pass despite notification side effects.
  11. Schema: invalid `kind`/`priority`/half-read state rejected by CHECK constraints via raw ORM insert (`IntegrityError`); duplicate `dedupe_key` rejected; multiple NULL `dedupe_key` rows allowed; deleting a user cascades notifications (FK pragma note: SQLite only enforces `ON DELETE CASCADE` when `PRAGMA foreign_keys=ON`; test behavior accordingly or assert via ORM-level expectations).
- **Security agent probes:**
  1. Member A tries `POST /notifications/{id_of_B}/read` → `404` identical to a random id; B's row remains unread; A's `unread-count` and `read-all` never count or touch B's rows; no response body of any inbox endpoint contains another user's notifications.
  2. Enumerate OpenAPI: only the five routes of Section 4 exist under `/notifications`; `POST /notifications` and `PATCH/PUT/DELETE` return `405`/`404`; no `user_id` query parameter is accepted/honored on any inbox route (attempt `?user_id=<other>` and confirm it is ignored or rejected, never expands scope).
  3. Member and technician calling the sweep get `403` and no notifications/audit rows are created; unauthenticated calls on every new route → `401`; deactivated admin token → `401`.
  4. Response bodies omit `user_id` and `dedupe_key`; OpenAPI schemas for `NotificationOut`, `UnreadCountOut`, `ReadAllOut`, `MaintenanceRemindersOut` contain only the listed fields; no `sent_at`/`delivery` fields exist.
  5. `within_days` negative/huge/non-numeric → `422`; path id non-integer → `422`; SQL-injection-style strings in `kind`/`priority` → `422` not `500`.
  6. Stored XSS-smoke: a note containing `<script>` is stored and returned verbatim as JSON text (no HTML rendering server-side), truncated to the column limit, and cannot alter another user's inbox.
  7. Sweep audit row exists with actor = calling admin; read actions produce no audit rows (by design); verify no secrets or e-mail addresses appear in notification titles/messages.

## 11. Documentation updates (later stages; not done by Planner)

- `README.md`: services table add row 6 (Notifications & Reminders, package `src/services/notifications/`); architecture tree add the package, `Notification` in the models list and `tests/test_notifications.py`; API summary rows for the five notification endpoints; business-rules bullet for notifications/reminders/dedupe; limitations rewrite (in-app only, no e-mail/SMS/push, no scheduler – manual admin or external cron calling the sweep, read markers not audited); `REMINDER_LOOKAHEAD_DAYS` in the environment table; update test counts/module table and the "45 operations across 38 paths" figure after implementation (the new total is 50 operations across 43 paths if all five routes are added – recount from `/openapi.json`).
- `docs/API.md`: new "Notifications" section with roles, query parameters, response fields and status codes per Section 4; update the Analytics overview table with the three new fields; update the "Referenced identifiers" list and any endpoint count.
- `docs/REPORT.md`: services table and requirements coverage (`FR-INF-008`, `FR-INF-015`, `FR-INF-019`, `FR-INF-022` move from future work to in-app coverage), data model (3.2), business rules (3.3), security (4), testing evidence (7), limitations (9), commit/appendix (11).
- `AI_ENGINEERING_JOURNAL.md`: append the five-agent workflow entry and validation notes.
- New workflow write-up (for example `docs/agentic/README.md` or a REPORT appendix) linking this plan, the developer, test, security and reviewer outputs, stating the baseline (`09ae21d`, 92 passed) and the final gate results.

## 12. Risks, assumptions and open questions

- **Assumption – admin self-notification:** the acting admin is included in escalation and sweep recipients when active; no actor-exclusion rule.
- **Assumption – `critical` priority:** allowed by schema and counted as high-priority unread, but no current event emits it.
- **Assumption – no pagination beyond `limit`:** newest-first with a bounded limit is sufficient; total counts come from `unread-count` / analytics.
- **Assumption – history id as change identity:** depends on the planned `_add_history` change returning the flushed row; if Developer keeps `_add_history` returning `None`, use a status-history count lookup instead, but the key format must remain one-per-history-row.
- **Risk – concurrent sweeps:** two parallel sweep requests could both pass the dedupe pre-check and one would raise `IntegrityError` on commit (`500`). SQLite serializes writers so this is unlikely; document as a limitation. Optional hardening if the Developer wants it: wrap each plan's inserts in `db.begin_nested()` and treat `IntegrityError` as duplicate. Not required for acceptance.
- **Risk – SQLite FK enforcement:** `ON DELETE CASCADE` on `user_id` is a no-op on SQLite connections without `PRAGMA foreign_keys=ON`; the application never deletes users, so this is documented only. The ORM/relationship layer must not rely on cascade for correctness.
- **Risk – config caching in tests:** `get_settings()` is `lru_cache`d; tests changing `REMINDER_LOOKAHEAD_DAYS` must clear the cache and restore it, or assert against the clamped settings value. `load_dotenv()` means a local `.env` could override the default for a developer; CI/tests should set the variable explicitly.
- **Risk – message content:** notification text includes notes/reasons that may be edited by callers (≤300/1000 chars); helper truncation to 500 is the only guard. Do not add free-form fields beyond what the hooks pass.
- **Open question (non-blocking):** none requiring user input; if a requirement owner wants e-mail delivery or a background scheduler later, that is a separate service with its own outbox table and is explicitly out of scope here.
