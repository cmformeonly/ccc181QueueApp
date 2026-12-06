"""Wash'NLearn REST API (Part 7: reading and errors). Mounted under /api/v1."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation

from flask import Blueprint, abort, current_app, request, url_for
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from werkzeug.exceptions import HTTPException

from models import Customer, Service, Ticket, db
from queries import call_next, queue_position, queue_positions
from validators import valid_email
from sqlalchemy.orm import joinedload

api = Blueprint("api", __name__, url_prefix="/api/v1")


def problem(status, title, errors=None):
    """Every API error has the same shape: {"title": ..., "status": ..., "errors": {...}}."""
    body = {"title": title, "status": status}
    if errors:
        body["errors"] = errors
    return body, status


@api.errorhandler(HTTPException)
def http_error(e):
    return problem(e.code, e.name)


@api.app_errorhandler(404)
@api.app_errorhandler(405)
def routing_error(e):
    # A wrong URL or method never reaches the blueprint, so catch it app-wide
    # and answer in JSON only for API paths. Other pages keep Flask's HTML page.
    if request.path.startswith(api.url_prefix):
        return problem(e.code, e.name)
    return e


@api.errorhandler(Exception)
def server_error(e):
    db.session.rollback()
    current_app.logger.exception(e)
    return problem(500, "Something went wrong.")


def service_json(s):
    return {"id": s.id, "name": s.name, "avg_minutes": s.avg_minutes}


def ticket_json(t, pos=None):
    position, in_line = pos if pos is not None else queue_position(t.id)
    return {
        "id": t.id,
        "status": t.status,
        "service_id": t.service_id,
        "service": t.service.name,
        "kilos_estimate": t.kilos_estimate,
        "actual_kilos": float(t.actual_kilos) if t.actual_kilos is not None else None,
        "position": position,
        "in_line": in_line,
        "created_at": t.created_at.isoformat(),
        "called_at": t.called_at.isoformat() if t.called_at else None,
    }


def tickets_json(tickets):
    """Serialize a list with ONE position query instead of one per ticket."""
    positions = queue_positions([t.id for t in tickets])
    return [ticket_json(t, positions.get(t.id, (None, None))) for t in tickets]


STATUSES = {"waiting", "washing", "called", "served", "left"}


@api.get("/services")
def list_services():
    stmt = db.select(Service).filter_by(active=True).order_by(Service.name)
    return {"items": [service_json(s) for s in db.session.scalars(stmt)]}


@api.get("/tickets")
def list_tickets():
    status = request.args.get("status", "waiting")
    if status not in STATUSES:
        return problem(400, f"Unknown status '{status}'.")
    limit = min(max(request.args.get("limit", 20, type=int), 1), 100)
    offset = max(request.args.get("offset", 0, type=int), 0)
    base = db.select(Ticket).filter_by(status=status)
    service_id = request.args.get("service_id", type=int)
    if service_id:
        base = base.filter_by(service_id=service_id)
    total = db.session.scalar(db.select(func.count()).select_from(base.subquery()))
    items = db.session.scalars(
        base.options(joinedload(Ticket.service))
            .order_by(Ticket.created_at, Ticket.id).limit(limit).offset(offset)).all()
    return {"items": tickets_json(items),
            "total": total, "limit": limit, "offset": offset}


@api.get("/tickets/<int:ticket_id>")
def get_ticket(ticket_id):
    return ticket_json(db.get_or_404(Ticket, ticket_id))


def validate_ticket(data):
    errors = {}
    name = data.get("name")
    if not isinstance(name, str) or not name.strip() or len(name.strip()) > 80:
        errors["name"] = "Required, up to 80 characters."
    email = data.get("email")
    if not isinstance(email, str) or not valid_email(email.strip()):
        errors["email"] = "Enter a valid email address."
    kilos = data.get("kilos")
    if not isinstance(kilos, int) or isinstance(kilos, bool) or not 1 <= kilos <= 15:
        errors["kilos"] = "Required integer from 1 to 15."
    sid = data.get("service_id")
    if not isinstance(sid, int) or isinstance(sid, bool):
        errors["service_id"] = "Required integer."
    else:
        s = db.session.get(Service, sid)
        if s is None or not s.active:
            errors["service_id"] = "No such service."
    return errors


@api.post("/tickets")
def create_ticket():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return problem(400, "Body must be a JSON object.")
    errors = validate_ticket(data)
    if errors:
        return problem(422, "Invalid ticket.", errors)
    email = data["email"].strip().lower()
    customer = db.session.scalar(db.select(Customer).filter_by(email=email))
    if customer is None:
        customer = Customer(name=data["name"].strip(), email=email)
    t = Ticket(customer=customer, service_id=data["service_id"],
               kilos_estimate=data["kilos"])
    db.session.add(t)
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return problem(409, "Could not save the ticket. Please try again.")
    return ticket_json(t), 201, {"Location": url_for("api.get_ticket", ticket_id=t.id)}


# Allowed status changes. waiting -> washing is NOT here: it only happens
# through call-next, so it always goes through the row lock.
NEXT = {"waiting": {"left"},
        "washing": {"called"},
        "called": {"served"}}


@api.patch("/tickets/<int:ticket_id>")
def update_ticket(ticket_id):
    # Lock the row so a customer leaving and staff starting the wash
    # cannot both succeed at the same moment.
    t = db.session.scalar(db.select(Ticket).filter_by(id=ticket_id).with_for_update())
    if t is None:
        abort(404)
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or "status" not in data:
        return problem(422, "Invalid change.", {"status": "Required."})
    new = data["status"]
    if not isinstance(new, str) or new not in STATUSES:
        return problem(422, "Invalid change.",
                       {"status": f"Must be one of {sorted(STATUSES)}."})
    if new not in NEXT.get(t.status, set()):
        return problem(409, f"Cannot go from {t.status} to {new}.")
    t.status = new
    if new == "called":
        t.called_at = func.now()
    db.session.commit()
    return ticket_json(t)


@api.delete("/tickets/<int:ticket_id>")
def delete_ticket(ticket_id):
    db.session.delete(db.get_or_404(Ticket, ticket_id))
    db.session.commit()
    return "", 204


@api.post("/services/<int:service_id>/call-next")
def api_call_next(service_id):
    db.get_or_404(Service, service_id)
    t = call_next(service_id)
    if t is None:
        return problem(409, "No one is in line for this service.")
    return ticket_json(t)


@api.get("/tickets/overdue")
def list_overdue():
    days = request.args.get("days", 3, type=int)
    if days is None or days < 1:
        return problem(400, "days must be a whole number of 1 or more.")
    limit = min(max(request.args.get("limit", 20, type=int), 1), 100)
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    base = db.select(Ticket).filter_by(status="called").where(Ticket.called_at < cutoff)
    total = db.session.scalar(db.select(func.count()).select_from(base.subquery()))
    items = db.session.scalars(
        base.options(joinedload(Ticket.service))
            .order_by(Ticket.called_at, Ticket.id).limit(limit)).all()
    return {"items": tickets_json(items),
            "total": total, "days": days, "limit": limit}


@api.put("/tickets/<int:ticket_id>/weight")
def set_weight(ticket_id):
    t = db.get_or_404(Ticket, ticket_id)
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return problem(400, "Body must be a JSON object.")
    raw = data.get("actual_kilos")
    if isinstance(raw, bool) or not isinstance(raw, (int, float)):
        return problem(422, "Invalid weight.", {"actual_kilos": "Required number."})
    try:
        kilos = Decimal(str(raw)).quantize(Decimal("0.1"))
    except InvalidOperation:
        return problem(422, "Invalid weight.", {"actual_kilos": "Required number."})
    if not Decimal("0") < kilos <= Decimal("99.9"):
        return problem(422, "Invalid weight.",
                       {"actual_kilos": "Must be above 0 and at most 99.9."})
    t.actual_kilos = kilos
    db.session.commit()
    return ticket_json(t)