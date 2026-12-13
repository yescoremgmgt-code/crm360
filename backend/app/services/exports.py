"""CSV and Excel (.xlsx) export of the Reports & Analytics data."""
import csv
import io
from datetime import date, datetime

STATUS_LABELS = {
    "not_started": "Not Started",
    "in_progress": "In Progress",
    "on_hold": "On Hold",
    "under_review": "Under Review",
    "revision_required": "Revision Required",
    "completed": "Completed",
    "cancelled": "Cancelled",
}

PERF_COLUMNS = [
    ("Assigned in period", "assigned"),
    ("Completed in period", "completed"),
    ("Completed on time", "on_time"),
    ("On-time %", "on_time_percent"),
    ("Avg completion (days)", "avg_completion_days"),
    ("Open now", "open_now"),
    ("Overdue now", "overdue_now"),
]


def _cell(v):
    if v is None:
        return ""
    if isinstance(v, bool):
        return "Yes" if v else "No"
    if isinstance(v, datetime):
        return v.strftime("%Y-%m-%d %H:%M")
    if isinstance(v, date):
        return v.isoformat()
    if isinstance(v, list):
        return ", ".join(str(x) for x in v)
    return v


def sections(r: dict) -> dict[str, tuple[list[str], list[list]]]:
    """Every report section as (headers, rows)."""
    return {
        "employees": (
            ["Employee", "Designation"] + [h for h, _ in PERF_COLUMNS],
            [[e["name"], e["designation"]] + [e[k] for _, k in PERF_COLUMNS] for e in r["employees"]],
        ),
        "departments": (
            ["Department"] + [h for h, _ in PERF_COLUMNS],
            [[d["name"]] + [d[k] for _, k in PERF_COLUMNS] for d in r["departments"]],
        ),
        "status": (
            ["Status (tasks assigned in period)", "Tasks"],
            [[STATUS_LABELS[s["status"]], s["count"]] for s in r["status_breakdown"]],
        ),
        "overdue": (
            ["Task ID", "Title", "Assigned to", "Priority", "Due date", "Days overdue", "Status", "Progress %"],
            [[t["task_code"], t["title"], t["assignees"], t["priority"], t["due_date"], t["days_overdue"],
              STATUS_LABELS[t["status"]], t["progress"]] for t in r["overdue"]],
        ),
        "trend": (
            ["Week starting" if r["trend_granularity"] == "week" else "Date", "Tasks assigned", "Tasks completed"],
            [[b["period"], b["assigned"], b["completed"]] for b in r["trend"]],
        ),
        "expected_vs_achieved": (
            ["Task ID", "Title", "Assigned to", "Completed on", "On time", "Expected result", "Actual result", "Quantitative result"],
            [[t["task_code"], t["title"], t["assignees"], t["completed_on"], t["on_time"], t["expected_result"],
              t["actual_result"], t["quantitative_result"]] for t in r["expected_vs_achieved"]],
        ),
        "workload": (
            ["Employee", "Open tasks", "Critical", "High", "Medium", "Low"],
            [[w["name"], w["open"], w["critical"], w["high"], w["medium"], w["low"]] for w in r["workload"]],
        ),
    }


SHEET_TITLES = {
    "employees": "Employee performance",
    "departments": "Department performance",
    "status": "Completed vs pending",
    "overdue": "Overdue tasks",
    "trend": "Completion trend",
    "expected_vs_achieved": "Expected vs achieved",
    "workload": "Workload",
}


def to_csv(r: dict, section: str) -> bytes:
    headers, rows = sections(r)[section]
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(headers)
    for row in rows:
        w.writerow([_cell(v) for v in row])
    # UTF-8 with BOM so Excel shows Hindi names and ₹ correctly.
    return ("﻿" + buf.getvalue()).encode("utf-8")


def to_xlsx(r: dict) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    wb = Workbook()
    summary = wb.active
    summary.title = "Summary"
    t = r["totals"]
    summary.append(["Yes Print CRM 360 — Reports & Analytics"])
    summary["A1"].font = Font(bold=True, size=14)
    summary.append([f"Period: {r['start']} to {r['end']}"])
    summary.append([f"Generated: {_cell(r['generated_at'])} (UTC)"])
    summary.append([])
    for label, key in PERF_COLUMNS:
        summary.append([label, _cell(t[key])])
    summary.column_dimensions["A"].width = 28
    summary.column_dimensions["B"].width = 14

    header_fill = PatternFill("solid", fgColor="12203B")
    for key, (headers, rows) in sections(r).items():
        ws = wb.create_sheet(SHEET_TITLES[key][:31])
        ws.append(headers)
        for c in ws[1]:
            c.font = Font(bold=True, color="FFFFFF")
            c.fill = header_fill
            c.alignment = Alignment(vertical="center", wrap_text=True)
        for row in rows:
            ws.append([_cell(v) for v in row])
        ws.freeze_panes = "A2"
        for i, h in enumerate(headers, start=1):
            longest = max([len(str(h))] + [len(str(_cell(row[i - 1]))) for row in rows[:200]])
            ws.column_dimensions[get_column_letter(i)].width = min(60, max(10, longest + 2))
        for row in ws.iter_rows(min_row=2):
            for c in row:
                c.alignment = Alignment(vertical="top", wrap_text=True)

    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()
