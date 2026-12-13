"""v2.5: daily lead report."""
from datetime import date, timedelta

from tests.test_tasks import as_user, boss, team  # noqa: F401  (fixtures)

ROWS = [
    {"business": "yes_print", "platform": "meta", "leads": 42, "spend": 3150, "note": "File covers"},
    {"business": "yes_to_pharma", "platform": "meta", "leads": 30, "spend": 2400},
    {"business": "yce_network", "platform": "google", "leads": 9, "spend": 1800},
    {"business": "yes_print", "platform": "website", "leads": 12, "spend": 0},
]


def _reporter(db, team):
    team["hitesh"].work_roles = ["lead_reporter"]
    db.commit()
    return as_user("hitesh.sharma")


def test_submit_totals_and_visibility(db, boss, team):
    from app.services.lead_reports import latest_complete, today  # noqa: F401

    h = _reporter(db, team)
    day = latest_complete(db).isoformat()
    r = h.put(f"/api/lead-reports/{day}", json={"rows": ROWS, "remarks": "ok"})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["totals"]["leads"] == 93 and float(d["totals"]["spend"]) == 7350.0
    assert float(d["totals"]["cpl"]) == 79.03
    meta = next(p for p in d["by_platform"] if p["key"] == "meta")
    assert meta["leads"] == 72 and float(meta["cpl"]) == 77.08
    # Only the Boss and reporters see it.
    assert as_user("satish").get(f"/api/lead-reports/{day}").status_code == 403
    assert boss.get(f"/api/lead-reports/{day}").json()["exists"] is True
    titles = [n["title"] for n in boss.get("/api/notifications").json()["items"]]
    assert any(t.startswith("Lead report") for t in titles)
    x = boss.get(f"/api/lead-reports/export?start={day}&end={day}")
    assert x.status_code == 200 and x.content[:2] == b"PK"


def test_dropdown_values_and_rules(db, boss, team):
    from app.services.lead_reports import latest_complete, today  # noqa: F401

    h = _reporter(db, team)
    day = latest_complete(db).isoformat()
    bad = [{"business": "yes_print", "platform": "instagram", "leads": 1, "spend": 1}]
    assert h.put(f"/api/lead-reports/{day}", json={"rows": bad}).status_code == 422
    assert h.put(f"/api/lead-reports/{day}", json={"rows": []}).status_code == 422
    future = (latest_complete(db) + timedelta(days=1)).isoformat()
    assert h.put(f"/api/lead-reports/{future}", json={"rows": ROWS}).status_code == 400


def test_old_report_locked_until_boss_unlocks(db, boss, team):
    from app.services.lead_reports import latest_complete, today  # noqa: F401

    h = _reporter(db, team)
    old = (latest_complete(db) - timedelta(days=4)).isoformat()
    assert h.put(f"/api/lead-reports/{old}", json={"rows": ROWS}).status_code == 200  # a missing day can be filled late
    assert h.get(f"/api/lead-reports/{old}").json()["status"] == "late"
    changed = [{**ROWS[0], "leads": 50}] + ROWS[1:]
    assert h.put(f"/api/lead-reports/{old}", json={"rows": changed}).status_code == 403
    assert boss.post(f"/api/lead-reports/{old}/unlock").status_code == 200
    assert h.put(f"/api/lead-reports/{old}", json={"rows": changed}).status_code == 200


def test_boss_views_but_cannot_fill(db, boss, team):
    from app.services.lead_reports import latest_complete, today  # noqa: F401

    day = latest_complete(db).isoformat()
    assert boss.put(f"/api/lead-reports/{day}", json={"rows": ROWS}).status_code == 403
    assert boss.get(f"/api/lead-reports/{day}").json()["can_edit"] is False
    h = _reporter(db, team)
    assert h.put(f"/api/lead-reports/{day}", json={"rows": ROWS}).status_code == 200
    d = boss.get(f"/api/lead-reports/{day}").json()
    assert d["exists"] and d["can_edit"] is False and d["reporter_can_correct"] is True
    x = boss.get(f"/api/lead-reports/export?start={day}&end={day}")
    assert x.status_code == 200


def test_import_past_records(db, boss, team):
    import io

    from openpyxl import Workbook

    from app.services.lead_reports import latest_complete, today  # noqa: F401

    h = _reporter(db, team)
    tpl = h.get("/api/lead-reports/import/template")
    assert tpl.status_code == 200 and tpl.content[:2] == b"PK"
    d1, d2 = latest_complete(db) - timedelta(days=20), latest_complete(db) - timedelta(days=19)
    wb = Workbook()
    ws = wb.active
    ws.append(["Date", "Business", "Platform", "Leads", "Amount spent", "Campaign / note"])
    ws.append([d1.strftime("%d-%m-%Y"), "Yes Print", "Meta", 40, 3000, "Covers"])
    ws.append([d1.strftime("%d-%m-%Y"), "Yes To Pharma", "Facebook", 20, 1600, None])
    ws.append([d2.strftime("%d-%m-%Y"), "YCE Network", "Google", 8, 1200, None])
    ws.append([d2.strftime("%d-%m-%Y"), "Yes Print", "TikTok", 1, 1, None])
    buf = io.BytesIO()
    wb.save(buf)
    files = {"file": ("old.xlsx", buf.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")}
    p = h.post("/api/lead-reports/import/preview", files=files).json()
    assert p["new_days"] == 2 and p["error_count"] == 1
    days = [{"report_date": d["report_date"], "rows": d["data"]} for d in p["days"] if not d["exists"]]
    r = h.post("/api/lead-reports/import", json={"days": days}).json()
    assert r["saved_days"] == 2
    # Past days are "Past record", not late; importing again skips them.
    assert h.get(f"/api/lead-reports/{d1.isoformat()}").json()["status"] == "past"
    assert h.post("/api/lead-reports/import", json={"days": days}).json()["saved_days"] == 0
    # The Boss can't import.
    assert boss.post("/api/lead-reports/import", json={"days": days}).status_code == 403
