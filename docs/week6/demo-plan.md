# Wash'NLearn demo plan (7 minutes)

| Time | Part | What I will show |
| --- | --- | --- |
| 1 min | **Problem** | Wash'NLearn is a queue for a neighborhood laundry shop. Jomar keeps going back to ask if his laundry is ready. Aling Nena loses track of whose bag is whose. MVP: get a ticket, see my place, and staff move each load through washing, ready and picked up. |
| 2 min | **User flow** | On a phone-width screen: join the queue, open My place ("You are number 2 of 2 in line"). Then as staff: Start washing the next load, Mark ready, Picked up. |
| 1 min | **Data** | The ERD (customers, services, tickets), one ticket row in psql, then the Reports page with the 3-day unclaimed-loads report. |
| 2 min | **API** | Run the Postman collection with every test passing. Then send one request that must fail: `PATCH` a waiting ticket to `served` and get a 409. |
| 1 min | **Code** | `call_next` in `queries.py`: `FOR UPDATE SKIP LOCKED`, explained in my own words. |

## Failure plan

- Start Docker Desktop and run `docker compose up -d` before my turn, and check `docker compose ps` says healthy.
- Start Flask, and join the queue 3 or 4 times across two services. Take one load through Start washing and Mark ready, so the dashboard and Reports have data.
- Remove `SQLALCHEMY_ECHO=1` from `.env` so the terminal is quiet.
- Keep screenshots of the dashboard, My place, Reports and the passing Postman run ready in case the network or Docker fails.
- Have the GitHub issue, branch and pull request open in tabs.

## Answers I have practised

### Data: Why these tables and keys? What happens on delete?

Each real-world thing has its own table: `customers`, `services` and `tickets`. A customer has many tickets and a service has many tickets, so `tickets` holds `customer_id` and `service_id`. A customer's name and email are stored once, in `customers`, and tickets only hold the key.

Both foreign keys are `ON DELETE RESTRICT`. The database refuses to delete a customer or a service that still has tickets, because old tickets are history that the reports need. So staff switch a service off with `active = false` instead of deleting it. When a customer leaves the queue, the ticket gets the status `left` and stays in the table. Only a ticket made by mistake is really deleted.

If asked why not CASCADE: deleting a service would silently erase its whole ticket history.

### Queries: Walk me through this join

The staff dashboard needs the ticket, the customer's name and the service's name. A join combines the three tables in one query.

- `FROM tickets t` starts with tickets.
- `JOIN customers c ON c.id = t.customer_id` attaches each ticket's customer.
- `JOIN services s ON s.id = t.service_id` attaches its service.
- `WHERE t.status IN ('waiting', 'washing', 'called')` keeps only active loads.
- `ORDER BY t.created_at, t.id` puts the oldest first, and `id` breaks ties.

Before the join, the page loaded the tickets and then asked for each customer separately, so 3 tickets caused 7 SELECTs. This is the N+1 problem. After the join, the queue is one query, and the page went from 7 SELECTs to 4. The service filter is a bound parameter (`:service_id`), not an f-string, so input can never become SQL.

### Queries: Where is your index used?

`ix_tickets_waiting` is on `(service_id, created_at)` and only covers rows where `status = 'waiting'`.

- It is **partial**: it only holds waiting rows, which are a small part of the table, so it stays small.
- It is **composite**, with `service_id` first: the query filters on one service, then orders by time.

With 200,000 test tickets, `EXPLAIN ANALYZE` showed a Seq Scan taking 45.0 ms before the index, and a Bitmap Index Scan on `ix_tickets_waiting` taking 12.4 ms after, about 3.6 times faster. The plan still has a Sort step, because the query orders by `created_at, id` and the index doesn't include `id`.

I didn't index every column, because every index uses disk space and slows down each INSERT and UPDATE.

### Concurrency: What if two staff press Call next at the same moment?

That is a race condition. Both requests could read "the oldest waiting ticket" before either one updates it, so both would start washing the same load and the next customer would be skipped.

`call_next` selects the oldest waiting ticket with `FOR UPDATE SKIP LOCKED`. `FOR UPDATE` locks the row it picked, and `SKIP LOCKED` makes a second request skip the locked row and take the next one. `commit()` releases the lock. In my two-terminal test, with plain `FOR UPDATE` the second terminal waited, and with `SKIP LOCKED` it skipped ticket #3 and returned ticket #4. The API's call-next endpoint uses the same function, so it is just as safe.

### API design: Why this status code? Why PATCH and not PUT?

- **400:** the request can't be read at all, such as a body that isn't JSON.
- **422:** it is valid JSON, but the values are wrong, such as `kilos: 99`.
- **409:** the request is valid but clashes with the ticket's current state, such as serving a ticket that is still waiting.
- **404:** the ticket doesn't exist.

PATCH changes some fields, and PUT replaces a whole resource. A status change sends only `{"status": "left"}`, so PATCH fits. I use PUT only for `/tickets/{id}/weight`, where one value is replaced and sending it twice has the same effect.

In the demo, my 409 request (`PATCH` a waiting ticket to `served`) is valid, but the rule says a load must be washing and ready before it can be picked up. That rule lives in the server's `NEXT` dictionary, so every client gets it.

### Validation: What stops bad data if someone skips your form?

There are three layers, and the form is only the first.

1. **The form** helps honest users.
2. **Flask and the API** check every field on the server. Postman can send anything, so the server must check, and bad values get a 422 with an error for each field.
3. **The database** is the last defence, with NOT NULL, UNIQUE, FOREIGN KEY and CHECK constraints.

For example, sending `kilos: 99` to the API gives a 422. If a bug let it through, the CHECK `ck_tickets_kilos_estimate` would still reject it. Even a direct insert of `Test@Example.com` fails, because of the lowercase-email CHECK.

### Process: Show the issue, branch and pull request

I didn't work on `main`. I made the issue "Week 6: queries, reports and REST API", worked on the branch `feature/week6-api`, and opened a pull request that merges it into `main` and closes the issue. (Show the three GitHub tabs.)