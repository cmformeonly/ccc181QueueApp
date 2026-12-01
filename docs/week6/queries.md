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