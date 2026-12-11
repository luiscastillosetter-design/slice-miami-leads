"""Rastreo puntual: MY Pizzaland -> TEMAKI MIAMI. NO toca state.db.

Uso:  python -m src.rastrear_negocio   (o python src/rastrear_negocio.py)
Guarda el crudo en data/rastreo_temaki.json y imprime un reporte.
"""
import json
import re
import sys
from pathlib import Path
from urllib.parse import quote_plus, unquote, urlparse, parse_qs

from playwright.sync_api import sync_playwright

OUT = Path(__file__).resolve().parent.parent / "data" / "rastreo_temaki.json"
PHONE_RE = re.compile(r"\(?\b\d{3}\)?[\s.\-]?\d{3}[\s.\-]\d{4}\b")
ADDR_RE = re.compile(r"\d{2,5}\s+(?:N[WE]|S[WE])?\s*\d{0,3}\w*\s*(?:St|Ave|Street|Avenue|Blvd|Rd|Dr|Way|Ct)\b[^\n]{0,40}", re.I)
SOCIAL = ("instagram.com", "facebook.com", "tiktok.com", "yelp.com", "ubereats.com",
          "doordash.com", "toasttab.com", "square.site", "squareup.com", "linktr.ee",
          "sunbiz.org", "google.com/maps")

DDG_QUERIES = [
    '"TEMAKI MIAMI"', '"Temaki Miami sushi"', '"Temaki Miami food truck"',
    '"@temakimiami"', 'temakimiami instagram', 'temaki miami tiktok',
    '"Temaki Miami" yelp OR ubereats OR doordash OR toasttab OR square',
    '"786-818-1397"', '"7868181397"', '"786-818-1381"', '"7868181381"',
    '"7070 NW 84th Ave" Doral', '"34 NE 26th St" Miami 33137',
    '"TEMAKI MIAMI" site:sunbiz.org', '"MY PIZZALAND" site:sunbiz.org',
    '"MY PIZZALAND" Sonia OR Diana Miami', '"Temaki Miami" Sonia OR Diana',
]
MAPS_QUERIES = ["TEMAKI MIAMI", "Temaki Miami sushi", "Temaki Miami food truck",
                "7070 NW 84th Ave, Doral, FL", "34 NE 26th St, Miami, FL 33137"]


def ddg(page, q):
    """Devuelve lista de {title, url, snippet} desde DuckDuckGo HTML."""
    results = []
    try:
        page.goto("https://html.duckduckgo.com/html/?q=" + quote_plus(q), timeout=30000)
        page.wait_for_timeout(1200)
        if "anomaly" in page.content().lower() or "error code" in page.inner_text("body").lower():
            return [{"title": "BLOQUEADO", "url": "", "snippet": "DuckDuckGo bloqueó el navegador automatizado"}]
        for r in page.query_selector_all("div.result"):
            a = r.query_selector("a.result__a")
            if not a:
                continue
            href = a.get_attribute("href") or ""
            if "uddg=" in href:
                href = unquote(parse_qs(urlparse(href).query).get("uddg", [href])[0])
            sn = r.query_selector(".result__snippet")
            results.append({"title": a.inner_text().strip(), "url": href,
                            "snippet": sn.inner_text().strip() if sn else ""})
    except Exception as e:
        results.append({"title": "ERROR", "url": "", "snippet": str(e)[:150]})
    return results


def maps(page, q):
    out = {"query": q, "names": [], "text": ""}
    try:
        page.goto("https://www.google.com/maps/search/" + quote_plus(q) + "?hl=en", timeout=40000)
        page.wait_for_timeout(4000)
        for sel in ('button:has-text("Accept all")', 'button:has-text("Reject all")'):
            b = page.query_selector(sel)
            if b:
                b.click()
                page.wait_for_timeout(2500)
                break
        out["names"] = [a.get_attribute("aria-label") for a in
                        page.query_selector_all('a.hfpxzc') if a.get_attribute("aria-label")][:10]
        if not out["names"]:  # resultado único: panel de detalle
            h = page.query_selector("h1")
            if h:
                out["names"] = [h.inner_text().strip()]
        pane = page.query_selector('div[role="main"]')
        out["text"] = (pane.inner_text() if pane else page.inner_text("body"))[:1500]
    except Exception as e:
        out["text"] = "ERROR: " + str(e)[:150]
    return out


def linktree(page):
    data = {"url": "https://linktr.ee/mypizzaland.miami", "title": "", "links": [],
            "phones": [], "addresses": [], "text": ""}
    try:
        page.goto(data["url"], timeout=40000)
        page.wait_for_timeout(3000)
        data["title"] = page.title()
        data["text"] = page.inner_text("body")[:3000]
        seen = set()
        for a in page.query_selector_all("a[href]"):
            h, t = a.get_attribute("href"), a.inner_text().strip().replace("\n", " ")
            if h and "linktr.ee/?utm" in h:  # footer de Linktree: lo que sigue es ruido
                break
            if h and h.startswith(("http", "tel:", "mailto:")) and h not in seen:
                seen.add(h)
                data["links"].append({"text": t[:80], "href": h})
        data["phones"] = sorted(set(PHONE_RE.findall(data["text"] + " " + " ".join(l["href"] for l in data["links"]))))
        data["addresses"] = sorted(set(m.strip() for m in ADDR_RE.findall(data["text"])))
    except Exception as e:
        data["text"] = "ERROR: " + str(e)[:150]
    return data


def main():
    raw = {"linktree": None, "ddg": {}, "maps": []}
    with sync_playwright() as pw:
        br = pw.chromium.launch(headless=True)
        ctx = br.new_context(locale="en-US", viewport={"width": 1280, "height": 900},
                             user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                                        "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")
        page = ctx.new_page()
        print("[1/3] Linktree...", file=sys.stderr)
        raw["linktree"] = linktree(page)
        print("[2/3] DuckDuckGo...", file=sys.stderr)
        for q in DDG_QUERIES:
            raw["ddg"][q] = ddg(page, q)
            print(f"   {q}: {len(raw['ddg'][q])}", file=sys.stderr)
        print("[3/3] Google Maps...", file=sys.stderr)
        for q in MAPS_QUERIES:
            raw["maps"].append(maps(page, q))
        br.close()

    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(raw, ensure_ascii=False, indent=2), encoding="utf-8")
    report(raw)


def report(raw):
    bar = "=" * 70
    lt = raw["linktree"]
    print(f"\n{bar}\n1) LINKTREE  {lt['url']}\n{bar}")
    print("Título:", lt["title"])
    for l in lt["links"]:
        print(f"  - {l['text'] or '(sin texto)'} -> {l['href']}")
    print("Teléfonos:", lt["phones"] or "ninguno")
    print("Direcciones:", lt["addresses"] or "ninguna")
    if not lt["links"]:
        print("Texto crudo:", lt["text"][:500].replace("\n", " | "))

    print(f"\n{bar}\n2) DUCKDUCKGO (top resultados por consulta)\n{bar}")
    all_social, phones, addrs, names = {}, set(), set(), set()
    for q, res in raw["ddg"].items():
        print(f"\n> {q}")
        for r in res[:5]:
            print(f"   * {r['title'][:80]}\n     {r['url']}\n     {r['snippet'][:160]}")
            blob = r["title"] + " " + r["snippet"]
            if any(s in r["url"] for s in SOCIAL):
                all_social[r["url"]] = r["title"]
            if "temaki" in blob.lower() and "temaki" in q.lower():
                phones.update(PHONE_RE.findall(blob))
                addrs.update(m.strip() for m in ADDR_RE.findall(blob))
            for m in re.findall(r"(?:Owner|Registered Agent|Manager|Authorized Person)[:\s]+([A-Z][A-Za-z ,.'-]{3,40})", blob):
                names.add(m.strip())
        if not res:
            print("   (sin resultados)")

    print(f"\n{bar}\n3) GOOGLE MAPS\n{bar}")
    for m in raw["maps"]:
        print(f"\n> {m['query']}\n  Lugares: {m['names'] or 'ninguno'}")
        print("  " + m["text"][:300].replace("\n", " | "))

    print(f"\n{bar}\nRESUMEN\n{bar}")
    print("Perfiles/enlaces relevantes (redes, delivery, Sunbiz):")
    for u, t in all_social.items():
        print(f"  - {u}  [{t[:50]}]")
    for l in lt["links"]:
        print(f"  - (Linktree) {l['href']}")
    print("Teléfonos asociados a Temaki:", sorted(phones) or "no encontrados")
    print("Direcciones asociadas a Temaki:", sorted(addrs) or "no encontradas")
    print("Posibles nombres (dueña/agente):", sorted(names) or "no encontrados")
    print(f"\nCrudo completo en: {OUT}")


if __name__ == "__main__":
    main()
