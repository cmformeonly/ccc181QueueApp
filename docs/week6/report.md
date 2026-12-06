# Wash'NLearn: Week 6 report

## 1. Title details

- **App name:** Wash'NLearn
- **Setting:** A neighborhood laundry shop
- **Name:** James Ralf P. Canonigo
- **Student ID:** 2024-0525
- **Section:** CS3A
- **Date:** 12-02-2026
- **Pull request:** https://github.com/cmformeonly/ccc181QueueApp/pull/6

## 2. Plan

The plan lists the six questions my app asks and the nine API endpoints I built. The full tables are in [plan.md](plan.md), and the API is documented in [../api.md](../api.md).

## 3. Queries

**Dashboard join (FR-03).** One query joins tickets, customers and services.

```sql
SELECT t.id, c.name AS person, s.name AS service, t.kilos_estimate, t.status, t.created_at
FROM tickets t
JOIN customers c ON c.id = t.customer_id
JOIN services s  ON s.id = t.service_id
WHERE t.status IN ('waiting', 'washing', 'called')
  AND (CAST(:service_id AS integer) IS NULL OR t.service_id = :service_id)
ORDER BY t.created_at, t.id
```

![Staff dashboard](screenshots/dashboard.png)

**Position in line (FR-02).** A window function, inside a CTE because `WHERE` runs before window functions.

```sql
WITH line AS (
    SELECT id,
           ROW_NUMBER() OVER (PARTITION BY service_id ORDER BY created_at, id) AS position,
           COUNT(*)     OVER (PARTITION BY service_id)                         AS in_line
    FROM tickets
    WHERE status = 'waiting'
)
SELECT position, in_line FROM line WHERE id = :ticket_id
```

![My place](screenshots/myplace.png)

**Daily summary (FR-06, FR-07).** GROUP BY with FILTER inside a CTE.

```sql
WITH daily AS (
    SELECT (created_at AT TIME ZONE 'Asia/Manila')::date AS day,
           COUNT(*) AS joined,
           COUNT(*) FILTER (WHERE status = 'served') AS picked_up,
           COUNT(*) FILTER (WHERE status = 'left')   AS left_queue
    FROM tickets
    GROUP BY 1
)
SELECT day, joined, picked_up, left_queue,
       ROUND(100.0 * picked_up / joined, 1) AS picked_up_pct
FROM daily
ORDER BY day DESC
LIMIT 7
```

**Today by service (FR-10).** LEFT JOIN with the date condition in `ON`, so services with no tickets still appear.

```sql
SELECT s.name, COUNT(t.id) AS tickets, AVG(t.called_at - t.created_at) AS avg_wait
FROM services s
LEFT JOIN tickets t
       ON t.service_id = s.id
      AND (t.created_at AT TIME ZONE 'Asia/Manila')::date
          = (now() AT TIME ZONE 'Asia/Manila')::date
GROUP BY s.name
ORDER BY tickets DESC, s.name
```

**Waiting long (FR-03).** A scalar subquery column compares each waiting load with the average time to ready.

```sql
(t.status = 'waiting' AND t.created_at < now() - (
    SELECT AVG(called_at - created_at) FROM tickets WHERE called_at IS NOT NULL
)) AS waiting_long
```

**Aling Nena's report (FR-12).** Loads ready for pickup for more than 3 days, per service.

```sql
SELECT s.name, COUNT(*) AS loads, MIN(t.called_at) AS oldest_ready
FROM tickets t
JOIN services s ON s.id = t.service_id
WHERE t.status = 'called' AND t.called_at < now() - INTERVAL '3 days'
GROUP BY s.name
ORDER BY loads DESC, s.name
```

![Reports page](screenshots/reports.png)

## 4. Correctness

I worked out the expected numbers by hand from a small dataset, then compared them with the Reports page.

| Query | Requirement | Expected (by hand) | Actual | Match? |
| --- | --- | --- | --- | --- |
| Daily summary, today | FR-06, FR-07 | joined 5, picked up 2, left 1, 40.0% | joined 5, picked up 2, left 1, 40.0% | Yes |
| Today by service | FR-10 | Comforter 2, Wash and fold 2, Dry only 1 | same as expected | Yes |
| Ready for more than 3 days | FR-12 | Wash and fold 1 | Wash and fold 1 | Yes |

For the position query, tickets #3 and #5 were both waiting for the same service. #5 showed "You are number 2 of 2 in line". After staff started #3, #5 changed to "You're next!". Ticket #4, in a different service, was "You're next!" the whole time.

The SQL and notes for each query are in [queries.md](queries.md).

## 5. Concurrency

If two staff press Start washing at the same moment, both requests can read the same oldest waiting ticket before either one updates it. Both would start washing the same load, and the next customer would be skipped.

`call_next` prevents this by selecting the ticket with `FOR UPDATE SKIP LOCKED`. In the two-terminal test, plain `FOR UPDATE` made the second terminal wait for the first to commit. With `SKIP LOCKED`, the second terminal skipped the locked ticket #3 and returned ticket #4, so each staff member gets a different load. The API's call-next endpoint uses the same function, so it is just as safe.

**Races in my own setting.**
- A customer taps Leave the queue at the same moment staff start washing the same load. In the API, `PATCH` locks the ticket row with `FOR UPDATE` before it checks the status, so only one of the two can succeed. The web leave route also locks the ticket row with FOR UPDATE before checking the status, so a load that already started washing cannot be marked as left.
- Two new customers join with the same new email at once. The UNIQUE constraint on `customers.email` rejects the second insert, and `join` catches the `IntegrityError`.

The full test output is in [concurrency.md](concurrency.md).

## 6. Performance

I added 200,000 test tickets over 90 days to my development database, then measured the waiting-line query with `EXPLAIN ANALYZE`.

| | Plan | Execution time |
| --- | --- | --- |
| Before | Seq Scan on tickets, 193,249 rows removed by the filter | 45.0 ms |
| After | Bitmap Index Scan on `ix_tickets_waiting` | 12.4 ms |

A migration (`78e6eb05d590_add_ticket_indexes.py`) added three indexes: `ix_tickets_customer_id` (foreign keys are not indexed automatically), `ix_tickets_created_at` (for the daily summary), and `ix_tickets_waiting` on `(service_id, created_at) WHERE status = 'waiting'`. That last one is partial, so it only holds waiting rows, and composite, with the equality column first. The query became about 3.6 times faster. The plan still has a Sort step because the query orders by `created_at, id` and the index does not include `id`.

Indexes cost disk space and make every INSERT and UPDATE slightly slower, so I only added them for queries the app runs. I rebuilt the database from my migrations afterwards to remove the test data. The full plans are in [performance.md](performance.md).

## 7. API

Every endpoint is documented in [../api.md](../api.md), with a success and an error example. All errors use one JSON shape: `{"title": ..., "status": ..., "errors": {...}}`.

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

A success response (`POST /api/v1/tickets`, 201 Created):

![A success response](screenshots/api-success.png)

An error response (`PATCH` a waiting ticket to `served`, 409 Conflict):

![An error response](screenshots/api-error.png)

## 8. Tests

The Postman collection has 20 requests, and every test passes.

![Postman run](screenshots/postman-runner.png)

## 9. Reflection

The hardest part this week is Part 2. At first I didn't understand why Part 2 asked me to count the SELECT statements in the terminal. It felt like busywork, and I counted wrong the first time because the log was full of other requests. After I counted the SELECTs for one dashboard load and saw 7 before the join and 4 after, I understood the N+1 problem. My page was running one extra query for every customer on the dashboard, so it would get slower with every ticket. It made me look at what my pages do behind the scenes, not only whether they look right.

I also learned a lot from Postman. My first requests failed because I only typed the path and left out the base URL, so I learned why a `base_url` variable is useful. It was also my first time writing tests for an API, and I understood the difference between 422 and 409 only after I saw both errors come back from my own requests.

One thing I would change in my API before the Flutter app uses it is the field names. `POST /tickets` takes `kilos`, but the ticket it returns calls the same value `kilos_estimate`. That is easy to get wrong in client code, so I would use `kilos_estimate` in both places, and update `docs/api.md` and the Postman collection to match.

I also have not finished FR-11, recording the actual weight of a load. The API can do it through `PUT /api/v1/tickets/{id}/weight`, and the `actual_kilos` column is in the database, but the staff dashboard has no field for entering it, so staff can only set it through Postman. Before my Flutter app starts, I plan to add a weight field to the staff dashboard that uses the same validation as the API (above 0 and at most 99.9), and to show `actual_kilos` next to the estimate on the ticket.

## 10. Declaration

**AI Use Declaration**

I used Claude Sonnet 5.5 (Anthropic) in preparing this work. It was used for:

1. Explaining concepts such as joins, window functions, `FOR UPDATE SKIP LOCKED`, indexes, HTTP status codes, and how to use Postman.
2. Helping me read error messages and fix problems with Docker, psql, and Postman.
3. Brainstorming, proof-reading, and help with the proper punctuation and grammar.

I ran and tested all of the code myself, checked the query results by hand against my own data, and wrote down the numbers in my report from my own runs.
