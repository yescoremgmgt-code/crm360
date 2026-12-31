"""First-run setup commands.

    python -m app.cli create-admin --username boss --full-name "Himanshu Chopra"
    python -m app.cli seed-team

Passwords are never hardcoded. The admin password is read from the ADMIN_PASSWORD
environment variable or typed in interactively; employee passwords are random,
printed once, and must be changed at first login.
"""
import argparse
import getpass
import os
import sys

from sqlalchemy import select

from app.core.database import SessionLocal
from app.core.security import password_problems
from app.models import Department, User
from app.models.enums import UserRole
from app.services.users import UserServiceError, create_user

DEPARTMENTS = [
    ("Marketing & Technology", "MKT-TECH"),
    ("Sales", "SALES"),
    ("Management & Operations", "MGMT-OPS"),
    ("Administration", "ADMIN"),
    ("Creative & Design", "CREATIVE"),
    ("Human Resources & Client Management", "HR-CLIENT"),
]

# (full name, username, designation, department name)
CORE_TEAM = [
    ("Hitesh Sharma", "hitesh.sharma", "Ads & Development", "Marketing & Technology"),
    ("Satish", "satish", "Sales Manager", "Sales"),
    ("Lallan Kumar", "lallan.kumar", "General Manager", "Management & Operations"),
    ("Ginika", "ginika", "Secretary", "Administration"),
    ("Aditi 1", "aditi1", "Creative Lead", "Creative & Design"),
    ("Aditi 2", "aditi2", "HR & Clients", "Human Resources & Client Management"),
]


def _read_admin_password(username: str) -> str:
    env_pw = os.environ.get("ADMIN_PASSWORD")
    if env_pw:
        problems = password_problems(env_pw, username=username)
        if problems:
            sys.exit("ADMIN_PASSWORD " + "; ".join(problems))
        return env_pw
    while True:
        pw = getpass.getpass("Choose the admin password: ")
        problems = password_problems(pw, username=username)
        if problems:
            print("Password " + "; ".join(problems) + ". Try again.")
            continue
        if getpass.getpass("Repeat the password: ") != pw:
            print("Passwords did not match. Try again.")
            continue
        return pw


def seed_departments(db) -> dict[str, int]:
    ids: dict[str, int] = {}
    for name, code in DEPARTMENTS:
        dept = db.scalar(select(Department).where(Department.name == name))
        if dept is None:
            dept = Department(name=name, code=code)
            db.add(dept)
            db.flush()
            print(f"  + department {name}")
        ids[name] = dept.id
    return ids


def cmd_create_admin(args: argparse.Namespace) -> None:
    username = args.username.strip().lower()
    with SessionLocal() as db:
        if db.scalar(select(User.id).where(User.username == username)):
            sys.exit(f"User '{username}' already exists. Nothing changed.")
        password = _read_admin_password(username)
        try:
            user, _ = create_user(
                db,
                actor_id=None,
                full_name=args.full_name,
                username=username,
                role=UserRole.ADMIN,
                email=args.email,
                designation="Founder & Director",
                password=password,
                must_change_password=False,
            )
        except UserServiceError as err:
            sys.exit(f"Could not create admin: {err}")
        db.commit()
        print(f"Admin account '{user.username}' created. You can now log in.")


def cmd_seed_team(_: argparse.Namespace) -> None:
    with SessionLocal() as db:
        admin_id = db.scalar(select(User.id).where(User.role == UserRole.ADMIN.value).limit(1))
        if admin_id is None:
            sys.exit("Create the admin first:  python -m app.cli create-admin ...")
        print("Departments:")
        dept_ids = seed_departments(db)
        created: list[tuple[str, str, str]] = []
        print("Employees:")
        for full_name, username, designation, dept in CORE_TEAM:
            if db.scalar(select(User.id).where(User.username == username)):
                print(f"  = {full_name} ({username}) already exists, skipped")
                continue
            user, temp = create_user(
                db,
                actor_id=admin_id,
                full_name=full_name,
                username=username,
                designation=designation,
                department_id=dept_ids[dept],
            )
            created.append((full_name, username, temp))
            print(f"  + {full_name}")
        db.commit()

    if created:
        print("\nTemporary passwords (shown ONCE — hand them over privately).")
        print("Each person must set their own password at first login.\n")
        print(f"{'Name':<16} {'Username':<16} Temporary password")
        print("-" * 52)
        for full_name, username, temp in created:
            print(f"{full_name:<16} {username:<16} {temp}")


# Sales Order workflow: roles for the existing core team, plus EXAMPLE logins for testing.
# Example accounts are clearly labelled "(example)"; deactivate them once real people are set up.
CORE_ORDER_ROLES = {
    "satish": ["management", "salesperson"],
    "lallan.kumar": ["management", "design_escalation", "plate"],
}
EXAMPLE_ORDER_TEAM = [
    # (full name, username, designation, work roles)
    ("Rahul Sales (example)", "ex.sales", "Salesperson", ["salesperson"]),
    ("Neha Designer (example)", "ex.designer1", "Designer", ["designer"]),
    ("Karan Designer (example)", "ex.designer2", "Designer", ["designer"]),
    ("Printing Head (example)", "ex.printing", "Printing supervisor", ["printing", "paper"]),
    ("Finishing Head (example)", "ex.finishing", "Finishing supervisor", ["lamination", "creasing_diecut", "pocklet_clipping"]),
    ("Packaging In-charge (example)", "ex.packaging", "Packaging In-charge", ["packaging_incharge"]),
    ("Packaging Backup (example)", "ex.packaging2", "Packaging (backup)", ["packaging_incharge"]),
    ("Dispatch Desk (example)", "ex.dispatch", "Dispatch", ["dispatch"]),
]


def cmd_seed_order_roles(args: argparse.Namespace) -> None:
    """Give Satish and Lallan their order roles, and (optionally) create example logins."""
    with SessionLocal() as db:
        admin_id = db.scalar(select(User.id).where(User.role == UserRole.ADMIN.value).limit(1))
        if admin_id is None:
            sys.exit("Create the admin first:  python -m app.cli create-admin ...")
        for username, roles in CORE_ORDER_ROLES.items():
            u = db.scalar(select(User).where(User.username == username))
            if u is None:
                print(f"  ? {username} not found, skipped")
                continue
            u.work_roles = list(dict.fromkeys([*(u.work_roles or []), *roles]))
            print(f"  ~ {u.full_name}: {', '.join(u.work_roles)}")
        created = []
        if args.examples:
            for full_name, username, designation, roles in EXAMPLE_ORDER_TEAM:
                if db.scalar(select(User.id).where(User.username == username)):
                    print(f"  = {username} already exists, skipped")
                    continue
                _, temp = create_user(db, actor_id=admin_id, full_name=full_name, username=username,
                                      designation=designation, work_roles=roles)
                created.append((username, temp))
                print(f"  + {full_name}")
        db.commit()
    if created:
        print("\nExample logins (temporary passwords, shown ONCE). Deactivate them when real people are set up:\n")
        for username, temp in created:
            print(f"  {username:<16} {temp}")


def cmd_add_staff(args: argparse.Namespace) -> None:
    """Add many employees from a CSV (full_name, username, designation, department, work_roles).

    Existing usernames are skipped, so running it twice is safe. Temporary passwords go into an Excel file
    (and are printed once); everyone must set their own password at first login.
    --deactivate-examples also turns off the "(example)" test logins.
    """
    import csv
    from datetime import datetime
    from pathlib import Path

    from app.services.orders import WORK_ROLES
    from app.services.users import set_active

    path = Path(args.file)
    if not path.is_file():
        sys.exit(f"File not found: {path}")
    with path.open(newline="", encoding="utf-8-sig") as f:
        rows = [{k.strip().lower(): (v or "").strip() for k, v in r.items() if k} for r in csv.DictReader(f)]

    with SessionLocal() as db:
        admin_id = db.scalar(select(User.id).where(User.role == UserRole.ADMIN.value).limit(1))
        if admin_id is None:
            sys.exit("Create the admin first:  python -m app.cli create-admin ...")
        depts = {d.name.lower(): d.id for d in db.scalars(select(Department))}
        # Check everything first, so a typo doesn't leave half the list created.
        problems = []
        for i, r in enumerate(rows, start=2):
            if not r.get("full_name") or not r.get("username"):
                problems.append(f"line {i}: name and username are required")
            if r.get("department") and r["department"].lower() not in depts:
                problems.append(f"line {i}: no department called '{r['department']}'")
            for role in filter(None, (x.strip() for x in r.get("work_roles", "").replace(";", ",").split(","))):
                if role not in WORK_ROLES:
                    problems.append(f"line {i}: unknown work role '{role}'")
        if problems:
            sys.exit("Nothing was added. Fix these first:\n  " + "\n  ".join(problems))

        created: list[tuple[str, str, str, str, str]] = []
        print("Employees:")
        for r in rows:
            username = r["username"].lower()
            if db.scalar(select(User.id).where(User.username == username)):
                print(f"  = {r['full_name']} ({username}) already exists, skipped")
                continue
            roles = [x.strip() for x in r.get("work_roles", "").replace(";", ",").split(",") if x.strip()]
            try:
                _, temp = create_user(
                    db, actor_id=admin_id, full_name=r["full_name"], username=username,
                    designation=r.get("designation") or None,
                    department_id=depts.get(r.get("department", "").lower()), work_roles=roles,
                )
            except UserServiceError as e:
                db.rollback()
                sys.exit(f"Stopped at {r['full_name']}: {e}. Nothing was saved.")
            created.append((r["full_name"], username, r.get("designation", ""), r.get("department", ""), temp))
            print(f"  + {r['full_name']} ({username})")

        if args.deactivate_examples:
            print("Example logins:")
            for u in db.scalars(select(User).where(User.username.like("ex.%"), User.is_active.is_(True))):
                set_active(db, u, False, actor_id=admin_id, ip="server-cli")
                print(f"  - {u.full_name} turned off")
        db.commit()

    if not created:
        print("No new employees were added.")
        return
    out = path.parent.parent / f"new-logins-{datetime.now():%Y%m%d-%H%M}.xlsx"
    try:
        from openpyxl import Workbook
        from openpyxl.styles import Font

        wb = Workbook()
        ws = wb.active
        ws.title = "New logins"
        ws.append(["Name", "Username", "Temporary password", "Designation", "Department"])
        for c in ws[1]:
            c.font = Font(bold=True)
        for name, username, desig, dept, temp in created:
            ws.append([name, username, temp, desig, dept])
        for col, w in zip("ABCDE", (16, 14, 24, 22, 22)):
            ws.column_dimensions[col].width = w
        wb.save(out)
        print(f"\nSaved the logins to: {out}")
        print("Hand them over privately, then DELETE this file. Everyone sets their own password at first login.")
    except Exception as e:  # noqa: BLE001
        print(f"\n(Could not write the Excel file: {e})")
    print(f"\n{'Name':<14} {'Username':<12} Temporary password")
    print("-" * 50)
    for name, username, _d, _dp, temp in created:
        print(f"{name:<14} {username:<12} {temp}")


def cmd_remove_example_users(args: argparse.Namespace) -> None:
    """Permanently delete the switched-off "(example)" logins and all test records they touched.

    Without --confirm it only lists what would be deleted. Real employees are never touched: only INACTIVE users
    whose username starts with "ex." are taken.
    """
    from app.services import purge_examples as px
    from app.services.activity import log_activity

    with SessionLocal() as db:
        f = px.find(db)
        if not f["users"]:
            print("There are no switched-off example logins (ex.*). Nothing to delete.")
            return
        print(f"Example logins ({len(f['users'])}):")
        for u in f["users"]:
            print(f"  {u.username:<16} {u.full_name}")
        print(f"\nSales orders they touched ({len(f['orders'])}):")
        for o in f["orders"]:
            real = "" if (o.spu or "").startswith("ex.") else f"   <-- salesperson {o.sp}: check this is a test"
            print(f"  {o.order_code:<10} {o.customer_name[:30]:<30} {o.d}{real}")
        print(f"\nTasks they touched ({len(f['tasks'])}):")
        for t in f["tasks"]:
            print(f"  {t.task_code:<12} {t.title[:45]:<45} (made by {t.by})")
        if f["invoices"]:
            print(f"\nBills: {', '.join(i.invoice_no for i in f['invoices'])}")
        if not args.confirm:
            print("\nNothing was deleted. Check the lists above. If they are all test records, run again with --confirm")
            return
        admin_id = db.scalar(select(User.id).where(User.role == UserRole.ADMIN.value).limit(1))
        try:
            px.purge(db, f)
            log_activity(db, actor_id=admin_id, action="user.example_logins_removed", entity_type="user", entity_id=None,
                         details={"users": [u.username for u in f["users"]],
                                  "orders": [o.order_code for o in f["orders"]],
                                  "tasks": [t.task_code for t in f["tasks"]],
                                  "bills": [i.invoice_no for i in f["invoices"]]}, ip_address="server-cli")
            db.commit()
        except Exception as e:  # noqa: BLE001
            db.rollback()
            sys.exit(f"Stopped: {e}\nNothing was deleted.")
    px.remove_files(f)
    print(f"\nDeleted {len(f['users'])} example logins, {len(f['orders'])} test orders and {len(f['tasks'])} test tasks.")


def cmd_check_order_totals(args: argparse.Namespace) -> None:
    """v2.15.1: find orders whose saved amount isn't the total of their products, and (with --fix) correct them."""
    from decimal import Decimal

    from sqlalchemy import select

    from app.models import SalesOrder, User
    from app.services import order_items, order_payments
    from app.services import orders as base

    with SessionLocal() as db:
        boss = db.scalar(select(User).where(User.role == "admin", User.is_active.is_(True)).order_by(User.id))
        wrong = []
        for o in db.scalars(select(SalesOrder).where(SalesOrder.stage != "cancelled", SalesOrder.parent_id.is_(None),
                                                     SalesOrder.is_old.is_(False)).order_by(SalesOrder.id)):
            if not o.items:
                continue
            items = [order_items.item_dict(it) for it in o.items]
            order_items.apply_tax(items, o.tax_mode)
            sums = order_items.tax_totals(items) or {}
            expected = sums.get("amount_total", order_items.total(items))
            if expected is None or o.amount_total == expected:
                continue
            paid = order_payments.summary(db, o)["received"]
            wrong.append((o, expected, sums, items, paid))
            note = "  ← payments already above the products' total; not changed" if paid > expected else ""
            print(f"{o.order_code}: saved ₹{o.amount_total or 0:,.2f}, products add up to ₹{expected:,.2f} "
                  f"({len(o.items)} products){note}")
        if not wrong:
            print("All order amounts match their products.")
            return
        if not args.fix:
            print(f"\n{len(wrong)} order(s). Run again with --fix to correct them.")
            return
        fixed = 0
        for o, expected, sums, items, paid in wrong:
            if paid > expected:
                continue
            old = o.amount_total
            order_items.write(o.items, items, lambda: None)
            o.amount_total = expected
            o.taxable_total, o.gst_total = sums.get("taxable_total"), sums.get("gst_total")
            if boss:
                base._event(db, o, boss, "order.modified", remarks="Order amount corrected to the total of all products",
                            changes=[{"field": "amount_total", "label": "Order amount (₹)",
                                      "old": f"₹{old or 0:,.2f}", "new": f"₹{expected:,.2f}"}])
            fixed += 1
        db.commit()
        print(f"\nCorrected {fixed} order(s).")


def cmd_reset_password(args: argparse.Namespace) -> None:
    """Emergency password reset from the server PC (e.g. the boss forgot the password)."""
    from app.services.auth import set_password

    with SessionLocal() as db:
        if args.username:
            user = db.scalar(select(User).where(User.username == args.username.strip().lower()))
            if user is None:
                sys.exit(f"No user called '{args.username}'.")
        else:
            admins = db.scalars(select(User).where(User.role == UserRole.ADMIN.value)).all()
            if not admins:
                sys.exit("No admin account exists. Use create-admin.")
            print("Admin accounts:", ", ".join(a.username for a in admins))
            user = admins[0]
        while True:
            pw = getpass.getpass(f"New password for '{user.username}': ")
            problems = password_problems(pw, username=user.username)
            if problems:
                print("Password " + "; ".join(problems) + ". Try again.")
                continue
            if getpass.getpass("Repeat the password: ") != pw:
                print("Passwords did not match. Try again.")
                continue
            break
        set_password(db, user, pw, actor_id=user.id, temporary=False, ip="server-cli")
        user.is_active = True
        db.commit()
        print(f"Password changed. Log in as '{user.username}'.")


def cmd_backup(args: argparse.Namespace) -> None:
    """Same backup as the Settings button: backups/<date>/coreteam360.dump + files/ (only changed files take
    space), 14 kept. --db-only: the database only (used before updates; 5 kept)."""
    from app.services.backup import create_backup

    b = create_backup(with_files=not getattr(args, "db_only", False))
    print(f"Backup {b['name']} saved: database {b['database_bytes']:,} bytes, "
          f"files {b['files_count']:,} ({b['files_bytes']:,} new bytes).")


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m app.cli", description="Yes Print CRM 360 setup")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("create-admin", help="Create the boss / admin account")
    p.add_argument("--username", required=True)
    p.add_argument("--full-name", required=True)
    p.add_argument("--email", default=None)
    p.set_defaults(func=cmd_create_admin)

    p = sub.add_parser("seed-order-roles", help="Order roles for Satish/Lallan; --examples adds example logins")
    p.add_argument("--examples", action="store_true", help="also create clearly-labelled example accounts")
    p.set_defaults(func=cmd_seed_order_roles)

    p = sub.add_parser("reset-password", help="Set a new password for an account (default: the admin)")
    p.add_argument("--username", default=None)
    p.set_defaults(func=cmd_reset_password)

    p = sub.add_parser("remove-example-users", help="Delete switched-off example logins and their test records")
    p.add_argument("--confirm", action="store_true", help="actually delete (without it, only lists)")
    p.set_defaults(func=cmd_remove_example_users)

    p = sub.add_parser("add-staff", help="Add many employees from a CSV file")
    p.add_argument("file", help="CSV with columns: full_name, username, designation, department, work_roles")
    p.add_argument("--deactivate-examples", action="store_true", help="also turn off the '(example)' test logins")
    p.set_defaults(func=cmd_add_staff)

    p = sub.add_parser("check-order-totals", help="List orders whose amount isn't the total of their products")
    p.add_argument("--fix", action="store_true", help="correct them (recorded on each order's timeline)")
    p.set_defaults(func=cmd_check_order_totals)

    p = sub.add_parser("backup", help="Back up the database and uploaded files (used by the daily timer)")
    p.add_argument("--db-only", action="store_true", help="database only (the safety backup before an update)")
    p.set_defaults(func=cmd_backup)

    p = sub.add_parser("seed-team", help="Create departments and the six core team accounts")
    p.set_defaults(func=cmd_seed_team)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
