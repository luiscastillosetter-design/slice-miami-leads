"""Fase 1: Google Maps vía Playwright (navegador visible, perfil aislado, sin API de pago).
Aviso: scrapear Maps va contra sus ToS y los selectores pueden cambiar. Uso moderado."""
import re
import urllib.parse
from rapidfuzz import fuzz
import phonenumbers
from playwright.sync_api import sync_playwright, TimeoutError as PWTimeout
from . import config as C
from .http_utils import BlockedError

BLOCK_MARKERS = ("unusual traffic", "/sorry/", "recaptcha", "not a robot")


def _clean(s):
    return re.sub(r"[^a-z0-9 ]", "", (s or "").lower())


def normalize_phone(raw):
    if not raw:
        return None
    try:
        p = phonenumbers.parse(raw, "US")
        if phonenumbers.is_possible_number(p):
            return phonenumbers.format_number(p, phonenumbers.PhoneNumberFormat.E164)
    except Exception:
        pass
    return re.sub(r"\D", "", raw) or None


def _txt(page, sel):
    el = page.query_selector(sel)
    return el.inner_text().strip() if el else None


def _check_block(page):
    url = page.url.lower()
    body = ""
    try:
        body = page.inner_text("body", timeout=2000).lower()[:2000]
    except Exception:
        pass
    if any(m in url or m in body for m in BLOCK_MARKERS):
        raise BlockedError("Google pidió verificación / tráfico inusual")


def _accept_consent(page):
    if "consent.google" in page.url:
        for label in ("Accept all", "Aceptar todo", "Reject all", "Rechazar todo"):
            b = page.query_selector(f'button:has-text("{label}")')
            if b:
                b.click()
                page.wait_for_timeout(1500)
                return


def _label(page, sel, prefix):
    el = page.query_selector(sel)
    if not el:
        return None
    return (el.get_attribute("aria-label") or "").replace(prefix, "").strip() or None


def _extract_place(page):
    d = {}
    name = _txt(page, "h1.DUwDvf")
    if not name:
        for h in page.query_selector_all("h1"):
            t = (h.inner_text() or "").strip()
            if t and t.lower() != "results":
                name = t
                break
    d["nombre_encontrado"] = name
    d["direccion"] = _label(page, 'button[data-item-id="address"]', "Address:")
    raw = _label(page, 'button[data-item-id^="phone:tel:"]', "Phone:")
    d["telefono_raw"] = raw
    d["telefono"] = normalize_phone(raw)
    web = page.query_selector('a[data-item-id="authority"]')
    d["sitio_web"] = web.get_attribute("href") if web else None
    rating = _txt(page, "div.F7nice span[aria-hidden='true']")
    d["rating"] = float(rating.replace(",", ".")) if rating and re.match(r"^[\d.,]+$", rating) else None
    rv = page.query_selector("div.F7nice span[aria-label*='review']")
    n = re.sub(r"\D", "", rv.get_attribute("aria-label")) if rv else ""
    d["num_resenas"] = int(n) if n else None
    try:
        body = page.inner_text("body", timeout=3000)
    except Exception:
        body = ""
    if re.search(r"permanently closed", body, re.I):
        d["estado"] = "cerrado_permanente"
    elif re.search(r"temporarily closed", body, re.I):
        d["estado"] = "cerrado_temporal"
    elif d["nombre_encontrado"]:
        d["estado"] = "abierto"
    else:
        d["estado"] = "desconocido"
    d["maps_url"] = page.url
    return d


def _latest_review_age(page):
    """Best-effort: texto relativo de la reseña más reciente (p. ej. '2 weeks ago'). None si no accesible."""
    try:
        tab = page.query_selector('button[role="tab"]:has-text("Reviews")')
        if not tab:
            return None
        tab.click()
        page.wait_for_timeout(1500)
        sort = page.query_selector('button[aria-label*="Sort"], button:has-text("Sort")')
        if sort:
            sort.click()
            page.wait_for_timeout(700)
            opt = page.query_selector('[role="menuitemradio"]:has-text("Newest")')
            if opt:
                opt.click()
                page.wait_for_timeout(1800)
        el = page.query_selector("span.rsqaWe")
        return el.inner_text().strip() if el else None
    except Exception:
        return None


def search_one(page, name, with_reviews=False):
    query = f"{name} {C.SEARCH_SUFFIX}"
    url = "https://www.google.com/maps/search/" + urllib.parse.quote(query) + "?hl=en"
    page.goto(url, wait_until="domcontentloaded", timeout=30000)
    _accept_consent(page)
    page.wait_for_timeout(2500)
    _check_block(page)
    if not page.query_selector('button[data-item-id="address"]'):
        first = page.query_selector('a[href*="/maps/place/"]')
        if first:
            first.click()
    try:
        page.wait_for_selector('button[data-item-id="address"], h1', timeout=8000)
        page.wait_for_timeout(2000)
    except PWTimeout:
        return {"consulta": query, "estado": "no_encontrado"}
    d = _extract_place(page)
    d["consulta"] = query
    d["match_score"] = round(fuzz.token_set_ratio(_clean(name), _clean(d.get("nombre_encontrado"))))
    d["match_ok"] = d["match_score"] >= C.MATCH_OK
    if with_reviews and d["estado"] == "abierto" and d["match_ok"]:
        d["ultima_resena"] = _latest_review_age(page)
    return d


class MapsSession:
    def __enter__(self):
        self.pw = sync_playwright().start()
        C.BROWSER_PROFILE.mkdir(exist_ok=True)
        self.ctx = self.pw.chromium.launch_persistent_context(
            str(C.BROWSER_PROFILE), headless=False, locale="en-US",
            viewport={"width": 1280, "height": 860})
        self.page = self.ctx.pages[0] if self.ctx.pages else self.ctx.new_page()
        return self

    def __exit__(self, *a):
        self.ctx.close()
        self.pw.stop()

    def search(self, name, with_reviews=False):
        return search_one(self.page, name, with_reviews)
