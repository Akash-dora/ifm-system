# API Reference

Base URL (local): `http://127.0.0.1:8000`  
API prefix: `/api/v1`  
Interactive docs: `/docs` (Swagger UI), `/redoc`  
Machine-readable schema: `/openapi.json`

## Conventions

- **Authentication:** send `Authorization: Bearer <access_token>` on every
  endpoint marked *authenticated*. Tokens are returned by register/login and
  expire after `JWT_EXPIRE_MINUTES` (default 60).
- **Content type:** `application/json` for all request bodies.
- **Timestamps:** ISO-8601. Send timezone-aware values (for example
  `2026-12-31T09:00:00+05:30` or `2026-12-31T03:30:00Z`); naive values are
  treated as UTC. Responses are in UTC.
- **Dates:** ISO-8601 calendar dates (`YYYY-MM-DD`).
- **Errors:** `{"detail": "<message>"}` with status codes:

| Code | Meaning |
|------|---------|
| 400 | Business-rule violation (bad time range, missing reason, non-technician assignee, invalid state input) |
| 401 | Missing, malformed, invalid or expired token; wrong credentials; inactive account |
| 403 | Authenticated but not allowed by role or resource ownership |
| 404 | Resource does not exist |
| 409 | Conflict: duplicate facility/asset, booking overlap, unavailable facility, duplicate work order, invalid workflow transition, duplicate feedback |
| 422 | Request schema validation error (FastAPI default format) |

- **Roles:** `member` (self-registered), `technician`, `admin`.
- **Referenced identifiers:** `facility_id`, `technician_id`, `user_id`,
  `issue_id`, `work_order_id`, `asset_id`, `plan_id`, `booking_id`.

---

## 1. Meta

| Method | Path | Role | Description |
|--------|------|------|-------------|
| GET | `/` | Public | Service name, version, links to docs and health |
| GET | `/health` | Public | `{"status": "ok"}` |

## 2. Authentication and users

| Method | Path | Role | Body | Success | Notes |
|--------|------|------|------|---------|-------|
| POST | `/api/v1/auth/register` | Public | `email`, `password` (8–128 chars), `full_name` | `201` token + user | Creates a `member` account; duplicate email (case-insensitive) → `409` |
| POST | `/api/v1/auth/login` | Public | `email`, `password` | `200` token + user | Wrong credentials or inactive account → `401` |
| GET | `/api/v1/auth/me` | Authenticated | – | `200` user | Current profile |
| GET | `/api/v1/users` | Admin | Query: `role`, `is_active` | `200` list of users | Optional filters |
| PATCH | `/api/v1/users/{user_id}` | Admin | Any of `role` (`admin`/`technician`/`member`), `is_active`, `full_name` | `200` user | Empty body → `400`; unknown user → `404`; admin cannot demote or deactivate self → `400` |

Token response shape:

```json
{
  "access_token": "<jwt>",
  "token_type": "bearer",
  "expires_in_minutes": 60,
  "user": {
    "id": 1,
    "email": "admin@example.com",
    "full_name": "Facilities Administrator",
    "role": "admin",
    "is_active": true,
    "created_at": "2026-12-30T10:00:00Z"
  }
}
```

## 3. Audit logs

| Method | Path | Role | Query | Success |
|--------|------|------|-------|---------|
| GET | `/api/v1/audit-logs` | Admin | `entity_type`, `action`, `limit` (1–500, default 100) | `200` list, newest first |

Each entry: `id`, `actor_id`, `action`, `entity_type`, `entity_id`, `details`,
`created_at`.

Recorded actions: `user.registered`, `user.logged_in`, `user.updated`,
`facility.created`, `facility.updated`, `booking.created`, `booking.approved`,
`booking.rejected`, `booking.cancelled`, `issue.created`,
`issue.feedback_submitted`, `work_order.assigned`, `work_order.started`,
`work_order.blocked`, `work_order.resolved`, `work_order.closed`,
`work_order.escalated`, `asset.created`, `asset.updated`,
`maintenance_plan.created`, `maintenance_plan.updated`,
`maintenance_plan.completed`, `notifications.maintenance_reminders`.

## 4. Facilities

| Method | Path | Role | Body / Query | Success | Notes |
|--------|------|------|--------------|---------|-------|
| POST | `/api/v1/facilities` | Admin | `name`, `building`, `facility_type`, `capacity` (> 0), `description` | `201` facility | Duplicate `(building, name)` case-insensitive → `409` |
| GET | `/api/v1/facilities` | Authenticated | Query: `building`, `facility_type`, `status`, `min_capacity`, `search` | `200` list | `search` matches name, building, type, description (case-insensitive substring) |
| GET | `/api/v1/facilities/{facility_id}` | Authenticated | – | `200` facility | `404` if missing |
| PATCH | `/api/v1/facilities/{facility_id}` | Admin | Any of `name`, `building`, `facility_type`, `capacity`, `description`, `status` (`available`/`under_maintenance`/`closed`) | `200` facility | Empty body → `400`; duplicate name in building → `409` |

Facility fields: `id`, `name`, `building`, `facility_type`, `capacity`,
`description`, `status`, `created_at`, `updated_at`.

## 5. Bookings

| Method | Path | Role | Body / Query | Success | Notes |
|--------|------|------|--------------|---------|-------|
| POST | `/api/v1/bookings` | Authenticated | `facility_id`, `purpose` (3–300 chars), `start_time`, `end_time` | `201` booking (`pending`) | `400` if `end_time <= start_time` or start is not in the future; `404` unknown facility; `409` if facility is not `available` or overlaps an `approved` booking |
| GET | `/api/v1/bookings` | Authenticated | Query: `status`, `facility_id` | `200` list | Members/technicians see only their own; admins see all |
| GET | `/api/v1/bookings/{booking_id}` | Owner or admin | – | `200` booking | Other users → `403`; unknown → `404` |
| POST | `/api/v1/bookings/{booking_id}/approve` | Admin | Optional `reason` | `200` booking (`approved`) | Pending only (`409` otherwise); re-checks facility availability and approved-booking overlap (`409`) |
| POST | `/api/v1/bookings/{booking_id}/reject` | Admin | `reason` (required, non-blank) | `200` booking (`rejected`) | Blank/missing reason → `400`; pending only (`409` otherwise) |
| POST | `/api/v1/bookings/{booking_id}/cancel` | Owner or admin | – | `200` booking (`cancelled`) | Pending or approved only (`409` otherwise); cancelling frees the slot |

Booking fields: `id`, `reference` (`BKG-000001`), `facility_id`, `user_id`,
`purpose`, `start_time`, `end_time`, `status`, `decision_reason`, `decided_by`,
`decided_at`, `created_at`.

Overlap rule: two intervals overlap when `existing.start_time < new.end_time`
and `existing.end_time > new.start_time`. Back-to-back intervals do not
overlap. Only `approved` bookings block new requests or approvals; competing
`pending` requests may coexist and the first approval wins.

## 6. Issues (complaints)

| Method | Path | Role | Body / Query | Success | Notes |
|--------|------|------|--------------|---------|-------|
| POST | `/api/v1/issues` | Authenticated | `facility_id`, `category`, `description` (5–2000 chars), `urgency` (`low`/`medium`/`high`, default `medium`) | `201` issue (`open`) | Categories: `electrical`, `plumbing`, `civil`, `hvac`, `mechanical`, `lift`, `fire_safety`, `other`. Unknown facility → `404` |
| GET | `/api/v1/issues` | Authenticated | Query: `status`, `facility_id`, `category`, `urgency` | `200` list | Admins see all, members see own reported issues, technicians see issues assigned to them |
| GET | `/api/v1/issues/{issue_id}` | Reporter, assigned technician or admin | – | `200` issue detail | Includes `work_order` (or `null`) and chronological `history`; other users → `403` |
| GET | `/api/v1/issues/{issue_id}/history` | Reporter, assigned technician or admin | – | `200` history list | Entries: `id`, `status`, `changed_by`, `note`, `changed_at` |
| POST | `/api/v1/issues/{issue_id}/assign` | Admin | `technician_id`, optional `priority` (`low`/`medium`/`high`/`critical`), optional `note` | `201` work order | Issue must be open and not already assigned; assignee must be an active technician; priority defaults to issue urgency; `sla_due_at = assigned_at + SLA_HOURS[priority]` |
| POST | `/api/v1/issues/{issue_id}/feedback` | Reporter only | `rating` (integer 1–5), optional `comment` | `200` issue | Only after `resolved` or `closed` (`409` before); one feedback per issue (`409` on repeat); non-reporter → `403` |

Issue fields: `id`, `ticket_number` (`IFM-000001`), `reporter_id`,
`facility_id`, `category`, `description`, `urgency`, `status`, `created_at`,
`updated_at`, `resolved_at`, `feedback_rating`, `feedback_comment`,
`feedback_at`.

Issue statuses: `open`, `assigned`, `in_progress`, `blocked`, `resolved`,
`closed`.

## 7. Work orders

| Method | Path | Role | Body / Query | Success | Notes |
|--------|------|------|--------------|---------|-------|
| GET | `/api/v1/work-orders` | Admin or technician | Query: `status`, `priority`, `overdue_only` (bool), `technician_id` (admin only) | `200` list | Technicians always see only their own work orders, ordered by `sla_due_at` |
| POST | `/api/v1/work-orders/escalate-overdue` | Admin | – | `200` list of newly escalated work orders | Selects active work orders with `sla_due_at < now` and `escalated_at IS NULL`; sets `escalated_at`, increments `escalation_level`, writes audit rows; a second immediate call returns `[]` |
| GET | `/api/v1/work-orders/{work_order_id}` | Admin or assigned technician | – | `200` work order | Other technicians → `403`; unknown → `404` |
| POST | `/api/v1/work-orders/{work_order_id}/start` | Admin or assigned technician | Optional `note` | `200` work order (`in_progress`) | Allowed from `assigned` or `blocked`; sets `started_at` only the first time |
| POST | `/api/v1/work-orders/{work_order_id}/block` | Admin or assigned technician | `note` (required, non-blank reason) | `200` work order (`blocked`) | Only from `in_progress`; blank/missing reason → `400` |
| POST | `/api/v1/work-orders/{work_order_id}/resolve` | Admin or assigned technician | `resolution_notes` (3–1000 chars), optional `time_spent_minutes` (≥ 0), optional `parts_used` | `200` work order (`resolved`) | Allowed from `in_progress` or `blocked`; also marks the issue `resolved` and sets `resolved_at` |
| POST | `/api/v1/work-orders/{work_order_id}/close` | Admin | Optional `note` | `200` work order (`closed`) | Only from `resolved`; verification step; also marks the issue `closed` |

Work-order state machine:

```text
assigned ──► in_progress ──► blocked
                 │  ▲           │
                 │  └───────────┘  (start)
                 ▼
              resolved ──► closed
                 ▲
        blocked ─┘ (resolve)
```

Any other transition returns `409`. A blocked work order can be resolved
directly. `closed` is terminal; closing requires the admin role.

Work-order fields: `id`, `work_order_number` (`WO-000001`), `issue_id`,
`technician_id`, `priority`, `status`, `assigned_at`, `sla_due_at`,
`started_at`, `resolved_at`, `closed_at`, `resolution_notes`,
`time_spent_minutes`, `parts_used`, `escalated_at`, `escalation_level`,
`sla_breached`, `created_at`, `updated_at`.

`sla_breached` is `true` when the status is `assigned`, `in_progress` or
`blocked` and the current UTC time is past `sla_due_at`; resolved and closed
work orders always report `false`.

## 8. Assets

| Method | Path | Role | Body / Query | Success | Notes |
|--------|------|------|--------------|---------|-------|
| POST | `/api/v1/assets` | Admin | `name`, `asset_type`, `serial_number`, `facility_id`, `location_detail`, optional `purchase_date`, `warranty_expiry` | `201` asset | Asset types: `electrical`, `plumbing`, `civil`, `hvac`, `mechanical`, `lift`, `fire_safety`, `furniture`, `it_equipment`, `other`. Duplicate `(asset_type, serial_number)` case-insensitive → `409`; unknown facility → `404`; a `registered` history entry is created |
| GET | `/api/v1/assets` | Admin or technician | Query: `asset_type`, `asset_status`, `facility_id`, `search` | `200` list | `search` matches name, serial number, location |
| GET | `/api/v1/assets/{asset_id}` | Admin or technician | – | `200` asset detail | Includes `history` (newest first) and `maintenance_plans` (ordered by next due date) |
| PATCH | `/api/v1/assets/{asset_id}` | Admin | Any of `name`, `location_detail`, `status` (`in_service`/`under_maintenance`/`retired`), `purchase_date`, `warranty_expiry` | `200` asset | Status change appends `status_changed` history; location change appends `relocated`; retiring deactivates active plans |

Asset fields: `id`, `asset_code` (`AST-000001`), `name`, `asset_type`,
`serial_number`, `facility_id`, `location_detail`, `status`, `purchase_date`,
`warranty_expiry`, `created_at`, `updated_at`.

History entry fields: `id`, `action`, `note`, `performed_by`, `created_at`.
Actions: `registered`, `status_changed`, `relocated`,
`maintenance_plan_created`, `maintenance_completed`.

## 9. Preventive maintenance plans

| Method | Path | Role | Body / Query | Success | Notes |
|--------|------|------|--------------|---------|-------|
| POST | `/api/v1/assets/{asset_id}/maintenance-plans` | Admin | `task_name` (3–150 chars), `frequency` (`daily`/`weekly`/`monthly`/`quarterly`/`semi_annual`/`annual`), `start_date` | `201` plan | `next_due_date` initially equals `start_date`; retired asset → `409`; unknown asset → `404` |
| GET | `/api/v1/maintenance-plans` | Admin or technician | Query: `asset_id`, `due_only`, `overdue_only`, `include_inactive` | `200` list | Active plans only unless `include_inactive=true`; `due_only` → `next_due_date <= today`; `overdue_only` → `next_due_date < today` |
| GET | `/api/v1/maintenance-plans/{plan_id}` | Admin or technician | – | `200` plan | `404` if missing |
| PATCH | `/api/v1/maintenance-plans/{plan_id}` | Admin | Any of `task_name`, `frequency`, `is_active` | `200` plan | Changing frequency recomputes `next_due_date` from `last_completed_at` date if completed, otherwise from `start_date`; empty body → `400` |
| POST | `/api/v1/maintenance-plans/{plan_id}/complete` | Admin | – | `200` plan | Inactive plan → `409`; sets `last_completed_at`, rolls `next_due_date` forward from `max(scheduled due date, today)`, appends `maintenance_completed` asset history and audit entry |

Plan fields: `id`, `asset_id`, `task_name`, `frequency`, `start_date`,
`next_due_date`, `is_active`, `last_completed_at`, `is_due`, `is_overdue`,
`created_at`, `updated_at`.

Month-end clamping examples: `2026-01-31` + monthly → `2026-02-28`;
`2028-01-31` + monthly → `2028-02-29`.

## 10. Analytics (admin only)

| Method | Path | Response summary |
|--------|------|------------------|
| GET | `/api/v1/analytics/overview` | `facilities_total`, `facilities_available`, `facilities_under_maintenance`, `bookings_total`, `bookings_pending`, `bookings_approved`, `issues_total`, `issues_open`, `issues_resolved`, `issues_closed`, `work_orders_total`, `work_orders_overdue`, `avg_response_hours`, `avg_resolution_hours`, `avg_feedback_rating`, `assets_total`, `assets_under_maintenance`, `maintenance_plans_active`, `maintenance_plans_due`, `maintenance_plans_overdue`, `notifications_total`, `notifications_unread`, `notifications_high_priority_unread` |
| GET | `/api/v1/analytics/issues` | `total`, `by_status`, `by_category`, `by_urgency`, `avg_resolution_hours`, `avg_feedback_rating` |
| GET | `/api/v1/analytics/work-orders` | `total`, `by_status`, `by_priority`, `overdue`, `escalated`, `avg_time_spent_minutes` |
| GET | `/api/v1/analytics/facilities` | `by_status`, `by_building`, `bookings_by_status`, `top_facilities` (top 5 by approved bookings: `facility_id`, `facility_name`, `approved_bookings`, `approved_hours`) |
| GET | `/api/v1/analytics/assets` | `total`, `by_type`, `by_status`, `maintenance_due`, `maintenance_overdue` |

Breakdown lists use `{"label": "<status or category>", "count": <int>}` items.
Canonical labels are always returned (with `0` when absent). Averages are
`null` when there is no underlying data.

Definitions:

- `issues_open = issues_total − issues_resolved − issues_closed` (that is,
  `open`, `assigned`, `in_progress` and `blocked`).
- `avg_response_hours` = mean of `work_order.assigned_at − issue.created_at`
  across all work orders.
- `avg_resolution_hours` = mean of `issue.resolved_at − issue.created_at` across
  issues with a resolution timestamp.
- `avg_feedback_rating` = mean rating of issues with feedback.
- `overdue` work orders are active (`assigned`, `in_progress`, `blocked`) with
  `sla_due_at` in the past.
- `escalated` work orders have `escalation_level > 0`.
- `maintenance_due` counts active plans with `next_due_date <= today`;
  `maintenance_overdue` counts active plans with `next_due_date < today`.
- `notifications_total` counts all `notifications` rows;
  `notifications_unread` counts rows with `is_read = false`;
  `notifications_high_priority_unread` counts rows with
  `is_read = false` and `priority in ('high', 'critical')`.

---

## 11. Notifications and reminders (in-app only)

The notification centre is in-app only: no external e-mail, SMS or push
delivery is configured or used.

| Method | Path | Role | Query / Path params | Success | Notes |
|--------|------|------|----------------------|---------|-------|
| GET | `/api/v1/notifications` | Authenticated | Query: `unread_only` (bool), `kind` (one of the kinds below), `priority` (`normal`/`high`/`critical`), `limit` (1–200, default 50) | `200` list | Returns the caller's notifications, newest first. Filters combine with the limit applied after filtering. |
| GET | `/api/v1/notifications/unread-count` | Authenticated | – | `200` | `{"unread": <int>, "high_priority_unread": <int>, "total": <int>}` for the caller. |
| POST | `/api/v1/notifications/read-all` | Authenticated | – | `200` | `{"marked_read": <int>, "unread": <int>}`; marks the caller's unread rows as read. |
| POST | `/api/v1/notifications/{notification_id}/read` | Authenticated | Path: `notification_id` | `200` notification | Marks that notification read (idempotent); the row must belong to the caller, otherwise `404`. |
| POST | `/api/v1/notifications/maintenance-reminders` | Admin | Query: `within_days` (0–30; default from `REMINDER_LOOKAHEAD_DAYS`, clamped to 0–30) | `200` | Runs the reminder sweep (see below). |

Notification kinds: `issue_created`, `issue_status_changed`,
`work_order_assigned`, `work_order_escalated`, `booking_decided`,
`maintenance_due`. Priorities: `normal`, `high`, `critical`.

Notification fields: `id`, `kind`, `title`, `message`, `priority`,
`entity_type`, `entity_id`, `is_read`, `read_at`, `created_at`.
`user_id` and `dedupe_key` are internal and never exposed in API responses.

Event sources (all recipients must be active):

| Event | Kind | Recipient | Priority |
|-------|------|-----------|----------|
| Issue created | `issue_created` | Issue reporter | `normal` |
| Issue status change (open/assigned/in_progress/blocked/resolved/closed) | `issue_status_changed` | Issue reporter | `normal` |
| Work-order assignment | `work_order_assigned` | Assigned technician | `normal` |
| Work-order escalation (overdue) | `work_order_escalated` | Active admins and the active assigned technician | `high` |
| Booking approved or rejected | `booking_decided` | Booking owner | `normal` |
| Maintenance plan due/overdue (sweep) | `maintenance_due` | Active admins and technicians | `high` if overdue, otherwise `normal` |

Reminder sweep: selects active maintenance plans whose asset is not
retired and whose `next_due_date` is `<= today + within_days`. For each such
plan, one notification is created per active admin and technician unless a
notification with the same dedupe key already exists; repeated sweeps for
the same plan and due date create nothing and are reported in
`duplicates_skipped`. The result reports `within_days`, `window_end`,
`plans_scanned`, `notifications_created`, `duplicates_skipped` and
`overdue_plans`.

---

## 12. End-to-end example (PowerShell)

```powershell
$base = "http://127.0.0.1:8000/api/v1"

# Admin login (bootstrap admin from .env)
$login = Invoke-RestMethod "$base/auth/login" -Method Post -ContentType "application/json" `
  -Body (@{ email = "admin@example.com"; password = "change-this-password" } | ConvertTo-Json)
$admin = @{ Authorization = "Bearer $($login.access_token)" }

# Register a member and promote a technician
$member = Invoke-RestMethod "$base/auth/register" -Method Post -ContentType "application/json" `
  -Body (@{ email = "staff@example.com"; password = "StrongPass123"; full_name = "Staff Member" } | ConvertTo-Json)
$tech = Invoke-RestMethod "$base/auth/register" -Method Post -ContentType "application/json" `
  -Body (@{ email = "tech@example.com"; password = "StrongPass123"; full_name = "Field Technician" } | ConvertTo-Json)
Invoke-RestMethod "$base/users/$($tech.user.id)" -Method Patch -Headers $admin -ContentType "application/json" `
  -Body (@{ role = "technician" } | ConvertTo-Json) | Out-Null
$memberHeaders = @{ Authorization = "Bearer $($member.access_token)" }

# Facility and booking
$hall = Invoke-RestMethod "$base/facilities" -Method Post -Headers $admin -ContentType "application/json" `
  -Body (@{ name = "Seminar Hall"; building = "Main Building"; facility_type = "Seminar Hall"; capacity = 120 } | ConvertTo-Json)
$booking = Invoke-RestMethod "$base/bookings" -Method Post -Headers $memberHeaders -ContentType "application/json" `
  -Body (@{ facility_id = $hall.id; purpose = "Guest lecture"; start_time = "2027-01-10T10:00:00+05:30"; end_time = "2027-01-10T12:00:00+05:30" } | ConvertTo-Json)
Invoke-RestMethod "$base/bookings/$($booking.id)/approve" -Method Post -Headers $admin -ContentType "application/json" -Body "{}" | Out-Null

# Complaint -> work order -> technician resolves -> admin closes
$issue = Invoke-RestMethod "$base/issues" -Method Post -Headers $memberHeaders -ContentType "application/json" `
  -Body (@{ facility_id = $hall.id; category = "electrical"; description = "Projector socket has no power"; urgency = "high" } | ConvertTo-Json)
$wo = Invoke-RestMethod "$base/issues/$($issue.id)/assign" -Method Post -Headers $admin -ContentType "application/json" `
  -Body (@{ technician_id = $tech.user.id; priority = "high" } | ConvertTo-Json)
$techLogin = Invoke-RestMethod "$base/auth/login" -Method Post -ContentType "application/json" `
  -Body (@{ email = "tech@example.com"; password = "StrongPass123" } | ConvertTo-Json)
$techHeaders = @{ Authorization = "Bearer $($techLogin.access_token)" }
Invoke-RestMethod "$base/work-orders/$($wo.id)/start" -Method Post -Headers $techHeaders -ContentType "application/json" -Body "{}" | Out-Null
Invoke-RestMethod "$base/work-orders/$($wo.id)/resolve" -Method Post -Headers $techHeaders -ContentType "application/json" `
  -Body (@{ resolution_notes = "Replaced the socket"; time_spent_minutes = 30 } | ConvertTo-Json) | Out-Null
Invoke-RestMethod "$base/work-orders/$($wo.id)/close" -Method Post -Headers $admin -ContentType "application/json" -Body "{}" | Out-Null

# Dashboard
Invoke-RestMethod "$base/analytics/overview" -Headers $admin | ConvertTo-Json -Depth 4
```
