# Wash'NLearn API

Base URL: `http://127.0.0.1:5000/api/v1`

All requests and responses are JSON. Keys are `snake_case`, and times are ISO 8601 strings. Every error has the same shape:

```json
{ "title": "Invalid ticket.", "status": 422, "errors": { "email": "Enter a valid email address." } }
```

`errors` appears only for field-level problems (422).

## Endpoints

| Method and path | Purpose | Success | Errors | Requirement |
| --- | --- | --- | --- | --- |
| `GET /api/v1/services` | List active services | 200 | | FR-01 |
| `GET /api/v1/tickets?status=waiting` | List tickets, filtered and paged | 200 | 400 | FR-03 |
| `POST /api/v1/tickets` | Get a ticket (join the queue) | 201 | 400, 422 | FR-01 |
| `GET /api/v1/tickets/{id}` | One ticket with its position | 200 | 404 | FR-02 |
| `PATCH /api/v1/tickets/{id}` | Change status (ready, picked up, leave) | 200 | 404, 409, 422 | FR-05, FR-06, FR-07 |
| `DELETE /api/v1/tickets/{id}` | Remove a ticket made by mistake | 204 | 404 | FR-14 |
| `POST /api/v1/services/{id}/call-next` | Start washing the next load for a service | 200 | 404, 409 | FR-04 |
| `GET /api/v1/tickets/overdue?days=3` | List loads ready for pickup for more than N days | 200 | 400 | FR-12 |
| `PUT /api/v1/tickets/{id}/weight` | Record the actual weight of a load | 200 | 404, 422 | FR-11 |

Statuses: `waiting`, `washing`, `called` (ready for pickup), `served` (picked up), `left`.

Allowed changes through PATCH: `waiting` to `left`, `washing` to `called`, `called` to `served`. A load moves from `waiting` to `washing` only through call-next, so that change always uses the row lock.

## The ticket object

```json
{
  "id": 57, "status": "waiting", "service_id": 1, "service": "Wash and fold",
  "kilos_estimate": 3, "actual_kilos": null, "position": 4, "in_line": 4,
  "created_at": "2026-12-02T00:15:02+00:00", "called_at": null
}
```

`position` and `in_line` are numbers only while the status is `waiting`, otherwise `null`.

---

### GET /api/v1/services

List the active services, sorted by name.

**200 OK**

```json
{
  "items": [
    { "id": 3, "name": "Comforter / bulky items", "avg_minutes": 120 },
    { "id": 2, "name": "Dry only", "avg_minutes": 45 },
    { "id": 1, "name": "Wash and fold", "avg_minutes": 90 }
  ]
}
```

**405 Method Not Allowed** (for example `POST /api/v1/services`)

```json
{ "title": "Method Not Allowed", "status": 405 }
```

---

### GET /api/v1/tickets

List tickets, oldest first.

**Query parameters**

| Name | Default | Notes |
| --- | --- | --- |
| `status` | `waiting` | One of the five statuses |
| `service_id` | all | Only tickets for this service |
| `limit` | 20 | 1 to 100 |
| `offset` | 0 | For paging |

**200 OK**

```json
{
  "items": [ { "id": 4, "status": "waiting", "service_id": 2, "service": "Dry only", "kilos_estimate": 12, "actual_kilos": null, "position": 1, "in_line": 1, "created_at": "2026-12-01T10:33:30+00:00", "called_at": null } ],
  "total": 1, "limit": 20, "offset": 0
}
```

**400 Bad Request** (`?status=nope`)

```json
{ "title": "Unknown status 'nope'.", "status": 400 }
```

---

### POST /api/v1/tickets

Join the queue.

**Body**

```json
{ "name": "Ana", "email": "ana@school.edu", "service_id": 1, "kilos": 3 }
```

| Field | Rule |
| --- | --- |
| `name` | Text, 1 to 80 characters |
| `email` | Text containing `@`, up to 120 characters |
| `service_id` | Integer of an active service |
| `kilos` | Integer from 1 to 15 |

**201 Created** · `Location: /api/v1/tickets/57`

```json
{ "id": 57, "status": "waiting", "service_id": 1, "service": "Wash and fold", "kilos_estimate": 3, "actual_kilos": null, "position": 4, "in_line": 4, "created_at": "2026-12-02T00:15:02+00:00", "called_at": null }
```

**422 Unprocessable** (valid JSON, bad values)

```json
{ "title": "Invalid ticket.", "status": 422, "errors": { "name": "Required, up to 80 characters.", "email": "Enter a valid email address.", "kilos": "Required integer from 1 to 15.", "service_id": "No such service." } }
```

**400 Bad Request** (body is not a JSON object)

```json
{ "title": "Body must be a JSON object.", "status": 400 }
```

---

### GET /api/v1/tickets/{id}

One ticket, with its position in line.

**200 OK**: the ticket object above.

**404 Not Found** (`/api/v1/tickets/99999`)

```json
{ "title": "Not Found", "status": 404 }
```

---

### PATCH /api/v1/tickets/{id}

Change a ticket's status.

**Body**

```json
{ "status": "left" }
```

**200 OK**: the updated ticket object.

**409 Conflict** (the change is not allowed from the current status)

```json
{ "title": "Cannot go from waiting to served.", "status": 409 }
```

**422 Unprocessable** (missing or unknown status)

```json
{ "title": "Invalid change.", "status": 422, "errors": { "status": "Must be one of ['called', 'left', 'served', 'waiting', 'washing']." } }
```

**404 Not Found** if the ticket does not exist.

---

### DELETE /api/v1/tickets/{id}

Permanently remove a ticket made by mistake. To leave the queue normally, use PATCH with `left`.

**204 No Content**: empty body.

**404 Not Found**: the ticket does not exist, including a second delete of the same id.

---

### POST /api/v1/services/{id}/call-next

Start washing the oldest waiting ticket for a service. Two staff calling at once always get different tickets (`FOR UPDATE SKIP LOCKED`). No body.

**200 OK**: the ticket, now with `"status": "washing"`.

**409 Conflict** (no one is in line)

```json
{ "title": "No one is in line for this service.", "status": 409 }
```

**404 Not Found**: the service does not exist.

---

### GET /api/v1/tickets/overdue

List loads with status `called` for more than `days` days, oldest first.

| Name | Default | Notes |
| --- | --- | --- |
| `days` | 3 | Whole number, 1 or more |
| `limit` | 20 | 1 to 100 |

**200 OK**

```json
{ "items": [], "total": 0, "days": 3, "limit": 20 }
```

**400 Bad Request** (`?days=0`)

```json
{ "title": "days must be a whole number of 1 or more.", "status": 400 }
```

---

### PUT /api/v1/tickets/{id}/weight

Record the weight the staff measured at the counter.

**Body**

```json
{ "actual_kilos": 4.5 }
```

**200 OK**: the ticket, with `"actual_kilos": 4.5`.

**422 Unprocessable** (not a number, zero or negative, or above 99.9)

```json
{ "title": "Invalid weight.", "status": 422, "errors": { "actual_kilos": "Must be above 0 and at most 99.9." } }
```

**404 Not Found**: the ticket does not exist.