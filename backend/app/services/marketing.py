"""v2.39: digital marketing deliverables for YCE Network clients (agreed with the Boss, 2 Dec 2026).

- Access: the Boss, and people the Boss ticks for "Marketing" on the Feature access page.
- Each client has an assigned person. Team members see only their own clients; the Boss sees all and assigns them.
- A plan says what the client gets per month; it applies from its month until a newer plan starts.
- The team logs each deliverable (post / reel / blog / shoot / SEO work) and each ad campaign (Meta / Google): budget,
  amount spent (typed here), objective and any number of results, each with its own target.
- Monthly report PDF for the client.
"""
from __future__ import annotations

import io
from datetime import date
from decimal import Decimal, InvalidOperation
from html import escape

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.models import MkCampaign, MkClient, MkHandler, MkItem, MkMetric, MkPlan, User
from app.models.enums import UserRole
from app.services.activity import log_activity
from app.services.errors import ForbiddenError, NotFoundError, ServiceError

KINDS = {"post": "Posts", "reel": "Reels", "blog": "Blogs", "shoot": "Shoots", "seo": "SEO work"}
KIND_ONE = {"post": "Post", "reel": "Reel", "blog": "Blog", "shoot": "Shoot", "seo": "SEO work"}
PLATFORMS = ["Instagram", "Facebook", "YouTube", "LinkedIn", "GMB", "Website", "X (Twitter)", "Pinterest", "WhatsApp"]
SEO_SCOPES = {"none": "No SEO", "gmb": "GMB", "website": "Website", "both": "GMB + Website"}
AD_PLATFORMS = {"meta": "Meta", "google": "Google"}
METRIC_SUGGESTIONS = ["Leads", "Messages", "Calls", "Website visits", "Post likes", "Profile visits", "Reach",
                      "Impressions", "Clicks", "Followers", "Appointments", "Video views"]


def is_boss(u: User) -> bool:
    return getattr(u.role, "value", u.role) == UserRole.ADMIN.value


def can_use(u: User) -> bool:
    return is_boss(u) or bool(getattr(u, "marketing_enabled", False))


def _require(u: User) -> None:
    if not can_use(u):
        raise ForbiddenError("Marketing is only for the people the Boss has given access.")


def month_of(d: date) -> date:
    return d.replace(day=1)


def parse_month(v: str | date | None) -> date:
    if isinstance(v, date):
        return month_of(v)
    if not v:
        from app.services.order_production import base_today

        return month_of(base_today())
    try:
        y, m = str(v)[:7].split("-")
        return date(int(y), int(m), 1)
    except ValueError:
        raise ServiceError("Choose a month.", field="month") from None


def _num(v, field: str, *, allow_none: bool = False) -> Decimal | None:
    if v in (None, ""):
        if allow_none:
            return None
        return Decimal(0)
    try:
        q = Decimal(str(v).replace(",", "").strip())
    except (InvalidOperation, ValueError):
        raise ServiceError("Write a number.", field=field) from None
    if not q.is_finite() or q < 0 or q >= Decimal("1000000000000"):
        raise ServiceError("That number isn't valid.", field=field)
    return q.quantize(Decimal("0.01"))


def _int(v, field: str) -> int:
    try:
        n = int(v or 0)
    except (TypeError, ValueError):
        raise ServiceError("Write a whole number.", field=field) from None
    if n < 0 or n > 10000:
        raise ServiceError("That number isn't valid.", field=field)
    return n


def _clean_list(v, n: int = 60, max_items: int = 100) -> list[str]:
    if isinstance(v, str):
        v = [x for x in v.replace("\n", ",").split(",")]
    out: list[str] = []
    for x in v or []:
        s = " ".join(str(x).split())[:n]
        if s and s.lower() not in {y.lower() for y in out}:
            out.append(s)
    return out[:max_items]


# ----------------------------------------------------------------------------- clients

AREAS = {"social": "Posts & Reels", "ads": "Ads", "seo": "SEO", "blogs": "Blogs", "shoots": "Shoots"}
KIND_AREA = {"post": "social", "reel": "social", "blog": "blogs", "shoot": "shoots", "seo": "seo"}


def _visible(stmt, user: User):
    if is_boss(user):
        return stmt
    return stmt.where(MkClient.id.in_(select(MkHandler.client_id).where(MkHandler.user_id == user.id)))


def my_areas(c: MkClient, user: User) -> set[str]:
    """The areas of this client the user may change (the Boss: all)."""
    if is_boss(user):
        return set(AREAS)
    return {h.area for h in c.handlers if h.user_id == user.id}


def _client(db: Session, user: User, client_id: int) -> MkClient:
    c = db.get(MkClient, client_id)
    if c is None or not (is_boss(user) or any(h.user_id == user.id for h in c.handlers)):
        raise NotFoundError("Client not found.")
    return c


def _need(c: MkClient, user: User, area: str) -> None:
    if area not in my_areas(c, user):
        who = next((h.user.full_name for h in c.handlers if h.area == area), None)
        raise ForbiddenError(f"{AREAS[area]} for this client is handled by {who or 'someone else'}. You can only change your own area.")


def handlers_out(c: MkClient) -> list[dict]:
    by = {h.area: h for h in c.handlers}
    return [{"area": a, "label": lbl, "user": {"id": by[a].user.id, "name": by[a].user.full_name} if a in by else None}
            for a, lbl in AREAS.items()]


def client_out(c: MkClient) -> dict:
    return {"id": c.id, "name": c.name, "phone": c.phone, "business": c.business, "city": c.city, "note": c.note,
            "is_active": c.is_active, "handlers": handlers_out(c)}


def team(db: Session, user: User) -> list[dict]:
    """People who can be assigned clients: the Boss and everyone ticked for Marketing."""
    _require(user)
    rows = db.scalars(select(User).where(User.is_active.is_(True)).order_by(func.lower(User.full_name)))
    return [{"id": u.id, "name": u.full_name} for u in rows if can_use(u)]


def ad_clients(db: Session, user: User) -> list[dict]:
    """Ad Accounts clients not yet in the marketing list — so they can be picked instead of typed again."""
    _require(user)
    from app.models import AdClient

    have = {n.lower() for n in db.scalars(select(MkClient.name))}
    rows = db.scalars(select(AdClient).where(AdClient.is_active.is_(True)).order_by(func.lower(AdClient.name)))
    return [{"id": a.id, "name": a.name, "business": a.business_name or a.business_type, "phone": a.phone, "city": a.city,
             "handled_by_id": a.handled_by_id} for a in rows if a.name.lower() not in have]


def save_client(db: Session, user: User, client_id: int | None, v: dict, *, ip: str | None) -> MkClient:
    """v2.41: anyone with Marketing access adds clients and sets who handles each area when adding.
    After that, the client's handlers can edit its details; only the Boss changes handlers or stops a client."""
    _require(user)
    c = _client(db, user, client_id) if client_id else MkClient(created_by_id=user.id)
    if client_id and not is_boss(user):
        if v.get("handlers") is not None:
            current = {h.area: h.user_id for h in c.handlers}
            asked = {a: int(u) for a, u in (v.get("handlers") or {}).items() if u}
            if asked != current:
                raise ForbiddenError("Only the Boss changes who handles a client.")
            v = {k: x for k, x in v.items() if k != "handlers"}
        if v.get("is_active") is not None and bool(v["is_active"]) != c.is_active:
            raise ForbiddenError("Only the Boss stops or restarts a client.")
    if v.get("name") is not None or not client_id:
        name = " ".join(str(v.get("name") or "").split())[:120]
        if len(name) < 2:
            raise ServiceError("Write the client's name.", field="name")
        clash = db.scalars(select(MkClient).where(func.lower(MkClient.name) == name.lower(),
                                                  MkClient.id != (client_id or 0))).first()
        if clash:
            raise ServiceError(f"\"{clash.name}\" is already a marketing client.", field="name")
        c.name = name
    for k, n in (("phone", 20), ("business", 160), ("city", 80), ("note", 500)):
        if k in v:
            setattr(c, k, (v.get(k) or "").strip()[:n] or None)
    if v.get("is_active") is not None and (is_boss(user) or not client_id):
        c.is_active = bool(v["is_active"])
    if not client_id:
        db.add(c)
        db.flush()
    if not client_id and not is_boss(user) and v.get("handlers") is None:
        v = v | {"handlers": {a: user.id for a in AREAS}}
    if v.get("handlers") is not None:
        wanted: dict[str, int] = {}
        for area, uid in (v.get("handlers") or {}).items():
            if area not in AREAS:
                raise ServiceError("Unknown area of work.", field="handlers")
            if not uid:
                continue
            p = db.get(User, int(uid))
            if p is None or not p.is_active or not can_use(p):
                raise ServiceError(f"{AREAS[area]}: choose someone who has Marketing access (Feature access page).",
                                   field="handlers")
            wanted[area] = p.id
        for h in list(c.handlers):
            if h.area not in wanted:
                c.handlers.remove(h)
            elif h.user_id != wanted[h.area]:
                h.user_id = wanted[h.area]
        if not client_id and not is_boss(user) and user.id not in wanted.values():
            raise ServiceError("Keep at least one area for yourself, or you won't see this client after adding it.",
                               field="handlers")
        have = {h.area for h in c.handlers}
        for area, uid in wanted.items():
            if area not in have:
                c.handlers.append(MkHandler(client_id=c.id, area=area, user_id=uid))
    db.flush()
    db.refresh(c)
    from app.services import marketing_funds as funds

    funds.sync_details(db, c)
    log_activity(db, actor_id=user.id, action="marketing.client_saved", entity_type="mk_client", entity_id=c.id,
                 details={"name": c.name, "handlers": {h["label"]: h["user"]["name"] for h in handlers_out(c) if h["user"]}},
                 ip_address=ip)
    return c


# ----------------------------------------------------------------------------- plans

def plan_for(db: Session, client_id: int, month: date) -> MkPlan | None:
    return db.scalars(select(MkPlan).where(MkPlan.client_id == client_id, MkPlan.effective_from <= month)
                      .order_by(MkPlan.effective_from.desc()).limit(1)).first()


def plan_out(p: MkPlan | None) -> dict | None:
    if p is None:
        return None
    return {"id": p.id, "effective_from": p.effective_from, "posts": p.posts, "reels": p.reels, "blogs": p.blogs,
            "shoots": p.shoots, "platforms": list(p.platforms or []), "seo_scope": p.seo_scope,
            "seo_label": SEO_SCOPES.get(p.seo_scope, p.seo_scope), "keywords": list(p.keywords or []),
            "ads_platforms": list(p.ads_platforms or []), "note": p.note}


def save_plan(db: Session, user: User, client_id: int, v: dict, *, ip: str | None) -> MkPlan:
    """Set the plan from a month onwards (that month's plan is replaced if it exists)."""
    _require(user)
    c = _client(db, user, client_id)
    month = parse_month(v.get("effective_from"))
    scope = v.get("seo_scope") or "none"
    if scope not in SEO_SCOPES:
        raise ServiceError("Choose the SEO scope.", field="seo_scope")
    ads = [x for x in _clean_list(v.get("ads_platforms"), 10) if x in AD_PLATFORMS]
    mine = my_areas(c, user)
    if not mine:
        raise ForbiddenError("You don't handle any area of this client.")
    p = db.scalars(select(MkPlan).where(MkPlan.client_id == c.id, MkPlan.effective_from == month)).first()
    if p is None:
        # A new month's plan starts as a copy of the plan in force, so areas this person doesn't handle stay as they were.
        prev = plan_for(db, c.id, month)
        p = MkPlan(client_id=c.id, effective_from=month, created_by_id=user.id, posts=0, reels=0, blogs=0, shoots=0,
                   platforms=[], seo_scope="none", keywords=[], ads_platforms=[])
        if prev is not None:
            for f in ("posts", "reels", "blogs", "shoots", "platforms", "seo_scope", "keywords", "ads_platforms", "note"):
                setattr(p, f, list(getattr(prev, f)) if isinstance(getattr(prev, f), list) else getattr(prev, f))
        db.add(p)
    if "social" in mine:
        p.posts, p.reels = _int(v.get("posts"), "posts"), _int(v.get("reels"), "reels")
        p.platforms = _clean_list(v.get("platforms"), 30, 20)
    if "blogs" in mine:
        p.blogs = _int(v.get("blogs"), "blogs")
    if "shoots" in mine:
        p.shoots = _int(v.get("shoots"), "shoots")
    if "seo" in mine:
        p.seo_scope = scope
        p.keywords = _clean_list(v.get("keywords"), 80, 200) if scope != "none" else []
    if "ads" in mine:
        p.ads_platforms = ads
    if is_boss(user):
        p.note = (v.get("note") or "").strip()[:1000] or None
    db.flush()
    log_activity(db, actor_id=user.id, action="marketing.plan_saved", entity_type="mk_client", entity_id=c.id,
                 details={"from": month.isoformat(), "posts": p.posts, "reels": p.reels, "blogs": p.blogs,
                          "shoots": p.shoots, "seo": p.seo_scope}, ip_address=ip)
    return p


# ----------------------------------------------------------------------------- deliverables

def item_out(i: MkItem) -> dict:
    return {"id": i.id, "kind": i.kind, "kind_label": KIND_ONE[i.kind], "done_on": i.done_on, "platform": i.platform,
            "title": i.title, "link": i.link, "note": i.note,
            "done_by": {"id": i.done_by.id, "name": i.done_by.full_name} if i.done_by else None}


def save_item(db: Session, user: User, client_id: int, item_id: int | None, v: dict, *, ip: str | None) -> MkItem:
    _require(user)
    c = _client(db, user, client_id)
    i = db.get(MkItem, item_id) if item_id else MkItem(client_id=c.id, done_by_id=user.id)
    if item_id and (i is None or i.client_id != c.id):
        raise NotFoundError("Entry not found.")
    kind = v.get("kind") or i.kind
    if kind not in KINDS:
        raise ServiceError("Choose what was done.", field="kind")
    if item_id:
        _need(c, user, KIND_AREA[i.kind])
    _need(c, user, KIND_AREA[kind])
    d = v.get("done_on") or i.done_on or date.today()
    if isinstance(d, str):
        d = date.fromisoformat(d)
    from app.services.order_production import base_today

    if d > base_today():
        raise ServiceError("The date can't be in the future.", field="done_on")
    i.kind, i.done_on, i.month = kind, d, month_of(d)
    for k, n in (("platform", 30), ("title", 200), ("link", 500), ("note", 1000)):
        if k in v:
            setattr(i, k, (v.get(k) or "").strip()[:n] or None)
    if i.link and not i.link.lower().startswith(("http://", "https://")):
        i.link = "https://" + i.link
    if not item_id:
        db.add(i)
    db.flush()
    db.refresh(i)
    return i


def delete_item(db: Session, user: User, client_id: int, item_id: int, *, ip: str | None) -> None:
    _require(user)
    c = _client(db, user, client_id)
    i = db.get(MkItem, item_id)
    if i is None or i.client_id != c.id:
        raise NotFoundError("Entry not found.")
    _need(c, user, KIND_AREA[i.kind])
    if i.job_id:  # v2.46: came from a posted design / video
        raise ServiceError("This entry comes from a posted design or video. Use \"Undo posted\" in Designs & videos.")
    log_activity(db, actor_id=user.id, action="marketing.item_deleted", entity_type="mk_client", entity_id=c.id,
                 details={"kind": i.kind, "date": i.done_on.isoformat(), "title": i.title}, ip_address=ip)
    db.delete(i)
    db.flush()


# ----------------------------------------------------------------------------- ad campaigns

def campaign_out(k: MkCampaign) -> dict:
    spent = Decimal(k.spent or 0)
    return {"id": k.id, "platform": k.platform, "platform_label": AD_PLATFORMS[k.platform], "name": k.name,
            "objective": k.objective, "budget": k.budget, "spent": k.spent, "start_date": k.start_date,
            "left": Decimal(k.budget or 0) - spent,  # v2.102: left to spend (negative = over budget)
            "end_date": k.end_date, "note": k.note, "month": k.month,
            "metrics": [{"id": m.id, "metric": m.metric, "target": m.target, "achieved": m.achieved,
                         "percent": (int(m.achieved / m.target * 100) if m.target else None),
                         "cost_per": (spent / m.achieved).quantize(Decimal("0.01")) if m.achieved else None}
                        for m in k.metrics]}


def save_campaign(db: Session, user: User, client_id: int, campaign_id: int | None, v: dict, *,
                  ip: str | None) -> MkCampaign:
    _require(user)
    c = _client(db, user, client_id)
    _need(c, user, "ads")
    k = db.get(MkCampaign, campaign_id) if campaign_id else MkCampaign(client_id=c.id, created_by_id=user.id)
    if campaign_id and (k is None or k.client_id != c.id):
        raise NotFoundError("Campaign not found.")
    plat = v.get("platform") or k.platform
    if plat not in AD_PLATFORMS:
        raise ServiceError("Choose Meta or Google.", field="platform")
    name = " ".join(str(v.get("name") or k.name or "").split())[:160]
    if len(name) < 2:
        raise ServiceError("Give the campaign a name.", field="name")
    k.platform, k.name = plat, name
    k.month = parse_month(v.get("month") or k.month)
    k.objective = (v.get("objective") or "").strip()[:160] or None
    k.budget, k.spent = _num(v.get("budget"), "budget"), _num(v.get("spent"), "spent")
    for f in ("start_date", "end_date"):
        val = v.get(f)
        setattr(k, f, date.fromisoformat(val) if isinstance(val, str) and val else (val or None))
    if k.start_date and k.end_date and k.end_date < k.start_date:
        raise ServiceError("The end date is before the start date.", field="end_date")
    k.note = (v.get("note") or "").strip()[:1000] or None
    if not campaign_id:
        db.add(k)
    db.flush()
    metrics = v.get("metrics") or []
    if len(metrics) > 20:
        raise ServiceError("Up to 20 results per campaign.", field="metrics")
    keep = []
    for pos, m in enumerate(metrics):
        label = " ".join(str(m.get("metric") or "").split())[:60]
        if not label:
            continue
        row = next((x for x in k.metrics if m.get("id") and x.id == m.get("id")), None) or MkMetric(campaign_id=k.id)
        row.metric, row.position = label, pos
        row.target = _num(m.get("target"), "target", allow_none=True)
        row.achieved = _num(m.get("achieved"), "achieved") or Decimal(0)
        if row not in k.metrics:
            k.metrics.append(row)
        keep.append(row)
    for x in list(k.metrics):
        if x not in keep:
            k.metrics.remove(x)
    db.flush()
    db.refresh(k)
    from app.services import marketing_funds as funds  # v2.44: funds consumed comes off the client's balance

    funds.sync_campaign(db, user, c, k)
    log_activity(db, actor_id=user.id, action="marketing.campaign_saved", entity_type="mk_client", entity_id=c.id,
                 details={"campaign": k.name, "platform": k.platform, "spent": str(k.spent)}, ip_address=ip)
    return k


def delete_campaign(db: Session, user: User, client_id: int, campaign_id: int, *, ip: str | None) -> None:
    _require(user)
    c = _client(db, user, client_id)
    _need(c, user, "ads")
    k = db.get(MkCampaign, campaign_id)
    if k is None or k.client_id != c.id:
        raise NotFoundError("Campaign not found.")
    log_activity(db, actor_id=user.id, action="marketing.campaign_deleted", entity_type="mk_client", entity_id=c.id,
                 details={"campaign": k.name, "spent": str(k.spent)}, ip_address=ip)
    from app.services import marketing_funds as funds  # v2.44: give the spend back to the balance

    funds.campaign_deleted(db, user, c, k.id)
    db.delete(k)
    db.flush()


# ----------------------------------------------------------------------------- views

def _progress(plan: MkPlan | None, items: list[MkItem]) -> list[dict]:
    out = []
    for k in ("post", "reel", "blog", "shoot"):
        planned = getattr(plan, k + "s") if plan else 0
        done = sum(1 for i in items if i.kind == k)
        if planned or done:
            out.append({"kind": k, "label": KINDS[k], "planned": planned, "done": done})
    seo = sum(1 for i in items if i.kind == "seo")
    if (plan and plan.seo_scope != "none") or seo:
        out.append({"kind": "seo", "label": "SEO work", "planned": None, "done": seo})
    return out


def _behind(progress: list[dict], month: date) -> bool:
    from app.services.order_production import base_today

    t = base_today()
    if month > month_of(t):
        return False
    if month < month_of(t):
        share = 1.0
    else:
        import calendar

        share = t.day / calendar.monthrange(t.year, t.month)[1]
    return any(p["planned"] and p["done"] < int(p["planned"] * share) for p in progress)


def dashboard(db: Session, user: User, month: date, *, person: int | None = None, q: str | None = None,
              low_funds: bool = False) -> dict:
    _require(user)
    stmt = _visible(select(MkClient), user).where(MkClient.is_active.is_(True))
    if person and is_boss(user):
        stmt = stmt.where(MkClient.id.in_(select(MkHandler.client_id).where(MkHandler.user_id == person)))
    if q and q.strip():
        stmt = stmt.where(func.lower(MkClient.name).like(f"%{q.strip().lower()[:60]}%"))
    clients = list(db.scalars(stmt.order_by(func.lower(MkClient.name))))
    ids = [c.id for c in clients]
    items: dict[int, list[MkItem]] = {}
    camps: dict[int, list[MkCampaign]] = {}
    if ids:
        for i in db.scalars(select(MkItem).where(MkItem.client_id.in_(ids), MkItem.month == month)):
            items.setdefault(i.client_id, []).append(i)
        for k in db.scalars(select(MkCampaign).where(MkCampaign.client_id.in_(ids), MkCampaign.month == month)):
            camps.setdefault(k.client_id, []).append(k)
    from app.services import marketing_funds as funds

    money = funds.balances(db, ids)
    rows = []
    for c in clients:
        plan = plan_for(db, c.id, month)
        prog = _progress(plan, items.get(c.id, []))
        cs = camps.get(c.id, [])
        rows.append(client_out(c) | {"has_plan": plan is not None, "progress": prog, "behind": _behind(prog, month),
                                     "campaigns": len(cs), "ad_spent": sum((k.spent for k in cs), Decimal(0)),
                                     "ad_budget": sum((k.budget for k in cs), Decimal(0)),
                                     "funds": money.get(c.id)})
    if low_funds:
        rows = [r for r in rows if r["funds"] and r["funds"]["low"]]
    return {"month": month, "clients": rows, "is_boss": is_boss(user), "me": user.id, "team": team(db, user),
            "low_funds": sum(1 for x in money.values() if x["low"])}


def client_month(db: Session, user: User, client_id: int, month: date) -> dict:
    _require(user)
    c = _client(db, user, client_id)
    plan = plan_for(db, c.id, month)
    its = list(db.scalars(select(MkItem).options(selectinload(MkItem.done_by))
                          .where(MkItem.client_id == c.id, MkItem.month == month)
                          .order_by(MkItem.done_on.desc(), MkItem.id.desc())))
    cs = list(db.scalars(select(MkCampaign).options(selectinload(MkCampaign.metrics))
                         .where(MkCampaign.client_id == c.id, MkCampaign.month == month).order_by(MkCampaign.id)))
    plans = list(db.scalars(select(MkPlan).where(MkPlan.client_id == c.id).order_by(MkPlan.effective_from.desc())))
    from app.services import marketing_funds as funds

    money = funds.balances(db, [c.id]).get(c.id)
    return {"client": client_out(c), "month": month, "plan": plan_out(plan), "funds": money, "progress": _progress(plan, its),
            "items": [item_out(i) for i in its], "campaigns": [campaign_out(k) for k in cs],
            "plan_history": [{"effective_from": p.effective_from, "summary": _plan_summary(p)} for p in plans],
            "can_manage": is_boss(user), "can_edit_client": is_boss(user) or bool(my_areas(c, user)), "my_areas": sorted(my_areas(c, user)), "areas": AREAS,
            "options": {"platforms": PLATFORMS, "seo_scopes": SEO_SCOPES, "ad_platforms": AD_PLATFORMS,
                        "metrics": METRIC_SUGGESTIONS, "kinds": KIND_ONE}}


def _plan_summary(p: MkPlan) -> str:
    bits = [f"{n} {lbl}" for n, lbl in ((p.posts, "posts"), (p.reels, "reels"), (p.blogs, "blogs"), (p.shoots, "shoots")) if n]
    if p.seo_scope != "none":
        bits.append(f"SEO {SEO_SCOPES[p.seo_scope]} ({len(p.keywords or [])} keywords)")
    if p.ads_platforms:
        bits.append("Ads: " + " + ".join(AD_PLATFORMS.get(x, x) for x in p.ads_platforms))
    return ", ".join(bits) or "Nothing planned"


# ----------------------------------------------------------------------------- v2.101: report for any period

def service_payments(db: Session, phone: str | None, start: date, end: date) -> dict:
    """Payments for our services (the client's Digital Marketing orders / bills), matched by phone, paid in the dates.
    Rejected payments are left out; pending ones are listed and marked."""
    from app.models import OrderPayment, SalesOrder
    from app.services.client_ledger import digits10
    from app.services.order_payments import MODES

    key = digits10(phone)
    if len(key) < 10:
        return {"linked": False, "rows": [], "total": Decimal(0)}
    tail = func.right(func.regexp_replace(SalesOrder.customer_phone, "[^0-9]", "", "g"), 10)
    q = (select(OrderPayment, SalesOrder).join(SalesOrder, SalesOrder.id == OrderPayment.order_id)
         .where(tail == key, SalesOrder.order_type == "digital", SalesOrder.stage != "cancelled",
                OrderPayment.status != "rejected", OrderPayment.paid_on >= start, OrderPayment.paid_on <= end)
         .order_by(OrderPayment.paid_on, OrderPayment.id))
    rows, total = [], Decimal(0)
    for pay, o in db.execute(q).all():
        total += pay.amount
        rows.append({"paid_on": pay.paid_on, "amount": pay.amount, "mode": MODES.get(pay.mode, pay.mode),
                     "reference": pay.reference, "order_code": o.order_code, "service": o.product,
                     "verified": pay.status == "verified"})
    return {"linked": True, "rows": rows, "total": total}


def client_period(db: Session, user: User, client_id: int, start: date, end: date) -> dict:
    """The client's report data for any dates: work done in the dates, deliverables of the months covered (plans
    added up), campaigns of those months, ad funds for the dates and service payments for the dates."""
    _require(user)
    c = _client(db, user, client_id)
    if end < start:
        start, end = end, start
    months: list[date] = []
    m = month_of(start)
    while m <= month_of(end) and len(months) < 36:
        months.append(m)
        m = date(m.year + (m.month == 12), m.month % 12 + 1, 1)
    its = list(db.scalars(select(MkItem).options(selectinload(MkItem.done_by))
                          .where(MkItem.client_id == c.id, MkItem.done_on >= start, MkItem.done_on <= end)
                          .order_by(MkItem.done_on, MkItem.id)))
    prog: dict[str, dict] = {}
    plan = None
    for m in months:
        plan = plan_for(db, c.id, m)
        for p in _progress(plan, [i for i in its if month_of(i.done_on) == m]):
            x = prog.setdefault(p["kind"], {"kind": p["kind"], "label": p["label"], "planned": None, "done": 0})
            if p["planned"] is not None:
                x["planned"] = (x["planned"] or 0) + p["planned"]
            x["done"] += p["done"]
    cs = list(db.scalars(select(MkCampaign).options(selectinload(MkCampaign.metrics))
                         .where(MkCampaign.client_id == c.id, MkCampaign.month.in_(months)).order_by(MkCampaign.month, MkCampaign.id)))
    from app.services import ad_accounts as ads
    from app.services import marketing_funds as funds

    fund = None
    a = funds.account(db, c, create=False)
    if a is not None:
        st = ads.statement(db, user, a.id, start=start, end=end, checked=True)
        per = st["period"]
        fund = {k: Decimal(per[k]) for k in ("opening", "paid", "spend", "fee", "closing")}
        fund["payments"] = [e for e in reversed(st["entries"]) if e["kind"] == "payment"]
        fund["fees"] = [e for e in reversed(st["entries"]) if e["kind"] == "fee"]
        fund["to_collect_now"] = Decimal(st["client"]["to_collect"])  # v2.102: till date, all entries
    budget = sum((Decimal(k.budget or 0) for k in cs), Decimal(0))
    camp_spent = sum((Decimal(k.spent or 0) for k in cs), Decimal(0))
    return {"client": client_out(c), "start": start, "end": end, "plan": plan_out(plan), "progress": list(prog.values()),
            "ad_budget": budget, "ad_spent": camp_spent, "ad_left": budget - camp_spent,  # v2.102
            "items": [item_out(i) for i in its], "campaigns": [campaign_out(k) for k in cs],
            "funds": fund, "service": service_payments(db, c.phone, start, end)}


def period_label(start: date, end: date) -> str:
    import calendar

    if start.day == 1 and end == date(start.year, start.month, calendar.monthrange(start.year, start.month)[1]):
        return start.strftime("%B %Y")
    if start.year == end.year:
        return f"{start:%d %b} – {end:%d %b %Y}"
    return f"{start:%d %b %Y} – {end:%d %b %Y}"


# ----------------------------------------------------------------------------- monthly report PDF

def report_pdf(db: Session, user: User, client_id: int, start: date, end: date) -> tuple[bytes, str]:
    """v2.101: for any dates (This month / Previous month / custom)."""
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_RIGHT
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    from app.models import BillingProfile
    from app.services.estimates import _fonts, _rs
    from app.services.order_pdf import PRINT_INK, PRINT_LINES, PRINT_MUTED

    data = client_period(db, user, client_id, start, end)
    c, plan = data["client"], data["plan"]
    start, end = data["start"], data["end"]
    font, bold = _fonts()
    rupee = "₹" if font.startswith("CT-") else "Rs. "
    prof = db.get(BillingProfile, "yce_network")
    seller = (prof.trade_name or prof.legal_name) if prof else "YCE Network"
    ink, muted = colors.HexColor(PRINT_INK), colors.HexColor(PRINT_MUTED)
    line, brand = colors.HexColor(PRINT_LINES), colors.HexColor("#1e3a8a")
    good, bad = colors.HexColor("#047857"), colors.HexColor("#b91c1c")

    def st(size=9, b=False, color=ink, align=0):
        return ParagraphStyle("s", fontName=bold if b else font, fontSize=size, leading=size * 1.35, textColor=color,
                              alignment=align)

    def para(txt, **kw):
        return Paragraph(escape(str(txt if txt is not None else "")).replace("\n", "<br/>"), st(**kw))

    def num(v) -> str:
        d = Decimal(v or 0)
        return f"{d:,.0f}" if d == d.to_integral() else f"{d:,.2f}"

    def table(rows, widths, header=True):
        t = Table(rows, colWidths=widths, repeatRows=1 if header else 0)
        style = [("VALIGN", (0, 0), (-1, -1), "TOP"), ("LINEBELOW", (0, 0), (-1, -1), 0.4, line),
                 ("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                 ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3)]
        if header:
            style.append(("BACKGROUND", (0, 0), (-1, 0), brand))
        t.setStyle(TableStyle(style))
        return t

    def head_row(*cells, right=(1, 2, 3)):
        return [para(x, size=8.5, b=True, color=colors.white, align=TA_RIGHT if i in right else 0)
                for i, x in enumerate(cells)]

    buf = io.BytesIO()
    title_month = period_label(start, end)
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=14 * mm, rightMargin=14 * mm, topMargin=12 * mm,
                            bottomMargin=14 * mm, title=f"Report — {c['name']} — {title_month}", author=seller)
    W = A4[0] - 28 * mm
    story = []
    lines = [para(seller, size=15, b=True, color=brand)]
    if prof:
        lines.append(para(prof.address, size=8.5))
        contact = " · ".join(x for x in (f"Ph: {prof.phone}" if prof.phone else None, prof.email) if x)
        if contact:
            lines.append(para(contact, size=8.5))
    head = Table([[lines, para(f"REPORT\n{title_month}", size=13, b=True, color=brand, align=TA_RIGHT)]],
                 colWidths=[W - 60 * mm, 60 * mm])
    head.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                              ("LINEBELOW", (0, 0), (-1, 0), 1.2, brand), ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]))
    story += [head, Spacer(1, 4 * mm)]
    who = [para("Client", size=8, color=muted), para(c["name"], size=11, b=True)]
    for x in (c["business"], c["city"]):
        if x:
            who.append(para(x, size=9))
    story += [Table([[who]], colWidths=[W]), Spacer(1, 4 * mm)]

    # deliverables
    story.append(para("Deliverables", size=11, b=True, color=brand))
    story.append(Spacer(1, 1.5 * mm))
    rows = [head_row("Work", "Planned", "Done", "Status")]
    for p in data["progress"]:
        planned = p["planned"]
        ok = planned is None or p["done"] >= planned
        status = "Done" if planned and p["done"] >= planned else ("—" if planned is None else f"{planned - p['done']} pending")
        rows.append([para(p["label"], size=9.5, b=True), para(planned if planned is not None else "—", size=9.5, align=TA_RIGHT),
                     para(p["done"], size=9.5, align=TA_RIGHT),
                     para(status, size=9, color=good if ok else bad, align=TA_RIGHT)])
    if len(rows) == 1:
        rows.append([para("No deliverables recorded in these dates.", size=9, color=muted), "", "", ""])
    story += [table(rows, [W - 90 * mm, 30 * mm, 30 * mm, 30 * mm]), Spacer(1, 2 * mm)]
    if plan and plan["platforms"]:
        story.append(para("Platforms: " + ", ".join(plan["platforms"]), size=8.5, color=muted))
    story.append(Spacer(1, 4 * mm))

    # work log
    if data["items"]:
        story.append(para("Work done", size=11, b=True, color=brand))
        story.append(Spacer(1, 1.5 * mm))
        rows = [head_row("Date", "Work", "Platform", "Details", right=())]
        for i in sorted(data["items"], key=lambda x: (x["done_on"], x["id"])):
            det = " — ".join(x for x in (i["title"], i["link"]) if x) or (i["note"] or "")
            rows.append([para(i["done_on"].strftime("%d %b"), size=8.5), para(i["kind_label"], size=8.5),
                         para(i["platform"] or "", size=8.5), para(det, size=8)])
        t = table(rows, [20 * mm, 24 * mm, 28 * mm, W - 72 * mm])
        story += [t, Spacer(1, 4 * mm)]

    # SEO
    if plan and plan["seo_scope"] != "none":
        story.append(para(f"SEO — {plan['seo_label']}", size=11, b=True, color=brand))
        story.append(Spacer(1, 1.5 * mm))
        story.append(para("Keywords: " + (", ".join(plan["keywords"]) or "—"), size=9))
        story.append(Spacer(1, 4 * mm))

    # ads
    if data["campaigns"]:
        story.append(para("Ads", size=11, b=True, color=brand))
        story.append(Spacer(1, 1.5 * mm))
        for k in data["campaigns"]:
            title = f"{k['platform_label']} — {k['name']}" + (f" (objective: {k['objective']})" if k["objective"] else "")
            story.append(para(title, size=9.5, b=True))
            left = Decimal(k["left"])
            story.append(para(f"Budget {_rs(k['budget'], rupee)} · Spent {_rs(k['spent'], rupee)} · "
                              + (f"Left to spend {_rs(left, rupee)}" if left >= 0 else f"Over budget by {_rs(-left, rupee)}"),
                              size=8.5, color=muted if left >= 0 else bad))
            story.append(Spacer(1, 1 * mm))
            rows = [head_row("Result", "Target", "Achieved", "Cost per result")]
            for m in k["metrics"]:
                ok = m["target"] is None or Decimal(m["achieved"]) >= Decimal(m["target"])
                rows.append([para(m["metric"], size=9), para(num(m["target"]) if m["target"] is not None else "—", size=9, align=TA_RIGHT),
                             para(num(m["achieved"]), size=9, b=True, color=good if ok else bad, align=TA_RIGHT),
                             para(_rs(m["cost_per"], rupee) if m["cost_per"] else "—", size=9, align=TA_RIGHT)])
            if len(rows) > 1:
                story.append(table(rows, [W - 105 * mm, 30 * mm, 35 * mm, 40 * mm]))
            story.append(Spacer(1, 3 * mm))
        total_spent = sum((Decimal(k["spent"]) for k in data["campaigns"]), Decimal(0))
        story.append(para(f"Total ad spend (campaigns): {_rs(total_spent, rupee)}", size=9.5, b=True))

    # v2.102 (Boss, 29 Dec 2026): ad money for the dates — budget / spent / left to spend, and what the client still
    # owes for what was actually spent after their payments. Our fee is billed separately.
    fm = data["funds"]
    if fm and (fm["paid"] or fm["spend"] or fm["fee"] or fm["to_collect_now"] or data["ad_budget"]):
        def owe(v: Decimal) -> str:
            return _rs(v, rupee) if v > 0 else (f"Advance {_rs(-v, rupee)}" if v < 0 else f"{rupee}0.00")

        story += [Spacer(1, 4 * mm), para("Ad account", size=11, b=True, color=brand), Spacer(1, 1.5 * mm)]
        rows = [head_row("", "Amount", right=(1,))]
        period_owe = fm["spend"] - fm["paid"]
        for label, v, b, red in (("Ad budget (ads in these dates)", _rs(data["ad_budget"], rupee), False, False),
                                 ("Spent", _rs(fm["spend"], rupee), False, False),
                                 ("Left to spend", _rs(data["ad_left"], rupee) if data["ad_left"] >= 0
                                  else f"Over budget by {_rs(-data['ad_left'], rupee)}", False, data["ad_left"] < 0),
                                 ("Received from you for ads", _rs(fm["paid"], rupee), False, False),
                                 ("To collect for these dates (spent − received)", owe(period_owe), False, period_owe > 0),
                                 ("Total to collect till date", owe(fm["to_collect_now"]), True, fm["to_collect_now"] > 0)):
            rows.append([para(label, size=9.5, b=b), para(v, size=9.5, b=b, align=TA_RIGHT, color=bad if red else ink)])
        story.append(table(rows, [W - 60 * mm, 60 * mm]))
        story += [Spacer(1, 4 * mm), para("Ad funds received from you", size=11, b=True, color=brand), Spacer(1, 1.5 * mm)]
        rows = [head_row("Date", "Mode", "Reference", "Amount", right=(3,))]
        for e in fm["payments"]:
            rows.append([para(date.fromisoformat(e["entry_date"]).strftime("%d %b %Y"), size=9),
                         para(e["mode_label"] or "", size=9), para(e["reference"] or "", size=8.5),
                         para(_rs(Decimal(e["amount"]), rupee), size=9, align=TA_RIGHT)])
        if len(rows) == 1:
            rows.append([para("Nothing received for ads in these dates.", size=9, color=muted), "", "", ""])
        else:
            rows.append([para("Total", size=9.5, b=True), "", "", para(_rs(fm["paid"], rupee), size=9.5, b=True, align=TA_RIGHT)])
        story.append(table(rows, [30 * mm, 35 * mm, W - 105 * mm, 40 * mm]))
        if fm["fees"]:
            story += [Spacer(1, 4 * mm), para("Our fee (billed separately)", size=11, b=True, color=brand), Spacer(1, 1.5 * mm)]
            rows = [head_row("Date", "For", "Amount", right=(2,))]
            for e in fm["fees"]:
                rows.append([para(date.fromisoformat(e["entry_date"]).strftime("%d %b %Y"), size=9),
                             para(e["description"] or e["note"] or "Our fee", size=9),
                             para(_rs(Decimal(e["amount"]), rupee), size=9, align=TA_RIGHT)])
            rows.append([para("Total", size=9.5, b=True), "", para(_rs(fm["fee"], rupee), size=9.5, b=True, align=TA_RIGHT)])
            story.append(table(rows, [30 * mm, W - 70 * mm, 40 * mm]))

    # v2.101: payments for our services (Digital Marketing orders / bills)
    sv = data["service"]
    story += [Spacer(1, 4 * mm), para("Service payments received from you", size=11, b=True, color=brand), Spacer(1, 1.5 * mm)]
    rows = [head_row("Date", "For", "Mode", "Reference", "Amount", right=(4,))]
    for r in sv["rows"]:
        rows.append([para(r["paid_on"].strftime("%d %b %Y"), size=9), para(f"{r['service']} ({r['order_code']})", size=8.5),
                     para(r["mode"], size=9), para((r["reference"] or "") + ("" if r["verified"] else " · being checked"), size=8.5),
                     para(_rs(r["amount"], rupee), size=9, align=TA_RIGHT)])
    if not sv["rows"]:
        rows.append([para("No service payments in these dates." if sv["linked"] else
                          "Add the client's phone number to show their service payments.", size=9, color=muted), "", "", "", ""])
    else:
        rows.append([para("Total", size=9.5, b=True), "", "", "", para(_rs(sv["total"], rupee), size=9.5, b=True, align=TA_RIGHT)])
    story.append(table(rows, [26 * mm, W - 128 * mm, 28 * mm, 40 * mm, 34 * mm]))

    doc.build(story)
    safe = "".join(ch for ch in c["name"] if ch.isalnum() or ch in " -_").strip() or "client"
    return buf.getvalue(), f"{safe} - report {title_month}.pdf"
