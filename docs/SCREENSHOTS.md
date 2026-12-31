# Project Screenshots

Screenshots of the running IFM System captured from the live API at
`http://127.0.0.1:8000` (FastAPI + Uvicorn, SQLite) for Figures 1–8, and at
`http://127.0.0.1:8010` for the Service 5 and Service 6 features in Figures
9–14. All images are stored in [`docs/screenshots/`](screenshots/).

## 1. Swagger UI overview

![Swagger UI overview](screenshots/01-swagger-overview.png)

The auto-generated OpenAPI documentation at `/docs`: service title, version,
description and the **Authorize** button used to supply a JWT bearer token.

## 2. Authentication, users and audit endpoints

![Auth endpoints](screenshots/02-auth-endpoints.png)

The `auth`, `users` and `audit` groups: public `register` and `login`, the
protected `auth/me` endpoint, and administrator-only user and audit endpoints.
The padlock icons show which operations require a bearer token.

## 3. Facility and booking endpoints

![Facility and booking endpoints](screenshots/03-facilities-bookings.png)

The Facility & Booking service: facility catalogue management and the booking
lifecycle (`create`, `list`, `get`, `approve`, `reject`, `cancel`).

## 4. Issue, work-order and SLA endpoints

![Issue and work-order endpoints](screenshots/04-issues-work-orders.png)

The Issue & Work Order service: complaint registration and history, assignment
to a technician, SLA escalation (`escalate-overdue`) and feedback.

## 5. Authenticated request with a JWT

![Authenticated /auth/me request](screenshots/05-authenticated-request.png)

Executing `GET /api/v1/auth/me` from Swagger UI after logging in as the demo
user. The response is `200 OK` with the user profile (`role: member`,
`is_active: true`). The bearer token in the `curl` preview is redacted.

## 6. Health check

![Health check](screenshots/06-health-check.png)

`GET /health` returns `{"status":"ok"}` with HTTP 200.

## 7. Authorisation enforced without a token

![Unauthenticated request rejected](screenshots/07-unauthenticated-401.png)

Requesting the admin-only `GET /api/v1/users` without a bearer token is
rejected with `{"detail":"Not authenticated"}` (HTTP 401).

## 8. ReDoc API reference

![ReDoc overview](screenshots/08-redoc-overview.png)

The alternative `/redoc` view, with the navigation sidebar listing every
service group: `meta`, `auth`, `users`, `audit`, `facilities`, `bookings`,
`issues`, `work-orders`, `assets`, `maintenance` and `analytics`.

## 9. Notifications inbox — live `GET /api/v1/notifications` response

![Notifications inbox live response](screenshots/09-notifications-inbox-response.png)

Executed from Swagger UI as the member who reported the seeded issue. The
`200 OK` response lists the `issue_created` acknowledgement, a
`booking_approved` / `booking_rejected` notification for each booking decision
and an `issue_status_changed` notification for every issue status change
(assigned, in progress, resolved, closed). Each item carries its `kind`,
`priority`, linked `entity_type`/`entity_id`, `is_read` and timestamps.

## 10. Notifications API — ReDoc

![ReDoc notifications section](screenshots/10-redoc-notifications.png)

The `notifications` group in the ReDoc reference: `GET /notifications`,
`GET /notifications/unread-count`, `POST /notifications/read-all`,
`POST /notifications/{notification_id}/read` and the admin-only
`POST /notifications/maintenance-reminders`.

## 11. Analytics overview — notification KPIs (`200 OK`)

![Analytics overview with notification KPIs](screenshots/11-analytics-overview-notification-kpis.png)

Live `GET /api/v1/analytics/overview` response for the administrator. All
pre-existing fields are unchanged and the end of the payload now includes
`notifications_total`, `notifications_unread` and
`notifications_high_priority_unread`.

## 12. Unread count — `GET /api/v1/notifications/unread-count`

![Unread count live response](screenshots/12-unread-count-response.png)

Unread summary for the administrator: `unread: 2`, `high_priority_unread: 1`
(the overdue maintenance reminder) and `total: 2`.

## 13. Idempotent maintenance reminder sweep

![Idempotent maintenance reminder sweep](screenshots/13-maintenance-reminders-idempotent.png)

A repeated `POST /api/v1/notifications/maintenance-reminders?within_days=3`
reports `notifications_created: 0` and `duplicates_skipped: 4`: the first
sweep created one notification per due/overdue plan for the active
administrator and technician (4 rows), and the dedupe key prevents duplicates
on re-runs.

## 14. Final verification gates

![Final verification gates](screenshots/14-verification-gates.png)

Output of the final verification run: `pytest` 102 passed (one pre-existing
third-party warning), `ruff check .` clean and `black --check src tests` clean
(48 files unchanged). The terminal view is rendered from the captured command
output of the final run.

---

### Reproducing the screenshots

```powershell
cd student-performance
.\venv\Scripts\Activate.ps1
.\venv\Scripts\python.exe -m uvicorn src.main:app --reload
```

- Open <http://127.0.0.1:8000/docs> for Swagger UI (Figures 1–5).
- Open <http://127.0.0.1:8000/health> for the health check (Figure 6).
- Open <http://127.0.0.1:8000/api/v1/users> without a token (Figure 7).
- Open <http://127.0.0.1:8000/redoc> for ReDoc (Figure 8).
- For Figures 9–13, start Uvicorn with a temporary database, log in as the
  bootstrapped administrator, register a member and a technician (promoted to
  `technician`), seed a facility, assets, maintenance plans and bookings,
  create and assign an issue, run its work-order lifecycle, call the reminder
  sweep twice, then authorise Swagger UI and execute the notification and
  analytics endpoints. The golden-path requests are documented in
  [`API.md`](API.md).
