"""HTTP API and web app of the platform (FastAPI).

Run: `python -m real_estate_ai.platform` (see docs/PLATFORM.md). The app seeds a synthetic coastal
market on first start so that every feature works offline; real sources are connected through
the connectors and the portal's own ads.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import time
from collections import defaultdict, deque
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from statistics import median
from typing import Literal

import httpx
from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import advisor, costs, nlsearch, rules
from .avm import AVM, GROUPS
from .catalog import CONDITIONS, PLOT_TYPES, PROPERTY_TYPES, UTILITIES, ZONING
from .connectors import BY_ID as SOURCE_BY_ID
from .connectors import SOURCES, Fetcher, PolicyError, extract_listing
from .connectors.official import lookup_parcel
from .deals import rank_deals, score_offer
from .geo import BY_SLUG, LOCALITIES, distance_to_sea_m, nearest_locality
from .seed import AS_OF, generate_market
from .store import Store, now_iso

STATIC = Path(__file__).resolve().parent.parent / "web" / "static"
SESSION_DAYS = 14
NOTICE_REASONS = {"illegal": "Treść niezgodna z prawem", "scam": "Podejrzenie oszustwa", "misleading": "Wprowadzające w błąd informacje lub zdjęcia",
                  "personal_data": "Dane osobowe bez zgody", "duplicate": "Duplikat lub nieaktualne", "other": "Inne"}


# ---------- request bodies ----------
class Subject(BaseModel):
    property_type: str
    area_m2: float = Field(gt=0, le=1_000_000)
    locality: str | None = None
    lat: float | None = Field(default=None, ge=53.5, le=55.0)
    lon: float | None = Field(default=None, ge=14.0, le=20.0)
    distance_to_sea_m: float | None = Field(default=None, ge=0, le=60_000)
    condition: str | None = None
    year_built: int | None = Field(default=None, ge=1800, le=2030)
    rooms: int | None = Field(default=None, ge=1, le=30)
    features: dict = Field(default_factory=dict)
    parcel_id: str | None = Field(default=None, max_length=80)
    asking_price: float | None = Field(default=None, gt=0)


class PurchaseIn(BaseModel):
    price: float = Field(gt=0)
    property_type: str = "apartment"
    market: Literal["secondary", "primary"] = "secondary"
    first_home: bool = False
    mortgage: bool = False
    agent_pct: float = Field(default=0, ge=0, le=10)


class SaleIn(BaseModel):
    acquired_on: date
    sold_on: date
    sale_price: float = Field(gt=0)
    acquisition_cost: float = Field(ge=0)
    improvements: float = Field(default=0, ge=0)
    sale_costs: float = Field(default=0, ge=0)
    own_housing_spend: float = Field(default=0, ge=0)


class AskIn(BaseModel):
    question: str = Field(min_length=2, max_length=1500)
    listing_id: str | None = None
    subject: Subject | None = None


class UrlIn(BaseModel):
    url: str = Field(max_length=2000)


class AuthIn(BaseModel):
    email: str = Field(min_length=5, max_length=200, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    password: str = Field(min_length=10, max_length=200)
    name: str = Field(default="", max_length=100)
    accept_terms: bool = False
    marketing_consent: bool = False


class AdIn(BaseModel):
    property_type: str
    title: str = Field(max_length=200)
    description: str = Field(max_length=8000)
    locality: str
    lat: float | None = Field(default=None, ge=53.5, le=55.0)
    lon: float | None = Field(default=None, ge=14.0, le=20.0)
    area_m2: float = Field(gt=0)
    plot_area_m2: float | None = None
    rooms: int | None = None
    floor: int | None = None
    year_built: int | None = None
    condition: str | None = None
    price_pln: float = Field(gt=0)
    features: dict = Field(default_factory=dict)
    energy: dict = Field(default_factory=dict)
    seller: dict = Field(default_factory=dict)
    kw: str | None = None
    photos_edited: bool = False
    photos_edited_disclosed: bool = False


class PriceIn(BaseModel):
    price_pln: float = Field(gt=0)


class NoticeIn(BaseModel):
    reason: str
    explanation: str = Field(min_length=10, max_length=3000)
    email: str | None = Field(default=None, max_length=200)
    good_faith: bool = False


class DecisionIn(BaseModel):
    action: Literal["keep", "block"]
    statement: str = Field(min_length=10, max_length=3000)


class SearchSave(BaseModel):
    query: str = Field(max_length=300)


# ---------- helpers ----------
def _hash_password(password: str, salt: bytes | None = None) -> str:
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=2 ** 14, r=8, p=1, dklen=32)
    return f"scrypt${salt.hex()}${digest.hex()}"


def _check_password(password: str, stored: str) -> bool:
    _, salt, digest = stored.split("$")
    return hmac.compare_digest(_hash_password(password, bytes.fromhex(salt)), stored)


class RateLimiter:
    def __init__(self):
        self.hits: dict[str, deque] = defaultdict(deque)

    def check(self, key: str, limit: int, per_s: float) -> None:
        q, now = self.hits[key], time.monotonic()
        while q and now - q[0] > per_s:
            q.popleft()
        if len(q) >= limit:
            raise HTTPException(429, "Za dużo prób, spróbuj za chwilę.")
        q.append(now)


def create_app(db_path: str | None = None, *, seed_market: bool = True, fetcher: Fetcher | None = None,
               admin_emails: tuple[str, ...] | None = None, secure_cookies: bool | None = None) -> FastAPI:
    store = Store(db_path or os.environ.get("REAI_DB", ":memory:"))
    if seed_market and store.count() == 0:
        generate_market(store)
    admins = set(admin_emails if admin_emails is not None else filter(None, os.environ.get("REAI_ADMIN_EMAILS", "").split(",")))
    secure = secure_cookies if secure_cookies is not None else os.environ.get("REAI_SECURE_COOKIES", "1") == "1"
    fetch = fetcher or Fetcher()
    limiter = RateLimiter()
    state = {"avm": None, "version": -1}

    app = FastAPI(title="Real Estate AI Lab — Wybrzeże", version="0.2.0", docs_url="/api/docs", redoc_url=None)

    def avm() -> AVM:
        version = store.count()
        if state["avm"] is None or state["version"] != version:
            state["avm"] = AVM(store.listings("price_kind='asking' AND status IN ('active','sold')"), store.listings("price_kind='transaction'"))
            state["version"] = version
        return state["avm"]

    @app.middleware("http")
    async def security(request: Request, call_next):
        if request.method in ("POST", "PUT", "PATCH", "DELETE") and request.url.path.startswith("/api/"):
            if request.headers.get("x-requested-with") != "reai":      # CSRF: custom header needs same origin
                return JSONResponse({"detail": "Brak nagłówka X-Requested-With."}, status_code=403)
        response = await call_next(request)
        response.headers["Content-Security-Policy"] = ("default-src 'self'; img-src 'self' data: https://*.tile.openstreetmap.org; "
                                                       "style-src 'self'; script-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Permissions-Policy"] = "geolocation=(self), camera=(), microphone=()"
        response.headers["X-Frame-Options"] = "DENY"
        return response

    def current_user(request: Request) -> dict | None:
        token = request.cookies.get("session")
        if not token:
            return None
        row = store.one("SELECT u.*, s.expires_at FROM sessions s JOIN users u ON u.id = s.user_id WHERE s.token_hash = ?",
                        (hashlib.sha256(token.encode()).hexdigest(),))
        if not row or row["expires_at"] < now_iso():
            return None
        return row

    def require_user(request: Request) -> dict:
        user = current_user(request)
        if not user:
            raise HTTPException(401, "Zaloguj się.")
        return user

    def require_admin(user: dict = Depends(require_user)) -> dict:
        if user["role"] != "admin":
            raise HTTPException(403, "Tylko moderator.")
        return user

    def public(listing: dict) -> dict:
        out = {k: v for k, v in listing.items() if k not in ("owner_id",)}
        out["type_label"] = PROPERTY_TYPES[listing["property_type"]]["label"]
        out["locality_name"] = BY_SLUG[listing["locality"]].name
        out["per_m2"] = round(listing["price_pln"] / listing["area_m2"])
        seller = listing.get("seller") or {}
        out["seller"] = {k: seller.get(k) for k in ("type", "name", "address", "nip", "contact", "developer", "price_list_url") if seller.get(k)}
        return out

    # ---------- reference data ----------
    @app.get("/api/meta")
    def meta():
        return {"property_types": {k: v["label"] for k, v in PROPERTY_TYPES.items()}, "plot_types": sorted(PLOT_TYPES),
                "localities": [{"slug": l.slug, "name": l.name, "lat": l.lat, "lon": l.lon, "county": l.county, "voivodeship": l.voivodeship} for l in LOCALITIES],
                "conditions": CONDITIONS, "zoning": ZONING, "utilities": UTILITIES, "notice_reasons": NOTICE_REASONS,
                "model": avm().summary(), "as_of": AS_OF.isoformat(),
                "sources": [s.__dict__ for s in SOURCES], "counts": {"offers": store.count("price_kind='asking' AND status='active'"),
                                                                       "transactions": store.count("price_kind='transaction'")}}

    # ---------- search ----------
    @app.get("/api/search")
    def search(q: str = "", property_type: str | None = None, locality: str | None = None, min_price: float | None = None,
               max_price: float | None = None, min_area: float | None = None, max_area: float | None = None,
               max_sea_m: float | None = None, deals_only: bool = False, sort: str = "score", page: int = 1, per_page: int = 24):
        parsed = nlsearch.parse(q) if q.strip() else {"filters": {}, "understood": []}
        f = dict(parsed["filters"])
        for key, value in (("property_type", property_type), ("locality", locality), ("min_price", min_price), ("max_price", max_price),
                           ("min_area", min_area), ("max_area", max_area), ("max_sea_m", max_sea_m)):
            if value not in (None, ""):
                f[key] = value
        if deals_only:
            f["deals_only"] = True
        if sort and "sort" not in parsed["filters"]:
            f["sort"] = sort
        where, params = ["price_kind='asking'", "status='active'"], []
        for key, sql in (("property_type", "property_type = ?"), ("locality", "locality = ?"), ("min_price", "price_pln >= ?"),
                         ("max_price", "price_pln <= ?"), ("min_area", "area_m2 >= ?"), ("max_area", "area_m2 <= ?"),
                         ("max_sea_m", "distance_to_sea_m <= ?"), ("min_rooms", "rooms >= ?"), ("max_rooms", "rooms <= ?"), ("condition", "condition = ?")):
            if key in f:
                where.append(sql); params.append(f[key])
        rows = store.listings(" AND ".join(where), params)
        if f.get("sea_view"):
            rows = [r for r in rows if r["features"].get("sea_view")]
        if f.get("zoning"):
            rows = [r for r in rows if r["features"].get("zoning") == f["zoning"]]
        if f.get("min_utilities"):
            rows = [r for r in rows if len(r["features"].get("utilities") or []) >= f["min_utilities"]]
        model, histories = avm(), store.histories()
        scored = [(r, score_offer(model, r, histories.get(r["id"]), as_of=AS_OF)) for r in rows]
        if f.get("deals_only"):
            scored = [t for t in scored if t[1]["label"] in ("okazja", "dobra cena")]
        key = {"price": lambda t: t[0]["price_pln"], "price_per_m2": lambda t: t[0]["price_pln"] / t[0]["area_m2"],
               "newest": lambda t: t[0]["first_seen"], "score": lambda t: -t[1]["score"]}.get(f.get("sort"), lambda t: -t[1]["score"])
        scored.sort(key=key, reverse=f.get("sort") == "newest")
        per_page = max(1, min(60, per_page))
        start = (max(1, page) - 1) * per_page
        return {"total": len(scored), "page": page, "per_page": per_page, "filters": f, "understood": parsed["understood"],
                "items": [{**public(r), "deal": d} for r, d in scored[start:start + per_page]],
                "points": [{"id": r["id"], "lat": r["lat"], "lon": r["lon"], "label": d["label"], "price": r["price_pln"]} for r, d in scored[:800]]}

    @app.get("/api/listings/{listing_id}")
    def listing(listing_id: str):
        row = store.listing(listing_id)
        if not row or row["status"] == "blocked":
            raise HTTPException(404, "Nie ma takiego ogłoszenia.")
        model = avm()
        out = public(row)
        out["history"] = store.history(listing_id)
        if row["price_kind"] == "asking":
            out["deal"] = score_offer(model, row, [(h["on_date"], h["price_pln"]) for h in out["history"]], as_of=AS_OF)
        out["valuation"] = model.value(row).__dict__
        out["checklist"] = advisor.checklist(row)
        out["transactions_nearby"] = _transactions(row["locality"], row["property_type"])
        out["purchase_costs"] = costs.purchase_costs(row["price_pln"], property_type=row["property_type"])
        return out

    def _transactions(locality: str, kind: str, limit: int = 8) -> list[dict]:
        rows = store.listings("price_kind='transaction' AND locality=? AND property_type=? ORDER BY observed_on DESC LIMIT ?", (locality, kind, limit))
        return [{"id": r["id"], "date": r["observed_on"], "price_pln": r["price_pln"], "area_m2": r["area_m2"], "per_m2": round(r["price_pln"] / r["area_m2"]),
                 "distance_to_sea_m": r["distance_to_sea_m"], "source": r["source"]} for r in rows]

    @app.get("/api/deals")
    def deals(locality: str | None = None, property_type: str | None = None, limit: int = 24):
        where, params = ["price_kind='asking'", "status='active'"], []
        if locality:
            where.append("locality=?"); params.append(locality)
        if property_type:
            where.append("property_type=?"); params.append(property_type)
        ranked = rank_deals(avm(), store.listings(" AND ".join(where), params), store.histories(), as_of=AS_OF, limit=max(1, min(60, limit)))
        return {"items": [{**{k: v for k, v in d.items() if k != "listing"}, "listing": public(d["listing"])} for d in ranked]}

    @app.get("/api/market/{locality}")
    def market(locality: str):
        if locality not in BY_SLUG:
            raise HTTPException(404, "Nieznana miejscowość.")
        out = {"locality": BY_SLUG[locality].name, "types": {}}
        for kind in PROPERTY_TYPES:
            ask = [r["price_pln"] / r["area_m2"] for r in store.listings("price_kind='asking' AND status='active' AND locality=? AND property_type=?", (locality, kind))]
            tx = store.listings("price_kind='transaction' AND locality=? AND property_type=?", (locality, kind))
            if not ask and not tx:
                continue
            quarters: dict[str, list[float]] = defaultdict(list)
            for r in tx:
                d = date.fromisoformat(r["observed_on"])
                quarters[f"{d.year}-Q{(d.month - 1) // 3 + 1}"].append(r["price_pln"] / r["area_m2"])
            out["types"][kind] = {"label": PROPERTY_TYPES[kind]["label"], "offers": len(ask), "transactions": len(tx),
                                  "asking_median_m2": round(median(ask)) if ask else None,
                                  "transaction_median_m2": round(median([r["price_pln"] / r["area_m2"] for r in tx])) if tx else None,
                                  "quarters": {q: {"n": len(v), "median_m2": round(median(v))} for q, v in sorted(quarters.items())}}
        return out

    # ---------- valuation ----------
    @app.post("/api/valuation")
    def valuation(s: Subject):
        p = s.model_dump()
        parcel = None
        if s.parcel_id:
            try:
                found = lookup_parcel(fetch, s.parcel_id)
            except (httpx.HTTPError, LookupError, ValueError) as error:
                raise HTTPException(502, f"Nie udało się pobrać działki z ULDK: {error}")
            parcel = found.__dict__
            p.update(lat=found.lat, lon=found.lon)
            if s.property_type in PLOT_TYPES:
                p["area_m2"] = found.area_m2
        if p.get("lat") is not None and p.get("locality") is None:
            p["locality"] = nearest_locality(p["lat"], p["lon"]).slug
        if p.get("property_type") not in PROPERTY_TYPES:
            raise HTTPException(422, "Nieznany typ nieruchomości.")
        if not p.get("locality") or p["locality"] not in BY_SLUG:
            raise HTTPException(422, "Wybierz miejscowość albo podaj współrzędne lub numer działki.")
        try:
            v = avm().value(p)
        except ValueError as error:
            raise HTTPException(422, str(error))
        out = {"valuation": v.__dict__, "parcel": parcel, "checklist": advisor.checklist({**p, "distance_to_sea_m": p.get("distance_to_sea_m") or distance_to_sea_m(BY_SLUG[p["locality"]].lat, BY_SLUG[p["locality"]].lon)}),
               "transactions_nearby": _transactions(p["locality"], p["property_type"]),
               "sale_costs_hint": "Sprzedaż przed upływem 5 lat od końca roku nabycia: PIT 19% od dochodu (kalkulator podatku)."}
        if s.asking_price:
            gap = s.asking_price / v.mid_pln - 1
            out["asking_check"] = {"gap_pct": round(100 * gap, 1),
                                   "verdict": "powyżej przedziału" if s.asking_price > v.high_pln else "poniżej przedziału" if s.asking_price < v.low_pln else "w przedziale rynkowym"}
        return out

    # ---------- costs, process, advisor ----------
    @app.post("/api/costs/purchase")
    def purchase(body: PurchaseIn):
        return costs.purchase_costs(body.price, property_type=body.property_type, market=body.market, first_home=body.first_home,
                                    mortgage=body.mortgage, agent_pct=body.agent_pct)

    @app.post("/api/costs/sale")
    def sale(body: SaleIn):
        if body.sold_on < body.acquired_on:
            raise HTTPException(422, "Data sprzedaży przed datą nabycia.")
        return costs.sale_tax(**body.model_dump())

    @app.get("/api/process")
    def process():
        return advisor.PROCESS

    @app.post("/api/advisor")
    def ask(body: AskIn, request: Request):
        limiter.check("ask:" + (request.client.host if request.client else "?"), 30, 60)
        context: dict = {}
        if body.listing_id:
            row = store.listing(body.listing_id)
            if row:
                v = avm().value(row)
                context = {"property_type": row["property_type"], "locality": row["locality"], "distance_to_sea_m": row["distance_to_sea_m"],
                           "price_pln": row["price_pln"], "area_m2": row["area_m2"], "valuation": {"mid_pln": v.mid_pln, "low_pln": v.low_pln, "high_pln": v.high_pln}}
        elif body.subject:
            context = body.subject.model_dump(exclude_none=True)
        return advisor.answer(body.question, context)

    # ---------- sources ----------
    @app.get("/api/sources")
    def sources():
        return {"sources": [s.__dict__ for s in SOURCES], "policy": "Portale ogłoszeniowe tylko przez API partnerskie na podstawie umowy; robot tylko z listy dozwolonych domen i zgodnie z robots.txt."}

    @app.post("/api/sources/analyze")
    def analyze(body: UrlIn, request: Request):
        limiter.check("url:" + (request.client.host if request.client else "?"), 10, 60)
        try:
            r = fetch.get(body.url)
        except PolicyError as error:
            raise HTTPException(422, str(error))
        except httpx.HTTPError as error:
            raise HTTPException(502, f"Nie udało się pobrać strony: {error.__class__.__name__}")
        if r.status_code != 200 or "html" not in r.headers.get("content-type", "html"):
            raise HTTPException(502, f"Strona zwróciła {r.status_code}.")
        facts = extract_listing(r.text, body.url)
        result = {"facts": facts, "stored": False, "note": "Analiza jednorazowa na żądanie; platforma nie kopiuje treści ani zdjęć ogłoszenia."}
        kind = _guess_type(facts.get("title", ""))
        if kind and facts.get("area_m2") and facts.get("locality"):
            v = avm().value({"property_type": kind, "area_m2": facts["area_m2"], "locality": facts["locality"], "lat": facts.get("lat"), "lon": facts.get("lon")})
            result["valuation"] = v.__dict__
            if facts.get("price_pln"):
                result["gap_pct"] = round(100 * (facts["price_pln"] / v.mid_pln - 1), 1)
        result["property_type"] = kind
        return result

    # ---------- accounts (RODO) ----------
    @app.post("/api/auth/register")
    def register(body: AuthIn, request: Request, response: Response):
        limiter.check("auth:" + (request.client.host if request.client else "?"), 10, 300)
        if not body.accept_terms:
            raise HTTPException(422, "Zaakceptuj regulamin i politykę prywatności.")
        email = body.email.strip().lower()
        if store.one("SELECT id FROM users WHERE email = ?", (email,)):
            raise HTTPException(409, "Konto z tym adresem już istnieje.")
        role = "admin" if email in admins else "user"
        cur = store.execute("INSERT INTO users (email, name, password, role, created_at, marketing_consent) VALUES (?,?,?,?,?,?)",
                            (email, body.name.strip() or email.split("@")[0], _hash_password(body.password), role, now_iso(), int(body.marketing_consent)))
        _login(response, cur.lastrowid)
        store.audit(email, "register", {"marketing_consent": body.marketing_consent})
        return {"ok": True, "role": role}

    def _login(response: Response, user_id: int) -> None:
        token = secrets.token_urlsafe(32)
        expires = (datetime.now(timezone.utc) + timedelta(days=SESSION_DAYS)).replace(microsecond=0).isoformat()
        store.execute("INSERT INTO sessions VALUES (?,?,?)", (hashlib.sha256(token.encode()).hexdigest(), user_id, expires))
        response.set_cookie("session", token, max_age=SESSION_DAYS * 86400, httponly=True, samesite="strict", secure=secure, path="/")

    @app.post("/api/auth/login")
    def login(body: AuthIn, request: Request, response: Response):
        limiter.check("auth:" + (request.client.host if request.client else "?"), 10, 300)
        user = store.one("SELECT * FROM users WHERE email = ?", (body.email.strip().lower(),))
        if not user or not _check_password(body.password, user["password"]):
            raise HTTPException(401, "Nieprawidłowy e-mail lub hasło.")
        _login(response, user["id"])
        return {"ok": True, "role": user["role"]}

    @app.post("/api/auth/logout")
    def logout(request: Request, response: Response):
        token = request.cookies.get("session")
        if token:
            store.execute("DELETE FROM sessions WHERE token_hash = ?", (hashlib.sha256(token.encode()).hexdigest(),))
        response.delete_cookie("session", path="/")
        return {"ok": True}

    @app.get("/api/me")
    def me(request: Request):
        user = current_user(request)
        return {"user": None} if not user else {"user": {k: user[k] for k in ("email", "name", "role", "created_at", "marketing_consent")}}

    @app.get("/api/me/export")
    def export(user: dict = Depends(require_user)):
        data = {"account": {k: user[k] for k in ("email", "name", "role", "created_at", "marketing_consent")},
                "ads": [public(r) for r in store.listings("owner_id = ?", (user["id"],))],
                "saved_searches": store.all("SELECT query, filters, created_at FROM saved_searches WHERE user_id = ?", (user["id"],))}
        return JSONResponse(data, headers={"Content-Disposition": "attachment; filename=moje-dane.json"})

    @app.delete("/api/me")
    def delete_me(response: Response, user: dict = Depends(require_user)):
        for row in store.listings("owner_id = ?", (user["id"],)):
            store.set_status(row["id"], "withdrawn")
        store.execute("UPDATE listings SET seller = '{}', owner_id = NULL WHERE owner_id = ?", (user["id"],))
        store.execute("DELETE FROM users WHERE id = ?", (user["id"],))
        store.audit("system", "account_deleted", {"user_id": user["id"]})
        response.delete_cookie("session", path="/")
        return {"ok": True}

    # ---------- portal: ads ----------
    @app.post("/api/ads")
    def create_ad(body: AdIn, user: dict = Depends(require_user)):
        ad = body.model_dump()
        errors, warnings = rules.validate_ad(ad)
        if errors:
            raise HTTPException(422, {"errors": errors, "warnings": warnings})
        loc = BY_SLUG[ad["locality"]]
        lat, lon = ad.get("lat") or loc.lat, ad.get("lon") or loc.lon
        row = {**{k: ad.get(k) for k in ("property_type", "title", "description", "locality", "area_m2", "plot_area_m2", "rooms", "floor",
                                          "year_built", "condition", "price_pln", "features", "energy", "seller")},
               "id": "ad-" + secrets.token_hex(6), "source": "portal", "price_kind": "asking", "lat": lat, "lon": lon,
               "distance_to_sea_m": round(distance_to_sea_m(lat, lon)), "observed_on": AS_OF.isoformat() if os.environ.get("REAI_FIXED_DATE") else date.today().isoformat(),
               "owner_id": user["id"], "synthetic": False}
        row["features"] = {**row["features"], **({"kw": ad["kw"]} if ad.get("kw") else {}), **({"staged_photos": True} if ad.get("photos_edited") else {})}
        v = avm().value(row)
        flags = rules.moderation_flags(ad, v.mid_pln)
        row["status"] = "draft" if flags else "active"
        store.put_listing(row, [(row["observed_on"], row["price_pln"])])
        store.audit(user["email"], "ad_created", {"id": row["id"], "flags": flags})
        return {"id": row["id"], "status": row["status"], "warnings": warnings, "moderation": flags, "valuation": v.__dict__,
                "message": "Ogłoszenie czeka na moderatora." if flags else "Ogłoszenie opublikowane."}

    @app.get("/api/me/ads")
    def my_ads(user: dict = Depends(require_user)):
        return {"items": [public(r) for r in store.listings("owner_id = ? ORDER BY first_seen DESC", (user["id"],))]}

    @app.patch("/api/ads/{ad_id}/price")
    def change_price(ad_id: str, body: PriceIn, user: dict = Depends(require_user)):
        row = store.listing(ad_id)
        if not row or row["owner_id"] != user["id"]:
            raise HTTPException(404, "Nie ma takiego ogłoszenia.")
        today = date.today().isoformat()
        store.execute("UPDATE listings SET price_pln = ?, observed_on = ? WHERE id = ?", (body.price_pln, today, ad_id))
        store.execute("INSERT OR REPLACE INTO price_history VALUES (?,?,?)", (ad_id, today, body.price_pln))
        return {"ok": True}

    @app.delete("/api/ads/{ad_id}")
    def withdraw(ad_id: str, user: dict = Depends(require_user)):
        row = store.listing(ad_id)
        if not row or row["owner_id"] != user["id"]:
            raise HTTPException(404, "Nie ma takiego ogłoszenia.")
        store.set_status(ad_id, "withdrawn")
        return {"ok": True}

    # ---------- saved searches and alerts ----------
    @app.post("/api/me/searches")
    def save_search(body: SearchSave, user: dict = Depends(require_user)):
        parsed = nlsearch.parse(body.query)
        store.execute("INSERT INTO saved_searches (user_id, query, filters, created_at) VALUES (?,?,?,?)",
                      (user["id"], body.query, json.dumps(parsed["filters"], ensure_ascii=False), now_iso()))
        return {"ok": True, "understood": parsed["understood"]}

    @app.get("/api/me/alerts")
    def alerts(user: dict = Depends(require_user)):
        out = []
        for s in store.all("SELECT * FROM saved_searches WHERE user_id = ?", (user["id"],)):
            result = search(q=s["query"], per_page=5)
            out.append({"query": s["query"], "total": result["total"], "top": result["items"][:5]})
        return {"items": out}

    # ---------- DSA: notice and action, moderation, transparency ----------
    @app.post("/api/listings/{listing_id}/notice")
    def notice(listing_id: str, body: NoticeIn, request: Request):
        limiter.check("notice:" + (request.client.host if request.client else "?"), 5, 300)
        if body.reason not in NOTICE_REASONS:
            raise HTTPException(422, "Wybierz powód zgłoszenia.")
        if not body.good_faith:
            raise HTTPException(422, "Potwierdź, że zgłoszenie składasz w dobrej wierze.")
        if not store.listing(listing_id):
            raise HTTPException(404, "Nie ma takiego ogłoszenia.")
        cur = store.execute("INSERT INTO notices (listing_id, reason, explanation, reporter_email, created_at) VALUES (?,?,?,?,?)",
                            (listing_id, body.reason, body.explanation, body.email, now_iso()))
        return {"id": cur.lastrowid, "message": "Dziękujemy. Zgłoszenie przyjęte; o decyzji poinformujemy, jeśli podałeś e-mail."}

    @app.get("/api/admin/notices")
    def admin_notices(_: dict = Depends(require_admin)):
        return {"items": store.all("SELECT n.*, l.title FROM notices n JOIN listings l ON l.id = n.listing_id ORDER BY n.status, n.created_at"),
                "drafts": [public(r) for r in store.listings("status = 'draft'")]}

    @app.post("/api/admin/notices/{notice_id}/decision")
    def decide(notice_id: int, body: DecisionIn, admin: dict = Depends(require_admin)):
        n = store.one("SELECT * FROM notices WHERE id = ?", (notice_id,))
        if not n:
            raise HTTPException(404, "Nie ma takiego zgłoszenia.")
        if body.action == "block":
            store.set_status(n["listing_id"], "blocked")
        store.execute("UPDATE notices SET status = 'closed', decision = ?, decided_at = ? WHERE id = ?",
                      (json.dumps({"action": body.action, "statement_of_reasons": body.statement, "automated": False}, ensure_ascii=False), now_iso(), notice_id))
        store.audit(admin["email"], "notice_decision", {"notice": notice_id, "action": body.action})
        return {"ok": True}

    @app.post("/api/admin/ads/{ad_id}/publish")
    def publish(ad_id: str, admin: dict = Depends(require_admin)):
        store.set_status(ad_id, "active")
        store.audit(admin["email"], "ad_published", {"id": ad_id})
        return {"ok": True}

    @app.get("/api/transparency")
    def transparency():
        rows = store.all("SELECT reason, status, decision FROM notices")
        decided = [json.loads(r["decision"]) for r in rows if r["decision"]]
        return {"notices": len(rows), "by_reason": {k: sum(1 for r in rows if r["reason"] == k) for k in NOTICE_REASONS},
                "decisions": {"block": sum(1 for d in decided if d["action"] == "block"), "keep": sum(1 for d in decided if d["action"] == "keep")},
                "automated_decisions": 0, "note": "Automatyczne sygnały kierują ogłoszenie do moderatora; decyzję podejmuje człowiek."}

    # ---------- web app ----------
    if STATIC.exists():
        app.mount("/static", StaticFiles(directory=STATIC), name="static")

        @app.get("/")
        def index():
            return FileResponse(STATIC / "index.html")

        @app.get("/legal/{page}")
        def legal(page: str):
            name = {"regulamin": "regulamin.html", "prywatnosc": "prywatnosc.html", "ai": "ai.html", "dsa": "dsa.html"}.get(page)
            if not name:
                raise HTTPException(404)
            return FileResponse(STATIC / "legal" / name)

    app.state.store = store
    app.state.avm = avm
    return app


def _guess_type(title: str) -> str | None:
    parsed = nlsearch.parse(title)["filters"]
    return parsed.get("property_type")
