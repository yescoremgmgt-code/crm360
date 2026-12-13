"""Remove the inactive "(example)" test logins and every test record they touched (server command only).

Only users that are INACTIVE and whose username starts with "ex." are taken, so a real employee who is
merely switched off can never be removed by this. Everything happens in one database transaction:
if any step fails, nothing is deleted.
"""
from __future__ import annotations

import shutil

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import get_settings

# Orders / tasks an example user touched in any way.
ORDERS_SQL = """
SELECT id FROM sales_orders WHERE salesperson_id = ANY(:u) OR created_by_id = ANY(:u) OR designer_id = ANY(:u)
UNION SELECT order_id FROM order_events WHERE actor_id = ANY(:u)
UNION SELECT order_id FROM order_files WHERE uploaded_by_id = ANY(:u)
UNION SELECT order_id FROM order_calls WHERE designer_id = ANY(:u)
UNION SELECT order_id FROM order_design_versions WHERE sent_by_id = ANY(:u) OR result_by_id = ANY(:u)
UNION SELECT order_id FROM order_design_permissions WHERE requested_by_id = ANY(:u) OR decided_by_id = ANY(:u)
UNION SELECT order_id FROM invoices WHERE created_by_id = ANY(:u) AND order_id IS NOT NULL
"""
TASKS_SQL = """
SELECT id FROM tasks WHERE assigner_id = ANY(:u) OR created_by_id = ANY(:u)
UNION SELECT task_id FROM task_assignees WHERE user_id = ANY(:u)
UNION SELECT task_id FROM task_comments WHERE author_id = ANY(:u)
UNION SELECT task_id FROM task_attachments WHERE uploaded_by_id = ANY(:u)
UNION SELECT task_id FROM task_approvals WHERE assigner_id = ANY(:u) OR submitted_by_id = ANY(:u) OR reviewer_id = ANY(:u)
UNION SELECT c.task_id FROM task_comment_revisions r JOIN task_comments c ON c.id = r.comment_id WHERE r.changed_by_id = ANY(:u)
UNION SELECT task_id FROM task_activity_logs WHERE actor_id = ANY(:u) AND task_id IS NOT NULL
"""
# Append-only / no-delete guards that must be paused inside the transaction (FK checks stay on).
GUARDED = ("order_payments", "order_events", "order_calls", "order_stage_times", "invoices", "invoice_items",
           "invoice_versions", "task_activity_logs",
           "task_comment_revisions", "sales_orders")

DELETE_STEPS = [
    "DELETE FROM bill_edit_requests WHERE requested_by_id = ANY(:u)",
    "DELETE FROM invoices WHERE order_id = ANY(:o) OR created_by_id = ANY(:u)",
    "UPDATE sales_orders SET approved_version_id = NULL WHERE id = ANY(:o)",
    "DELETE FROM order_payments WHERE order_id = ANY(:o)",
    "DELETE FROM order_events WHERE order_id = ANY(:o)",
    "DELETE FROM order_calls WHERE order_id = ANY(:o)",
    "DELETE FROM order_design_permissions WHERE order_id = ANY(:o)",
    "DELETE FROM order_design_versions WHERE order_id = ANY(:o)",
    "DELETE FROM order_processes WHERE order_id = ANY(:o)",
    "DELETE FROM order_stage_times WHERE order_id = ANY(:o)",
    "DELETE FROM sales_orders WHERE id = ANY(:o)",
    "DELETE FROM task_activity_logs WHERE task_id = ANY(:t)",
    "DELETE FROM task_comment_revisions WHERE comment_id IN (SELECT id FROM task_comments WHERE task_id = ANY(:t))",
    "DELETE FROM task_attachments WHERE task_id = ANY(:t)",
    "DELETE FROM task_approvals WHERE task_id = ANY(:t)",
    "UPDATE task_comments SET parent_id = NULL WHERE task_id = ANY(:t)",
    "DELETE FROM task_comments WHERE task_id = ANY(:t)",
    "DELETE FROM tasks WHERE id = ANY(:t)",
    "DELETE FROM task_activity_logs WHERE actor_id = ANY(:u)",
    "DELETE FROM lead_reports WHERE submitted_by_id = ANY(:u)",
    "DELETE FROM announcements WHERE created_by_id = ANY(:u)",
    "DELETE FROM estimates WHERE salesperson_id = ANY(:u) OR created_by_id = ANY(:u)",
    "DELETE FROM users WHERE id = ANY(:u)",
]


def find(db: Session) -> dict:
    users = db.execute(text(
        "SELECT id, username, full_name FROM users WHERE is_active = false AND username LIKE 'ex.' || '%' ORDER BY id"
    )).all()
    u = [r.id for r in users]
    if not u:
        return {"users": [], "orders": [], "tasks": [], "invoices": [], "u": [], "o": [], "t": []}
    o = sorted(r[0] for r in db.execute(text(ORDERS_SQL), {"u": u}) if r[0] is not None)
    t = sorted(r[0] for r in db.execute(text(TASKS_SQL), {"u": u}) if r[0] is not None)
    orders = db.execute(text(
        "SELECT so.id, so.order_code, so.customer_name, so.created_at::date AS d, s.full_name AS sp, s.username AS spu "
        "FROM sales_orders so LEFT JOIN users s ON s.id = so.salesperson_id WHERE so.id = ANY(:o) ORDER BY so.id"
    ), {"o": o}).all() if o else []
    tasks = db.execute(text(
        "SELECT t.id, t.task_code, t.title, c.full_name AS by FROM tasks t LEFT JOIN users c ON c.id = t.created_by_id "
        "WHERE t.id = ANY(:t) ORDER BY t.id"
    ), {"t": t}).all() if t else []
    invoices = db.execute(text(
        "SELECT invoice_no FROM invoices WHERE order_id = ANY(:o) OR created_by_id = ANY(:u) ORDER BY id"
    ), {"o": o or [0], "u": u}).all()
    return {"users": users, "orders": orders, "tasks": tasks, "invoices": invoices, "u": u, "o": o or [0], "t": t or [0]}


def purge(db: Session, found: dict) -> None:
    """Delete everything listed by find(). The caller commits."""
    for tbl in GUARDED:
        db.execute(text(f"ALTER TABLE {tbl} DISABLE TRIGGER USER"))
    params = {"u": found["u"], "o": found["o"], "t": found["t"]}
    for sql in DELETE_STEPS:
        db.execute(text(sql), params)
    for tbl in GUARDED:
        db.execute(text(f"ALTER TABLE {tbl} ENABLE TRIGGER USER"))


def remove_files(found: dict) -> None:
    root = get_settings().storage_dir
    for oid in found["o"]:
        shutil.rmtree(root / "orders" / str(int(oid)), ignore_errors=True)
    for tid in found["t"]:
        shutil.rmtree(root / "tasks" / str(int(tid)), ignore_errors=True)
