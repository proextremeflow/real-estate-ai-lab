"""Local synthetic-data property browser. Not a production web server."""
import argparse
from decimal import Decimal
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import re
from urllib.parse import parse_qs, urlencode, urlsplit

from .dataset import load_csv
from .search import SearchFilters, search

PAGE_SIZE = 25
FIELDS = {"city", "price_kind", "max_price", "min_area", "sort", "page"}


def parse_filters(query: str) -> tuple[SearchFilters, int, dict[str, str]]:
    if len(query) > 1024:
        raise ValueError("Query too long")
    raw = parse_qs(query, keep_blank_values=True, max_num_fields=10)
    if set(raw) - FIELDS or any(len(values) != 1 for values in raw.values()):
        raise ValueError("Unknown or duplicate filters")
    params = {key: values[0] for key, values in raw.items()}
    city = params.get("city", "").strip()
    if len(city) > 100 or any(not c.isprintable() for c in city):
        raise ValueError("Invalid city")

    def number(key: str):
        value = params.get(key, "")
        if not value:
            return None
        if not re.fullmatch(r"[0-9]{1,12}(?:\.[0-9]{1,2})?", value):
            raise ValueError("Invalid numeric filter")
        return Decimal(value)

    page = params.get("page", "1")
    if not re.fullmatch(r"[1-9][0-9]{0,3}", page):
        raise ValueError("Invalid page")
    filters = SearchFilters(city=city or None,
                            price_kind=params.get("price_kind", "asking"),
                            max_price=number("max_price"), min_area=number("min_area"),
                            sort=params.get("sort", "newest"))
    return filters, int(page), params


def render_page(listings, query: str = "") -> str:
    filters, page, params = parse_filters(query)
    rows, total = search(listings, filters, offset=(page - 1) * PAGE_SIZE, limit=PAGE_SIZE)
    def field(name: str) -> str:
        return escape(params.get(name, ""), quote=True)
    def options(values, current):
        return "".join(f'<option value="{value}"{" selected" if value == current else ""}>{label}</option>'
                       for value, label in values)
    def link(number: int, label: str) -> str:
        return f'<a href="/?{escape(urlencode({**params, "page": number}), quote=True)}">{label}</a>'
    prices = options([("asking", "Ofertowa"), ("transaction", "Transakcyjna")], filters.price_kind)
    sorts = options([("newest", "Najnowsza"), ("price", "Cena"), ("price_per_m2", "Cena/m²")], filters.sort)
    cards = []
    for item in rows:
        p = item.subject
        cards.append("<article><h2>" + escape(p.city) + "</h2><p>" +
                     escape(str(p.area_m2)) + " m² · " + escape(str(p.rooms)) + " pokoje</p><p><strong>" +
                     escape(f"{item.price_pln:,.0f}") + " PLN</strong> · " +
                     escape(f"{item.price_per_m2:,.0f}") + " PLN/m²</p><p>Źródło: " +
                     escape(item.source) + " · " + escape(item.observed_on.isoformat()) +
                     " · ID: " + escape(item.id) + "</p></article>")
    navigation = (link(page - 1, "Poprzednia") if page > 1 else "") + " " + (
        link(page + 1, "Następna") if page * PAGE_SIZE < total else "")
    return f"""<!doctype html><html lang="pl"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Real Estate AI — demo lokalne</title>
<style>body{{font:1rem system-ui;max-width:70rem;margin:auto;padding:1rem;background:#f4f4f4;color:#17212b}}
form{{display:grid;gap:12px;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));align-items:end}}
label{{display:grid;gap:4px}}input,select,button{{font:inherit;padding:.6rem;min-width:0}}
article{{background:white;padding:1rem;margin:1rem 0;border:1px solid #ccc;overflow-wrap:anywhere}}
a{{padding:.5rem}}:focus-visible{{outline:3px solid #2862a2}}</style>
<body><main><h1>Real Estate AI — demo</h1><p><strong>Dane syntetyczne. To nie są rzeczywiste oferty ani wycena.</strong></p>
<form method="get"><label>Miasto<input name="city" value="{field('city')}" maxlength="100"></label>
<label>Rodzaj ceny<select name="price_kind">{prices}</select></label>
<label>Maks. cena PLN<input name="max_price" inputmode="decimal" value="{field('max_price')}"></label>
<label>Min. powierzchnia m²<input name="min_area" inputmode="decimal" value="{field('min_area')}"></label>
<label>Sortowanie<select name="sort">{sorts}</select></label><button>Szukaj</button></form>
<p>Liczba wyników: {total} · strona {page}</p>{''.join(cards) or '<p>Brak wyników na tej stronie.</p>'}
<nav aria-label="Strony">{navigation}</nav></main></body></html>"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", required=True, help="Validated synthetic CSV")
    parser.add_argument("--port", type=int, default=8766)
    args = parser.parse_args()
    listings = load_csv(args.data)
    if any(item.source != "synthetic" for item in listings):
        parser.error("This demo accepts synthetic data only")

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.headers.get("Host", "") not in (f"127.0.0.1:{args.port}", f"localhost:{args.port}"):
                self.send_error(403)
                return
            try:
                url = urlsplit(self.path)
                if url.path != "/" or url.netloc:
                    self.send_error(404)
                    return
                body = render_page(listings, url.query).encode("utf-8")
            except ValueError:
                self.send_error(400, "Invalid filters")
                return
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    with ThreadingHTTPServer(("127.0.0.1", args.port), Handler) as server:
        print(f"Local synthetic demo: http://127.0.0.1:{args.port}")
        server.serve_forever()


if __name__ == "__main__":
    main()
