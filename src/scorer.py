"""Fase 3: puntuación de leads y exportación a CSV. Pesos en config.W."""
import csv
import re
from . import config as C, cache

COLS = ["input_name", "nombre_encontrado", "score", "prioridad", "estado", "match_ok", "match_score", "revision_manual", "en_zona_objetivo",
        "telefono", "direccion", "sitio_web", "rating", "num_resenas", "ultima_resena",
        "instagram", "ig_followers", "notas", "maps_url"]


def _recent(txt):
    """'2 weeks ago' -> True si cae dentro de RECENT_DAYS."""
    if not txt:
        return None
    m = re.search(r"(\d+|a|an)\s+(hour|day|week|month|year)", txt.lower())
    if not m:
        return None
    n = 1 if m.group(1) in ("a", "an") else int(m.group(1))
    days = n * {"hour": 0, "day": 1, "week": 7, "month": 30, "year": 365}[m.group(2)]
    return days <= C.RECENT_DAYS


def zona(direccion):
    """'si' (Miami-Dade), 'revisar' (Broward cercano / dirección ilegible), 'fuera_zona'."""
    m = re.search(r",\s*([^,]+),\s*FL", direccion or "")
    if not m:
        return "revisar"
    city = m.group(1).strip().lower()
    if city in C.ZONA_SI:
        return "si"
    return "revisar" if city in C.ZONA_REVISAR else "fuera_zona"


def fmt_phone(t):
    """+17862217221 -> '+1 786-221-7221' (texto, no numérico en Excel)."""
    dig = re.sub(r"\D", "", t or "")
    if len(dig) == 11 and dig[0] == "1":
        return f"+1 {dig[1:4]}-{dig[4:7]}-{dig[7:]}"
    return t or ""


def score_one(d, ig=None):
    W, s, notes = C.W, 0, []
    if d.get("estado") != "abierto":
        return 0, "descartado", [f"estado={d.get('estado')}"]
    s += W["open"]
    ms = d.get("match_score")
    dudoso = (not d.get("match_ok")) or (ms is not None and ms < C.MATCH_OK)
    if dudoso:
        notes.append("match dudoso: verificar manualmente")
        s -= C.MATCH_PENALTY
    if d.get("telefono"):
        s += W["phone"]
        if not d["telefono"].startswith(("+1305", "+1786", "+1954", "+1754")):
            notes.append("codigo de area fuera de Miami")
    if d.get("direccion"):
        s += W["address"]
    r, n = d.get("rating"), d.get("num_resenas") or 0
    if r:
        s += round(W["rating_reviews"] * min(1, max(0, (r - 3.5) / 1.5)) * min(1, n / 200))
    rec = _recent(d.get("ultima_resena"))
    if rec is True:
        s += W["recent"]
    elif rec is None:
        s += W["recent"] // 2   # desconocido: puntaje neutro
        notes.append("actividad reciente sin verificar")
    if not d.get("sitio_web"):
        s += W["opportunity"]
        notes.append("sin sitio web propio")
    # Instagram: solo suma con métrica pública real (seguidores > 0) y match confiable
    fol = (ig or {}).get("followers")
    if (ig or {}).get("url") and isinstance(fol, (int, float)) and fol > 0 and not dudoso:
        s += W["instagram"]
    elif (ig or {}).get("url"):
        notes.append("instagram sin metrica publica: sin puntos")
    s = max(0, min(100, s))
    z = zona(d.get("direccion"))
    if z != "si":
        s -= C.ZONA_PENALTY[z]
        notes.append(f"zona: {z}")
    s = max(0, s)
    if dudoso or z != "si":
        s = min(s, C.MATCH_CAP)
    tier = "alta" if s >= C.CUT_ALTA else "media" if s >= C.CUT_MEDIA else "baja"
    return s, tier, notes


def export(names):
    maps, igs = cache.all_("maps"), cache.all_("instagram")
    rows = []
    for name in names:
        d = maps.get(name)
        if not d:
            continue
        ig = igs.get(name) or {}
        s, tier, notes = score_one(d, ig)
        dud = "match dudoso: verificar manualmente" in notes or tier == "descartado"
        rows.append({**d, "input_name": name, "revision_manual": "si" if dud else "no",
                     "en_zona_objetivo": zona(d.get("direccion")), "telefono": fmt_phone(d.get("telefono")), "score": s, "prioridad": tier,
                     "instagram": ig.get("url"), "ig_followers": ig.get("followers"),
                     "notas": "; ".join(notes)})
    rows.sort(key=lambda r: -r["score"])
    C.OUTPUT_DIR.mkdir(exist_ok=True)
    out = C.OUTPUT_DIR / "leads.csv"
    with open(out, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=COLS, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    print(f"{len(rows)} leads exportados -> {out}")
