# Performance

## Data
200,000 test tickets over 90 days, 50 test customers, in my development
database only.

## Query
```sql
EXPLAIN ANALYZE
SELECT id FROM tickets
WHERE service_id = 2 AND status = 'waiting'
ORDER BY created_at, id;
```

## Before (no index)
```
                                                    QUERY PLAN
------------------------------------------------------------------------------------------------------------------
 Sort  (cost=5212.51..5229.18 rows=6667 width=12) (actual time=42.836..43.185 rows=6755 loops=1)
   Sort Key: created_at, id
   Sort Method: quicksort  Memory: 404kB
   ->  Seq Scan on tickets  (cost=0.00..4789.06 rows=6667 width=12) (actual time=0.084..17.730 rows=6755 loops=1)
         Filter: ((service_id = 2) AND ((status)::text = 'waiting'::text))
         Rows Removed by Filter: 193249
 Planning Time: 5.080 ms
 Execution Time: 45.001 ms
(8 rows)
```
Seq Scan on tickets, Execution Time: 45.001 ms

## Indexes added (migration `78e6eb05d590_add_ticket_indexes.py`)
- ix_tickets_customer_id: joining tickets to customers, because foreign keys are not indexed automatically
- ix_tickets_waiting (service_id, created_at) WHERE status = 'waiting': the waiting line per service and position in line (partial and composite)
- ix_tickets_created_at: the daily summary grouping by date

## After
```
                                                               QUERY PLAN                                               
-----------------------------------------------------------------------------------------------------------------------------------------
 Sort  (cost=2479.80..2496.66 rows=6746 width=12) (actual time=10.407..10.734 rows=6755 loops=1)
   Sort Key: created_at, id
   Sort Method: quicksort  Memory: 404kB
   ->  Bitmap Heap Scan on tickets  (cost=160.57..2050.76 rows=6746 width=12) (actual time=5.377..8.372 rows=6755 loops=1)
         Recheck Cond: ((service_id = 2) AND ((status)::text = 'waiting'::text))
         Heap Blocks: exact=1748
         ->  Bitmap Index Scan on ix_tickets_waiting  (cost=0.00..158.88 rows=6746 width=0) (actual time=5.182..5.216 rows=6755 loops=1)
               Index Cond: (service_id = 2)
 Planning Time: 6.351 ms
 Execution Time: 12.366 ms
(10 rows)
```
Bitmap Index Scan using ix_tickets_waiting, Execution Time: 12.366 ms

## Comparison
Before, PostgreSQL did a Seq Scan: it read all ~200,000 rows and threw away 193,249 of them because they were not waiting for this service. After, it used a Bitmap Index Scan on ix_tickets_waiting to jump straight to the 6,755 waiting rows of this service, read only those rows from the table, and then sorted them. The execution time dropped from 45.001 ms to 12.366 ms, so it was about 32.6 ms faster (roughly 3.6 times). The plan still has a Sort step, because a bitmap scan does not return rows in index order. Indexes cost disk space and make every INSERT and UPDATE slightly slower, so I only added them for queries the app runs.