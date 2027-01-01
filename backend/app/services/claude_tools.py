"""Tools Claude can use through the Yes Print CRM 360 connector (always acting as the Boss)."""
from __future__ import annotations

import re
from datetime import date
from typing import Any

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Department, User
from app.models.enums import UserRole
from app.schemas.task import TaskCreate
from app.services import tasks as task_svc
from app.services.activity import log_activity
from app.services.errors import ServiceError
from app.services.notifications import task_link


class ToolError(Exception):
    """A problem Claude should read and fix (or ask the boss about)."""


PRIORITIES = ["low", "medium", "high", "critical"]
STATUSES = ["not_started", "in_progress", "on_hold", "under_review", "revision_required", "completed", "cancelled"]

TOOLS: list[dict[str, Any]] = [
    {
        "name": "list_team",
        "title": "List team members",
        "description": (
            "List the active Yes Print CRM 360 employees (id, name, username, designation, department) "
            "and today's date in India. Call this first to match names the boss mentions."
        ),
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
        "annotations": {"readOnlyHint": True, "openWorldHint": False},
    },
    {
        "name": "list_departments",
        "title": "List departments",
        "description": "List the departments in Yes Print CRM 360.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
        "annotations": {"readOnlyHint": True, "openWorldHint": False},
    },
    {
        "name": "find_tasks",
        "title": "Find tasks",
        "description": (
            "Search existing tasks, e.g. to avoid creating a duplicate or to answer what someone is working on. "
            "Returns up to 20 tasks, most recently updated first."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Words in the title/description, or a task code like TASK-0012"},
                "assignee": {"type": "string", "description": "Employee name or username"},
                "status": {"type": "string", "enum": STATUSES},
                "overdue_only": {"type": "boolean"},
                "limit": {"type": "integer", "minimum": 1, "maximum": 20, "default": 10},
            },
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": True, "openWorldHint": False},
    },
    {
        "name": "lead_report",
        "title": "Daily lead report",
        "description": (
            "Read the daily lead reports: leads, amount spent and cost per lead (CPL), per day, per platform "
            "(Meta, Google, Website) and per business (Yes Print, YCE Network, Yes To Pharma). Also shows which days "
            "were submitted late or are missing. Dates are India time; a day's report covers that full day. Read-only."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "start": {"type": "string", "description": "YYYY-MM-DD (default: 6 days before end)"},
                "end": {"type": "string", "description": "YYYY-MM-DD (default: yesterday)"},
            },
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": True, "openWorldHint": False},
    },
    {
        "name": "find_orders",
        "title": "Find sales orders",
        "description": (
            "Look up Yes Print sales orders: where an order is, who has it, how long it has been in its stage and "
            "whether it is delayed. Search by order code (SO-0012), customer, phone, product or city. "
            "Use delayed_only to answer 'which orders are stuck'. Read-only."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Order code, customer name, phone, product or city"},
                "stage": {"type": "string", "enum": ["sales", "management", "design", "designing", "sales_review", "plate",
                                                     "production", "packaging", "dispatch", "completed", "cancelled"]},
                "delayed_only": {"type": "boolean"},
                "limit": {"type": "integer", "minimum": 1, "maximum": 20, "default": 10},
            },
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": True, "openWorldHint": False},
    },
    {
        "name": "create_task",
        "title": "Create a task",
        "description": (
            "Create a task in Yes Print CRM 360 and assign it. The assignees are notified immediately on their phones. "
            "Dates must be YYYY-MM-DD (India time); convert words like 'Friday' or 'end of month' yourself. "
            "If a name matches nobody or more than one person, ask the boss instead of guessing. "
            "Write a clear, measurable expected_result when the boss gives a target."
        ),
        "inputSchema": {
            "type": "object",
            "required": ["title", "assignees"],
            "properties": {
                "title": {"type": "string", "minLength": 3, "maxLength": 200},
                "assignees": {
                    "type": "array", "minItems": 1, "maxItems": 10,
                    "items": {"type": "string"},
                    "description": "Employee names or usernames, e.g. ['Hitesh'] or ['aditi1', 'Satish']. "
                                   "Use 'me' for a task for the Boss himself.",
                },
                "priority": {"type": "string", "enum": PRIORITIES, "default": "medium"},
                "due_date": {"type": "string", "description": "YYYY-MM-DD"},
                "start_date": {"type": "string", "description": "YYYY-MM-DD"},
                "description": {"type": "string", "maxLength": 20000},
                "expected_result": {"type": "string", "maxLength": 20000},
                "instructions": {"type": "string", "maxLength": 20000},
                "notes": {"type": "string", "maxLength": 20000},
                "department": {"type": "string", "description": "Department name (optional)"},
                "milestones": {
                    "type": "array", "maxItems": 30,
                    "items": {
                        "type": "object",
                        "required": ["title"],
                        "properties": {
                            "title": {"type": "string", "maxLength": 200},
                            "assignee": {"type": "string", "description": "Must be one of the task's assignees"},
                            "target_date": {"type": "string", "description": "YYYY-MM-DD"},
                        },
                        "additionalProperties": False,
                    },
                },
            },
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": False, "openWorldHint": False},
    },
    # v2.70: Roles & responsibilities through Claude
    {
        "name": "get_responsibilities",
        "title": "Show roles & responsibilities",
        "description": (
            "Show employees' roles & responsibilities and whether each has clicked 'I have read and understood'. "
            "With no people: everyone's status (not set / not confirmed / confirmed). With people: their full text."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "people": {"type": "array", "maxItems": 20, "items": {"type": "string"},
                           "description": "Employee names or usernames (optional)"},
            },
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": True, "openWorldHint": False},
    },
    {
        "name": "set_responsibilities",
        "title": "Set roles & responsibilities",
        "description": (
            "Write or add to employees' roles & responsibilities. ONLY Himanshu (the Boss) may do this: use it only if, "
            "in this conversation, the user started by saying he is Himanshu, and pass speaker='Himanshu'. If he did "
            "not, do not call this tool; tell the user that Himanshu must say 'I am Himanshu' first. "
            "Write the text in English: one point per line, a line starting with '#' is a heading (e.g. '# Daily'). "
            "BEFORE calling, show the boss the exact text for each person and get his OK. "
            "mode 'replace' = the text becomes the whole list; mode 'add' = the lines are added to the end of what is "
            "already set. Each save is a new version; the employee is notified and must confirm again."
        ),
        "inputSchema": {
            "type": "object",
            "required": ["speaker", "entries"],
            "properties": {
                "speaker": {"type": "string", "description": "Must be 'Himanshu' (he said 'I am Himanshu' in this chat)"},
                "entries": {
                    "type": "array", "minItems": 1, "maxItems": 20,
                    "items": {
                        "type": "object",
                        "required": ["people", "mode", "text"],
                        "properties": {
                            "people": {"type": "array", "minItems": 1, "maxItems": 20, "items": {"type": "string"},
                                       "description": "Employee names or usernames who get this same text"},
                            "mode": {"type": "string", "enum": ["replace", "add"]},
                            "text": {"type": "string", "minLength": 3, "maxLength": 20000},
                        },
                        "additionalProperties": False,
                    },
                },
            },
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": False, "openWorldHint": False},
    },
]


# ----------------------------------------------------------------------------- helpers

def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", s.lower())


def _team(db: Session) -> list[User]:
    return list(
        db.scalars(
            select(User)
            .where(User.role == UserRole.EMPLOYEE.value, User.is_active.is_(True), User.deleted_at.is_(None))
            .order_by(User.full_name)
        )
    )


def resolve_person(team: list[User], name: str) -> User:
    """Match a spoken/typed name to exactly one employee, or explain the problem."""
    key = _norm(name)
    if not key:
        raise ToolError("An assignee name is empty.")
    tiers = [
        [u for u in team if _norm(u.username) == key],
        [u for u in team if _norm(u.full_name) == key],
        [u for u in team if _norm(u.full_name.split()[0]) == key],
        [u for u in team if key in _norm(u.full_name) or key in _norm(u.username)],
    ]
    for hits in tiers:
        if len(hits) == 1:
            return hits[0]
        if len(hits) > 1:
            options = ", ".join(f"{u.full_name} (@{u.username})" for u in hits)
            raise ToolError(f"'{name}' matches more than one person: {options}. Ask the boss which one.")
    options = ", ".join(f"{u.full_name} (@{u.username})" for u in team)
    raise ToolError(f"No active employee matches '{name}'. Team: {options}.")


def _date(value: str | None, field: str) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(value.strip())
    except ValueError as e:
        raise ToolError(f"{field} must be YYYY-MM-DD, got '{value}'.") from e


def _person(u: User) -> dict:
    return {
        "id": u.id,
        "name": u.full_name,
        "username": u.username,
        "designation": u.designation,
        "department": u.department.name if u.department else None,
    }


def _task_summary(t, base: str, on: date) -> dict:
    progress, _, _ = task_svc.compute_progress(t)
    return {
        "code": t.task_code,
        "title": t.title,
        "status": t.status,
        "priority": t.priority,
        "progress_percent": progress,
        "due_date": t.due_date.isoformat() if t.due_date else None,
        "overdue": task_svc.is_overdue(t, on),
        "assignees": [a.user.full_name for a in t.assignees if a.removed_at is None],
        "link": base + task_link(t.id, for_admin=True),
    }


# ----------------------------------------------------------------------------- dispatcher

def call(db: Session, boss: User, name: str, args: dict, *, base: str, ip: str | None) -> dict:
    if not isinstance(args, dict):
        raise ToolError("Arguments must be an object.")

    if name == "list_team":
        return {"today": task_svc.today().isoformat(), "timezone": "Asia/Kolkata", "team": [_person(u) for u in _team(db)]}

    if name == "list_departments":
        rows = db.scalars(select(Department).order_by(Department.name)).all()
        return {"departments": [{"id": d.id, "name": d.name, "code": d.code} for d in rows]}

    if name == "find_tasks":
        f = task_svc.TaskFilters()
        f.q = (args.get("query") or "").strip() or None
        if args.get("assignee"):
            f.assignee_id = resolve_person(_team(db), str(args["assignee"])).id
        if args.get("status"):
            if args["status"] not in STATUSES:
                raise ToolError(f"status must be one of {', '.join(STATUSES)}")
            f.statuses = [args["status"]]
        if args.get("overdue_only"):
            f.overdue = True
        limit = max(1, min(int(args.get("limit") or 10), 20))
        rows, total, on = task_svc.list_tasks(db, boss, f, page_size=limit)
        return {"today": on.isoformat(), "total_matching": total, "tasks": [_task_summary(t, base, on) for t in rows]}

    if name == "lead_report":
        from datetime import date as _day, timedelta as _td

        from app.services import lead_reports as lr

        try:
            end = _day.fromisoformat(args["end"]) if args.get("end") else lr.today() - _td(days=1)
            start = _day.fromisoformat(args["start"]) if args.get("start") else end - _td(days=6)
        except ValueError as e:
            raise ToolError("Dates must be YYYY-MM-DD.") from e
        h = lr.history(db, boss, start, end)
        money = lambda v: None if v is None else float(v)  # noqa: E731
        return {
            "today": lr.today().isoformat(), "start": start.isoformat(), "end": end.isoformat(),
            "totals": {"leads": h["totals"]["leads"], "spent_inr": money(h["totals"]["spend"]), "cpl_inr": money(h["totals"]["cpl"])},
            "by_platform": [{"platform": p["label"], "leads": p["leads"], "spent_inr": money(p["spend"]), "cpl_inr": money(p["cpl"])} for p in h["by_platform"]],
            "by_business": [{"business": b["label"], "leads": b["leads"], "spent_inr": money(b["spend"]), "cpl_inr": money(b["cpl"])} for b in h["by_business"]],
            "days": [{"date": d["report_date"].isoformat(), "period": d["period_label"], "status": d["status_label"],
                      "leads": d["leads"], "spent_inr": money(d["spend"]), "cpl_inr": money(d["cpl"]),
                      # v2.112.1: when it was submitted (India time) and by whom
                      "due_at": _ist(d.get("due_at")), "submitted_by": d.get("submitted_by"),
                      "submitted_at": _ist(d.get("submitted_at")), "late_by_minutes": d.get("late_minutes") or None,
                      "last_changed_by": d.get("updated_by"), "last_changed_at": _ist(d.get("updated_at"))}
                     for d in h["days"]],
            "missing_days": h["missing_days"], "late_days": h["late_days"],
            "link": f"{base}/admin/lead-reports",
        }

    if name == "find_orders":
        return _find_orders(db, boss, args, base)

    if name == "create_task":
        team = _team(db)
        names = args.get("assignees")
        if not isinstance(names, list) or not names:
            raise ToolError("assignees must list at least one employee.")
        people = []
        for n in names:
            # "me" / "myself" / the Boss's own name → the Boss's own task
            if _norm(str(n)) in {"me", "myself", "boss", "mujhe", _norm(boss.full_name), _norm(boss.username),
                                 _norm(boss.full_name.split()[0])}:
                if boss not in people:
                    people.append(boss)
                continue
            u = resolve_person(team, str(n))
            if u not in people:
                people.append(u)

        dept_id = None
        if args.get("department"):
            deps = db.scalars(select(Department)).all()
            key = _norm(str(args["department"]))
            hit = [d for d in deps if _norm(d.name) == key or _norm(d.code) == key]
            if len(hit) != 1:
                raise ToolError(f"Unknown department '{args['department']}'. Departments: {', '.join(d.name for d in deps)}.")
            dept_id = hit[0].id

        milestones = []
        for m in args.get("milestones") or []:
            if not isinstance(m, dict) or not str(m.get("title") or "").strip():
                raise ToolError("Each milestone needs a title.")
            who = str(m.get("assignee") or "")
            ms_user = (boss if _norm(who) in {"me", "myself", "boss"} and boss in people
                       else resolve_person(people, who) if who else None)
            milestones.append({
                "title": str(m["title"]).strip(),
                "assignee_id": ms_user.id if ms_user else None,
                "target_date": _date(m.get("target_date"), "milestone target_date"),
            })

        priority = str(args.get("priority") or "medium").lower()
        if priority not in PRIORITIES:
            raise ToolError(f"priority must be one of {', '.join(PRIORITIES)}")
        try:
            data = TaskCreate(
                title=str(args.get("title") or ""),
                assignee_ids=[u.id for u in people],
                department_id=dept_id,
                priority=priority,
                start_date=_date(args.get("start_date"), "start_date"),
                due_date=_date(args.get("due_date"), "due_date"),
                description=args.get("description"),
                expected_result=args.get("expected_result"),
                instructions=args.get("instructions"),
                additional_notes=args.get("notes"),
                milestones=milestones,
            )
        except ValidationError as e:
            msgs = "; ".join(f"{'.'.join(str(p) for p in err['loc'])}: {err['msg']}" for err in e.errors())
            raise ToolError(f"Task details are not valid: {msgs}") from e
        if data.due_date and data.due_date < task_svc.today():
            raise ToolError(f"due_date {data.due_date} is in the past (today is {task_svc.today()}). Check with the boss.")

        try:
            task = task_svc.create_task(db, boss, data, ip=ip)
        except ServiceError as e:
            raise ToolError(str(e)) from e
        log_activity(
            db, actor_id=boss.id, action="claude.task_created", entity_type="task",
            entity_id=task.id, task_id=task.id, details={"via": "Claude", "code": task.task_code}, ip_address=ip,
        )
        db.flush()
        return {
            "created": True,
            "code": task.task_code,
            "title": task.title,
            "assigned_to": [u.full_name for u in people],
            "priority": priority,
            "due_date": data.due_date.isoformat() if data.due_date else None,
            "milestones": len(milestones),
            "link": base + task_link(task.id, for_admin=True),
            "note": "Assignees have been notified.",
        }

    if name in ("get_responsibilities", "set_responsibilities"):
        return _responsibilities(db, boss, name, args, base=base, ip=ip)

    raise ToolError(f"Unknown tool '{name}'.")


def _responsibilities(db: Session, boss: User, name: str, args: dict, *, base: str, ip: str | None) -> dict:
    """v2.70: read / write Roles & responsibilities (the same rules as the CRM page)."""
    from app.services import responsibilities as resp

    team = _team(db)
    link = f"{base}/admin/responsibilities"
    if name == "get_responsibilities":
        names = [n for n in (args.get("people") or []) if str(n).strip()]
        if not names:
            rows = resp.people(db, boss)
            return {"people": [{"name": r["name"], "designation": r["designation"],
                                "status": "not set" if not r["set"] else "confirmed" if r["acknowledged"] else "not confirmed yet"}
                               for r in rows if r["role"] != UserRole.ADMIN.value], "link": link}
        out = []
        for n in names:
            u = resolve_person(team, str(n))
            d = resp.get_for(db, boss, u.id)
            cur = d["current"]
            out.append({"name": u.full_name, "text": cur["body"] if cur else None,
                        "set_by": cur["updated_by"] if cur else None, "set_on": cur["updated_at"] if cur else None,
                        "confirmed_on": cur["ack_at"] if cur else None})
        return {"people": out, "link": link}

    if "himanshu" not in _norm(str(args.get("speaker") or "")):
        raise ToolError("Only Himanshu can set roles & responsibilities through Claude. "
                        "Ask him to start the chat with 'I am Himanshu'.")
    entries = args.get("entries") or []
    if not isinstance(entries, list) or not entries:
        raise ToolError("Give at least one entry (people, mode, text).")
    saved = []
    for e in entries:
        mode = e.get("mode")
        if mode not in ("replace", "add"):
            raise ToolError("mode must be 'replace' or 'add'.")
        text = str(e.get("text") or "").strip()
        for n in e.get("people") or []:
            u = resolve_person(team, str(n))
            cur = resp.get_for(db, boss, u.id)["current"]
            body = text if mode == "replace" or not cur else cur["body"].rstrip() + "\n" + text
            try:
                resp.save(db, boss, u.id, body, ip=ip)
            except ServiceError as err:
                raise ToolError(f"{u.full_name}: {err}") from err
            saved.append({"name": u.full_name, "mode": mode if cur else "new", "points": body.count("\n") + 1})
    log_activity(db, actor_id=boss.id, action="claude.responsibilities_set", entity_type="user", entity_id=None,
                 details={"via": "Claude", "people": [x["name"] for x in saved]}, ip_address=ip)
    db.flush()
    return {"saved": saved, "link": link,
            "note": "Each person has been notified and must click 'I have read and understood' on their dashboard."}


def _ist(t):
    """A time in India time, e.g. '31 Dec 2026, 02:05 PM' (None stays None)."""
    if t is None:
        return None
    from zoneinfo import ZoneInfo

    return t.astimezone(ZoneInfo("Asia/Kolkata")).strftime("%d %b %Y, %I:%M %p")


def _job_product(o):
    from app.services.order_parts import job_product

    return job_product(o)


def _job_qty(o):
    from app.services.order_parts import job_quantity

    return job_quantity(o)


def _find_orders(db: Session, boss: User, args: dict, base: str) -> dict:
    from app.services import order_reports as rep
    from app.services import orders as order_svc

    f = order_svc.OrderFilters()
    f.q = (args.get("query") or "").strip() or None
    f.stage = args.get("stage") or None
    limit = max(1, min(int(args.get("limit") or 10), 20))
    rows, total, _, _ = order_svc.list_orders(db, boss, f, page_size=100 if args.get("delayed_only") else limit)
    targets = rep.get_targets(db)
    if args.get("delayed_only"):
        rows = [o for o in rows if rep.is_delayed(o, targets)]
        total = len(rows)
    out = []
    for o in rows[:limit]:
        out.append({
            "order_code": o.order_code, "customer": o.customer_name, "company": o.customer_company,
            "product": _job_product(o), "quantity": f"{_job_qty(o)} {o.unit}",
            "part_of": o.order_code.rsplit("-", 1)[0] if o.parent_id else None,  # v2.111.1
            "stage": order_svc.STAGES.get(o.stage, o.stage), "status": order_svc.status_label(o.stage, o.stage_status),
            "hours_in_stage": round(rep.hours_in_stage(o), 1), "target_hours": targets.get(o.stage) or None,
            "delayed": rep.is_delayed(o, targets),
            "delivery_date": o.delivery_date.isoformat() if o.delivery_date else None,
            "salesperson": o.salesperson.full_name if o.salesperson else None,
            "designer": o.designer.full_name if o.designer else None,
            "link": f"{base}/admin/orders/{o.id}",
        })
    return {"today": task_svc.today().isoformat(), "total_matching": total, "orders": out}
