"""SQL queries for Wash'NLearn, written with text() and named parameters."""
from sqlalchemy import text

from models import db

WAITING_LIST = text("""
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
""")


def waiting_list(service_id=None):
    return db.session.execute(WAITING_LIST, {"service_id": service_id}).mappings().all()