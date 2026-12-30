# Project Screenshots

Screenshots of the running IFM System captured from the live API at
`http://127.0.0.1:8000` (FastAPI + Uvicorn, SQLite). All images are stored in
[`docs/screenshots/`](screenshots/).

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
