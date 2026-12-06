# Concurrency

## Two-terminal test

**With FOR UPDATE:** Terminal 1 selected ticket #3 and locked it. Terminal 2 ran
the same query and waited until Terminal 1 ran COMMIT, then it returned the same
ticket. 

*Terminal 1*
``` 
washnlearn=*# SELECT id FROM tickets WHERE service_id = 1 AND status = 'waiting' ORDER BY created_at, id LIMIT 1 FOR UPDATE;
 id
----
  3
(1 row)

washnlearn=*#
```
*Terminal 2*
```
washnlearn=# BEGIN;
BEGIN
washnlearn=*# SELECT id FROM tickets WHERE service_id = 1 AND status = 'waiting' ORDER BY created_at, id LIMIT 1 FOR UPDATE;
```

**With FOR UPDATE SKIP LOCKED:** Terminal 2 did not wait. It skipped ticket #3
and returned ticket #4.

*Terminal 1*
```
washnlearn=*# SELECT id FROM tickets WHERE service_id = 1 AND status = 'waiting' ORDER BY created_at, id LIMIT 1 FOR UPDATE SKIP LOCKED;
 id
----
  3
(1 row)

washnlearn=*#
```
*Terminal 2*
```
washnlearn=*# SELECT id FROM tickets WHERE service_id = 1 AND status = 'waiting' ORDER BY created_at, id LIMIT 1 FOR UPDATE SKIP LOCKED;
 id
----
  4
(1 row)

washnlearn=*#
```


**Why this matters for call next:** without a lock, both staff read the same
oldest waiting ticket before either one writes, so both start washing it and
the next customer is skipped. SKIP LOCKED gives each staff a different load.

## A race in my own setting

**Race:** A customer taps "Leave the queue" at the same moment staff press
"Start washing the next load" for the same ticket. `leave` reads the status as
waiting, call-next changes it to washing, then `leave` writes `left`. The
load is now marked as left while it is in the machine.

**What protects it:** call-next uses a row lock (FOR UPDATE SKIP LOCKED).
leave locks the row with FOR UPDATE before it checks the status, the same way the API's PATCH does.

**Second race:** two new customers join with the same new email at once. Both
see no customer and both try to insert. The UNIQUE constraint on
`customers.email` rejects the second insert, and `join` catches the
IntegrityError and asks the customer to try again.