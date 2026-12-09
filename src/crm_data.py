"""Carga de leads validos y ruteo geografico desde Doral hacia afuera (compartido por Excel y CRM)."""
import csv
import re
from . import config as C

ZONA1 = "1 - Doral / Inmediato"
ZONA2 = "2 - Norte / Oeste Cercano"
ZONA3 = "3 - Centro / Sur Miami"

ZIP1 = {"33172", "33178", "33166", "33122", "33126", "33182"}
CITY1 = {"doral"}
CITY2 = {"medley", "hialeah", "hialeah gardens", "miami lakes", "miami springs", "virginia gardens",
         "fontainebleau", "westchester", "sweetwater", "opa-locka", "west miami", "tamiami",
         "olympia heights", "the crossings", "coral terrace"}
ZIP2 = {"33010", "33012", "33013", "33014", "33016", "33018", "33054", "33055", "33142", "33144",
        "33125", "33155", "33165", "33174", "33175", "33184", "33178"}


def parse_addr(addr):
    m = re.search(r",\s*([^,]+),\s*FL\s*(\d{5})?", addr or "") or re.search(r"^\s*([^,]+),\s*FL\s*(\d{5})?", addr or "", re.I)
    return (m.group(1).strip().lower(), m.group(2) or "") if m else ("", "")


def zona_ruta(addr):
    city, zp = parse_addr(addr)
    if city in CITY1 or zp in ZIP1:
        return ZONA1
    if city in CITY2 or zp in ZIP2:
        return ZONA2
    return ZONA3


def load_leads():
    """Leads abiertos, en zona objetivo, prioridad alta/media, ordenados por zona y score desc."""
    with open(C.OUTPUT_DIR / "leads.csv", newline="", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    out = []
    for r in rows:
        if (r["en_zona_objetivo"] == "si" and r["estado"] == "abierto"
                and r["prioridad"] in ("alta", "media")):
            r["zona_ruta"] = zona_ruta(r["direccion"])
            r["score"] = int(float(r["score"] or 0))
            out.append(r)
    out.sort(key=lambda r: (r["zona_ruta"], -r["score"], r["nombre_encontrado"]))
    return out
