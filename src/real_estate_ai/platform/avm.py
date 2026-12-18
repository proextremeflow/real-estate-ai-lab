"""Automated valuation model (AVM) for every property type on the coast.

A hedonic model of log(price per m2) fitted by ridge regression (pure Python, no NumPy), with a
second pass that drops outliers so that planted bargains and overpriced offers do not bias it.
Prediction intervals come from cross-validated residuals per property group (split-conformal
style), so the stated 80 % range is calibrated on held-out data, not assumed.

Asking prices and transaction prices are never mixed: the model is fitted on asking prices, and
a separate, data-backed ratio (median transaction / predicted asking) converts it into an
estimate of the transaction price when there are enough transactions for that group.

This is a statistical estimate, not an appraisal report (operat szacunkowy): in Poland only a
licensed property valuer (rzeczoznawca majątkowy) can issue one.
"""
from __future__ import annotations

import random
from dataclasses import dataclass, field
from math import exp, log, sqrt
from statistics import median

from .catalog import CONDITIONS, PLOT_TYPES, PROPERTY_TYPES
from .geo import BY_SLUG, LOCALITIES, haversine_m

MODEL_VERSION = "coastal-avm-1.0"
GROUPS = {"apartment": "flat", "house": "building", "holiday_home": "building", "commercial": "building",
          "garage": "small", "parking": "small", "plot_building": "plot", "plot_recreational": "plot",
          "plot_agricultural": "plot", "plot_commercial": "plot"}
TYPES = list(PROPERTY_TYPES)
LOCS = [item.slug for item in LOCALITIES]
COVERAGE = 0.8
DISCLAIMER = ("Szacunek statystyczny na podstawie ofert i transakcji z bazy, a nie operat szacunkowy. "
              "Operat może sporządzić wyłącznie rzeczoznawca majątkowy.")


def features(p: dict) -> list[float]:
    kind = p["property_type"]
    group = GROUPS[kind]
    d = float(p.get("distance_to_sea_m") or 3000)
    f = p.get("features") or {}
    row = [1.0]
    row += [1.0 if p["locality"] == slug else 0.0 for slug in LOCS[1:]]
    row += [1.0 if kind == t else 0.0 for t in TYPES[1:]]
    row += [exp(-d / 1200), exp(-d / 300)]
    row += [1.0 if p.get("condition") == "new" else 0.0, 1.0 if p.get("condition") == "to_renovate" else 0.0]
    la = log(float(p["area_m2"]))
    row += [la if group == g else 0.0 for g in ("flat", "building", "small", "plot")]
    row += [1.0 if f.get("sea_view") else 0.0, float(len(f.get("utilities") or [])) if kind in PLOT_TYPES else 0.0,
            1.0 if f.get("zoning") == "mpzp" else 0.0, 1.0 if f.get("zoning") == "none" else 0.0]
    year = p.get("year_built")
    row += [((year - 1990) / 30.0) if year else 0.0]
    return row


FEATURE_NAMES = (["stała"] + [f"lokalizacja:{s}" for s in LOCS[1:]] + [f"typ:{t}" for t in TYPES[1:]]
                 + ["morze_1200", "morze_300", "stan:nowy", "stan:do_remontu"]
                 + [f"log_pow:{g}" for g in ("flat", "building", "small", "plot")]
                 + ["widok_na_morze", "media", "mpzp", "brak_planu", "rok_budowy"])


def _solve(a: list[list[float]], b: list[float]) -> list[float]:
    n = len(b)
    m = [row[:] + [b[i]] for i, row in enumerate(a)]
    for c in range(n):
        piv = max(range(c, n), key=lambda r: abs(m[r][c]))
        m[c], m[piv] = m[piv], m[c]
        if abs(m[c][c]) < 1e-12:
            continue
        for r in range(n):
            if r != c and m[r][c] != 0.0:
                k = m[r][c] / m[c][c]
                row_r, row_c = m[r], m[c]
                for j in range(c, n + 1):
                    row_r[j] -= k * row_c[j]
    return [m[i][n] / m[i][i] if abs(m[i][i]) > 1e-12 else 0.0 for i in range(n)]


def _ridge(xs: list[list[float]], ys: list[float], lam: float = 1e-2) -> list[float]:
    d = len(xs[0])
    xtx = [[0.0] * d for _ in range(d)]
    xty = [0.0] * d
    for x, y in zip(xs, ys):
        for i, xi in enumerate(x):
            if xi == 0.0:
                continue
            xty[i] += xi * y
            row = xtx[i]
            for j, xj in enumerate(x):
                if xj != 0.0:
                    row[j] += xi * xj
    for i in range(1, d):
        xtx[i][i] += lam
    return _solve(xtx, xty)


def _dot(w: list[float], x: list[float]) -> float:
    return sum(a * b for a, b in zip(w, x) if b != 0.0)


@dataclass
class Valuation:
    property_type: str
    mid_pln: float
    low_pln: float
    high_pln: float
    per_m2: float
    coverage: float
    transaction_pln: float | None
    transaction_basis: int
    comparables: list[dict]
    factors: list[dict]
    confidence: str
    model_version: str = MODEL_VERSION
    data_as_of: str = ""
    synthetic_data: bool = True
    disclaimer: str = DISCLAIMER
    warnings: list[str] = field(default_factory=list)


class AVM:
    """Fit once on the store's offers; value any subject; score offers against the market."""

    def __init__(self, offers: list[dict], transactions: list[dict] = (), *, seed: int = 7):
        self.offers = [o for o in offers if o["price_kind"] == "asking"]
        if len(self.offers) < 60:
            raise ValueError("At least 60 asking offers are needed to fit the model")
        xs = [features(o) for o in self.offers]
        ys = [log(o["price_pln"] / o["area_m2"]) for o in self.offers]
        self.w = _ridge(xs, ys)
        res = [y - _dot(self.w, x) for x, y in zip(xs, ys)]
        sd = sqrt(sum(r * r for r in res) / len(res))
        keep = [i for i, r in enumerate(res) if abs(r) < 2.5 * sd]      # robust refit without outliers
        self.w = _ridge([xs[i] for i in keep], [ys[i] for i in keep])
        self.trained_on = len(keep)
        # Cross-validated residuals per group (5 folds) for calibrated intervals and honest scores.
        order = list(range(len(xs)))
        random.Random(seed).shuffle(order)
        self.oof: dict[str, float] = {}
        resid_by_group: dict[str, list[float]] = {}
        for fold in range(5):
            test = set(order[fold::5])
            train = [i for i in keep if i not in test]
            w = _ridge([xs[i] for i in train], [ys[i] for i in train])
            for i in test:
                pred = _dot(w, xs[i])
                self.oof[self.offers[i]["id"]] = pred
                if i in keep:
                    resid_by_group.setdefault(GROUPS[self.offers[i]["property_type"]], []).append(ys[i] - pred)
        self.band = {g: (_quantile(r, (1 - COVERAGE) / 2), _quantile(r, 1 - (1 - COVERAGE) / 2)) for g, r in resid_by_group.items()}
        all_res = [r for rs in resid_by_group.values() for r in rs]
        self.cv_mape = 100 * median([abs(exp(r) - 1) for r in all_res]) if all_res else None
        self.data_as_of = max(o["observed_on"] for o in self.offers)
        self.synthetic = any(o.get("synthetic") for o in self.offers)
        # Transaction / asking ratio per group, from deeds the model has not seen.
        ratios: dict[str, list[float]] = {}
        for t in transactions:
            if t["price_kind"] == "transaction" and t["property_type"] in GROUPS:
                ratios.setdefault(GROUPS[t["property_type"]], []).append(t["price_pln"] / t["area_m2"] / exp(_dot(self.w, features(t))))
        self.tx_ratio = {g: (median(r), len(r)) for g, r in ratios.items() if len(r) >= 15}

    def predict_log(self, p: dict) -> float:
        return _dot(self.w, features(p))

    def value(self, p: dict) -> Valuation:
        p = _complete(p)
        kind, group = p["property_type"], GROUPS[p["property_type"]]
        area = float(p["area_m2"])
        mid_m2 = exp(self.predict_log(p))
        lo, hi = self.band.get(group, (-0.25, 0.25))
        comps = self.comparables(p)
        warnings = []
        if len(comps) < 3:
            warnings.append("Mało podobnych ofert w okolicy: przedział jest szerszy, niż wynika z modelu.")
            lo, hi = lo * 1.5, hi * 1.5
        if area > 5 * max(c["area_m2"] for c in comps) if comps else False:
            warnings.append("Powierzchnia znacznie większa niż w porównywanych ofertach.")
        tx = self.tx_ratio.get(group)
        width = hi - lo
        return Valuation(
            property_type=kind, mid_pln=round(mid_m2 * area, -2), low_pln=round(mid_m2 * exp(lo) * area, -2),
            high_pln=round(mid_m2 * exp(hi) * area, -2), per_m2=round(mid_m2), coverage=COVERAGE,
            transaction_pln=round(mid_m2 * tx[0] * area, -2) if tx else None, transaction_basis=tx[1] if tx else 0,
            comparables=comps, factors=self.explain(p), confidence="wysoka" if width < 0.3 and len(comps) >= 5 else "średnia" if width < 0.5 else "niska",
            data_as_of=self.data_as_of, synthetic_data=self.synthetic, warnings=warnings)

    def explain(self, p: dict) -> list[dict]:
        """Effect of each characteristic in %, relative to a reference property of the same type
        in a typical coastal locality, 3 km from the sea, in good condition."""
        x = features(p)
        ref = dict(p, distance_to_sea_m=3000, condition="good" if p.get("condition") else None,
                   features={k: v for k, v in (p.get("features") or {}).items() if k not in ("sea_view",)})
        xr = features(ref)
        loc_w = [self.w[1 + i] if i >= 0 else 0.0 for i in range(-1, len(LOCS) - 1)]
        mean_loc = sum(loc_w) / len(loc_w)
        out = []
        slug = p["locality"]
        out.append({"factor": "Lokalizacja", "detail": BY_SLUG[slug].name, "effect_pct": round(100 * (exp(loc_w[LOCS.index(slug)] - mean_loc) - 1), 1)})
        i0 = 1 + len(LOCS) - 1 + len(TYPES) - 1
        sea = self.w[i0] * (x[i0] - xr[i0]) + self.w[i0 + 1] * (x[i0 + 1] - xr[i0 + 1])
        out.append({"factor": "Odległość od morza", "detail": f"{round(p['distance_to_sea_m'])} m", "effect_pct": round(100 * (exp(sea) - 1), 1)})
        if p.get("condition"):
            c = self.w[i0 + 2] * x[i0 + 2] + self.w[i0 + 3] * x[i0 + 3]
            out.append({"factor": "Stan", "detail": CONDITIONS.get(p["condition"], p["condition"]), "effect_pct": round(100 * (exp(c) - 1), 1)})
        k = FEATURE_NAMES.index("widok_na_morze")
        if x[k]:
            out.append({"factor": "Widok na morze", "detail": "tak", "effect_pct": round(100 * (exp(self.w[k]) - 1), 1)})
        if p["property_type"] in PLOT_TYPES:
            u = FEATURE_NAMES.index("media")
            out.append({"factor": "Media", "detail": ", ".join((p.get("features") or {}).get("utilities") or []) or "brak",
                        "effect_pct": round(100 * (exp(self.w[u] * x[u]) - 1), 1)})
            z = (p.get("features") or {}).get("zoning")
            zi = {"mpzp": FEATURE_NAMES.index("mpzp"), "none": FEATURE_NAMES.index("brak_planu")}.get(z)
            out.append({"factor": "Planowanie", "detail": {"mpzp": "MPZP", "wz": "WZ", "none": "brak"}.get(z, "nieznane"),
                        "effect_pct": round(100 * (exp(self.w[zi]) - 1), 1) if zi else 0.0})
        return out

    def comparables(self, p: dict, limit: int = 6) -> list[dict]:
        kind = p["property_type"]
        lat, lon = p.get("lat"), p.get("lon")
        scored = []
        for o in self.offers:
            if o["property_type"] != kind or o.get("id") == p.get("id"):
                continue
            km = haversine_m(lat, lon, o["lat"], o["lon"]) / 1000 if lat and o.get("lat") else (0 if o["locality"] == p["locality"] else 50)
            if km > 25:
                continue
            area_gap = abs(log(o["area_m2"] / float(p["area_m2"])))
            sea_gap = abs((o.get("distance_to_sea_m") or 0) - (p.get("distance_to_sea_m") or 0)) / 1000
            scored.append((km / 5 + area_gap * 2 + sea_gap + (0 if o.get("condition") == p.get("condition") else 0.3), o))
        scored.sort(key=lambda t: (t[0], t[1]["id"]))
        return [{"id": o["id"], "title": o["title"], "locality": o["locality"], "price_pln": o["price_pln"], "area_m2": o["area_m2"],
                 "per_m2": round(o["price_pln"] / o["area_m2"]), "distance_to_sea_m": o.get("distance_to_sea_m"),
                 "observed_on": o["observed_on"], "source": o["source"], "price_kind": o["price_kind"]} for _, o in scored[:limit]]

    def fair_value(self, offer: dict) -> tuple[float, float, float]:
        """Out-of-fold estimate for an offer the model was fitted on (no leakage), else a plain prediction."""
        log_m2 = self.oof.get(offer["id"], None)
        if log_m2 is None:
            log_m2 = self.predict_log(_complete(offer))
        lo, hi = self.band.get(GROUPS[offer["property_type"]], (-0.25, 0.25))
        area = offer["area_m2"]
        return exp(log_m2) * area, exp(log_m2 + lo) * area, exp(log_m2 + hi) * area

    def summary(self) -> dict:
        return {"model_version": MODEL_VERSION, "offers": len(self.offers), "trained_on": self.trained_on,
                "cv_median_ape_pct": round(self.cv_mape, 1) if self.cv_mape is not None else None,
                "interval_coverage": COVERAGE, "data_as_of": self.data_as_of, "synthetic_data": self.synthetic,
                "transaction_ratio": {g: {"ratio": round(r, 3), "n": n} for g, (r, n) in self.tx_ratio.items()}}


def _complete(p: dict) -> dict:
    """Fill what a valuation needs: locality from coordinates, distance to the sea."""
    from .geo import distance_to_sea_m, nearest_locality
    p = dict(p)
    if p.get("property_type") not in GROUPS:
        raise ValueError("Nieznany typ nieruchomości")
    if not p.get("area_m2") or float(p["area_m2"]) <= 0:
        raise ValueError("Powierzchnia musi być dodatnia")
    if p.get("lat") is not None and p.get("lon") is not None:
        p.setdefault("locality", nearest_locality(p["lat"], p["lon"]).slug)
        if p.get("distance_to_sea_m") is None:
            p["distance_to_sea_m"] = distance_to_sea_m(p["lat"], p["lon"])
    if p.get("locality") not in BY_SLUG:
        raise ValueError("Nieznana miejscowość")
    if p.get("lat") is None:
        loc = BY_SLUG[p["locality"]]
        p["lat"], p["lon"] = loc.lat, loc.lon
    if p.get("distance_to_sea_m") is None:
        p["distance_to_sea_m"] = distance_to_sea_m(p["lat"], p["lon"])
    p.setdefault("features", {})
    return p


def _quantile(values: list[float], q: float) -> float:
    s = sorted(values)
    if not s:
        return 0.0
    pos = q * (len(s) - 1)
    lo = int(pos)
    hi = min(lo + 1, len(s) - 1)
    return s[lo] + (s[hi] - s[lo]) * (pos - lo)
