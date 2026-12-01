# Wash'NLearn queries

## Part 2: dashboard join

```sql
SELECT t.id,
       c.name AS person,
       s.name AS service,
       t.kilos_estimate,
       t.status,
       t.created_at
FROM tickets t
JOIN customers c ON c.id = t.customer_id
JOIN services s  ON s.id = t.service_id
WHERE t.status IN ('waiting', 'washing', 'called')
  AND (CAST(:service_id AS integer) IS NULL OR t.service_id = :service_id)
ORDER BY t.created_at, t.id
```

- **Requirement:** FR-03.
- **SELECT statements for one dashboard load:** before = 7, after = 4.
- **Row-count check:** the dashboard showed N rows, and `SELECT count(*) FROM tickets WHERE status IN ('waiting', 'washing', 'called')` returned 3.

## Part 3: position in line (window function)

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

- **Requirement:** FR-02.
- **Why a CTE:** `WHERE` runs before window functions, so filtering by ticket id first would leave one row that is always number 1.
- **Why `id` in the ORDER BY:** tickets created in the same transaction share the same `created_at`, so `id` breaks ties.
- **Hand test:** tickets #3 and #5 were both waiting for the same service. #5 showed "You are number 2 of 2 in line". After staff clicked "Start washing the next load" (which started #3), #5 changed to "You're next!". Ticket #4, in a different service, was "You're next!" the whole time.

## Part 4: reports

Queries are in `queries.py`: `DAILY_SUMMARY`, `SERVICES_TODAY`, `OVERDUE_READY`, and the `waiting_long` subquery column in `WAITING_LIST`.

| Query | Requirement | Expected (by hand) | Actual | Match? |
| --- | --- | --- | --- | --- |
| Daily summary, today | FR-06, FR-07 | joined 5, picked up 2, left 1, 40.0% | joined 5, picked up 2, left 1, 40.0% | Yes |
| Today by service | FR-10 | Comforter 2, Wash and fold 2, Dry only 1 | same as expected | Yes |
| Ready for more than 3 days | FR-12 | Wash and fold 1 | Wash and fold 1 | Yes |