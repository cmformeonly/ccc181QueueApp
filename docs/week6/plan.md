# Wash'NLearn Week 6 plan

## 1a. The questions my app asks

| Question | Who asks | Requirement | Kind of query |
| --- | --- | --- | --- |
| Which loads are in line, being washed, or ready, with the customer's name and service? | Staff (Aling Nena) | FR-03 | JOIN of three tables |
| What number am I, out of how many in line for my service? | Customer (Jomar) | FR-02 | Window function |
| How many loads joined, were picked up, and left each day? | Staff | FR-06, FR-07 | Aggregate with FILTER, in a CTE |
| Which services had tickets today, including services with none? | Staff | FR-10 | LEFT JOIN with GROUP BY |
| Which loads have waited longer than average? | Staff | FR-03 | Scalar subquery |
| Which loads have been ready for pickup for more than 3 days, per service? (Aling Nena's report) | Staff | FR-12 | JOIN with GROUP BY and HAVING |

## 1b. My API endpoints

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

Allowed status changes through PATCH: waiting to left, washing to called, called to served. A load only moves from waiting to washing through call-next, so that change always goes through the row lock.