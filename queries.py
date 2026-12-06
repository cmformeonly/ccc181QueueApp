"""SQL queries for Wash'NLearn, written with text() and named parameters."""
from sqlalchemy import bindparam, func, text

from models import Ticket, db

WAITING_LIST = text("""
    SELECT t.id,
           c.name AS person,
           s.name AS service,
           t.kilos_estimate,
           t.status,
           t.created_at,
           (t.status = 'waiting' AND t.created_at < now() - (
               SELECT AVG(called_at - created_at)
               FROM tickets
               WHERE called_at IS NOT NULL
           )) AS waiting_long
    FROM tickets t
    JOIN customers c ON c.id = t.customer_id
    JOIN services s  ON s.id = t.service_id
    WHERE t.status IN ('waiting', 'washing', 'called')
      AND (CAST(:service_id AS integer) IS NULL OR t.service_id = :service_id)
    ORDER BY t.created_at, t.id
""")


def waiting_list(service_id=None):
    return db.session.execute(WAITING_LIST, {"service_id": service_id}).mappings().all()
    

POSITION = text("""
    WITH line AS (
        SELECT id,
               ROW_NUMBER() OVER (PARTITION BY service_id ORDER BY created_at, id) AS position,
               COUNT(*)     OVER (PARTITION BY service_id)                         AS in_line
        FROM tickets
        WHERE status = 'waiting'
    )
    SELECT position, in_line FROM line WHERE id = :ticket_id
""")


def queue_position(ticket_id):
    """Return (position, in_line) for a waiting ticket, or (None, None) if it is not waiting."""
    row = db.session.execute(POSITION, {"ticket_id": ticket_id}).first()
    return (row.position, row.in_line) if row else (None, None)


POSITIONS = text("""
    WITH line AS (
        SELECT id,
               ROW_NUMBER() OVER (PARTITION BY service_id ORDER BY created_at, id) AS position,
               COUNT(*)     OVER (PARTITION BY service_id)                         AS in_line
        FROM tickets
        WHERE status = 'waiting'
    )
    SELECT id, position, in_line FROM line WHERE id IN :ids
""").bindparams(bindparam("ids", expanding=True))


def queue_positions(ticket_ids):
    """{ticket_id: (position, in_line)} for many tickets in ONE query.
    Tickets that are not waiting are missing from the dict."""
    ids = list(ticket_ids)
    if not ids:
        return {}
    rows = db.session.execute(POSITIONS, {"ids": ids}).all()
    return {r.id: (r.position, r.in_line) for r in rows}


DAILY_SUMMARY = text("""
    WITH daily AS (
        SELECT (created_at AT TIME ZONE 'Asia/Manila')::date AS day,
               COUNT(*)                                   AS joined,
               COUNT(*) FILTER (WHERE status = 'served')  AS picked_up,
               COUNT(*) FILTER (WHERE status = 'left')    AS left_queue
        FROM tickets
        GROUP BY 1
    )
    SELECT day, joined, picked_up, left_queue,
           ROUND(100.0 * picked_up / joined, 1) AS picked_up_pct
    FROM daily
    ORDER BY day DESC
    LIMIT 7
""")


SERVICES_TODAY = text("""
    SELECT s.name,
           COUNT(t.id) AS tickets,
           AVG(t.called_at - t.created_at) AS avg_wait
    FROM services s
    LEFT JOIN tickets t
           ON t.service_id = s.id
          AND (t.created_at AT TIME ZONE 'Asia/Manila')::date
              = (now() AT TIME ZONE 'Asia/Manila')::date
    GROUP BY s.name
    ORDER BY tickets DESC, s.name
""")


OVERDUE_READY = text("""
    SELECT s.name,
           COUNT(*)           AS loads,
           MIN(t.called_at)   AS oldest_ready
    FROM tickets t
    JOIN services s ON s.id = t.service_id
    WHERE t.status = 'called'
      AND t.called_at < now() - INTERVAL '3 days'
    GROUP BY s.name
    ORDER BY loads DESC, s.name
""")


def daily_summary():
    return db.session.execute(DAILY_SUMMARY).mappings().all()


def services_today():
    return db.session.execute(SERVICES_TODAY).mappings().all()


def overdue_ready():
    return db.session.execute(OVERDUE_READY).mappings().all()


def call_next(service_id):
    """Start washing the oldest waiting load for a service.
    Two staff can never get the same one."""
    stmt = (db.select(Ticket)
            .filter_by(service_id=service_id, status="waiting")
            .order_by(Ticket.created_at, Ticket.id)
            .limit(1)
            .with_for_update(skip_locked=True))
    t = db.session.scalars(stmt).first()
    if t is None:
        return None
    t.status = "washing"
    db.session.commit() 
    return t