"""Fase 2: Instagram sin login. Busca el enlace de IG en el sitio web del restaurante
y lee metadatos publicos (og:description -> seguidores). Best-effort: IG limita mucho sin sesion."""
import re
import httpx
from bs4 import BeautifulSoup
from . import config as C, cache
from .http_utils import jitter

UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124 Safari/537.36"}
IG_RE = re.compile(r"https?://(?:www\.)?instagram\.com/([A-Za-z0-9_.]+)/?", re.I)
SKIP = {"p", "reel", "explore", "accounts", "about", "share"}


def find_ig_in_site(client, url):
    try:
        html = client.get(url, timeout=15).text
    except Exception:
        return None
    for m in IG_RE.finditer(html):
        if m.group(1).lower() not in SKIP:
            return f"https://www.instagram.com/{m.group(1)}/"
    return None


def profile_meta(client, url):
    try:
        r = client.get(url, timeout=15)
        if r.status_code != 200:
            return {}
        og = BeautifulSoup(r.text, "lxml").find("meta", property="og:description")
        m = re.search(r"([\d.,KMkm]+)\s+Followers", og["content"]) if og else None
        return {"followers": m.group(1)} if m else {}
    except Exception:
        return {}


def run_instagram(limit, names):
    maps = cache.all_("maps")
    todo = [n for n in names if n in maps and maps[n].get("sitio_web") and cache.get("instagram", n) is None]
    if limit:
        todo = todo[:limit]
    print(f"Instagram: {len(todo)} pendientes")
    with httpx.Client(headers=UA, follow_redirects=True) as c:
        for i, n in enumerate(todo, 1):
            url = find_ig_in_site(c, maps[n]["sitio_web"])
            d = {"url": url, **(profile_meta(c, url) if url else {})}
            cache.put("instagram", n, d)
            print(f"[{i}/{len(todo)}] {n} -> {url}")
            jitter(C.JITTER_IG)
