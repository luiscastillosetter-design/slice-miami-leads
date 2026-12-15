#!/usr/bin/env python3
"""Mezcla en un CSV de grupo (nombre,telefono,direccion,zona,contacto,horario,notas,origen) los datos que
el pipeline 'maps' dejo en un checkpoint SQLite aparte (no toca state.db ni leads.csv).
Uso: python tools/merge_maps.py data/taquerias_clean.csv state_taquerias.db
Reglas: usa telefono/direccion solo si match_ok; descarta cerrado_permanente y direcciones fuera de FL;
coincidencia dudosa -> deja telefono vacio y anota la sugerencia en notas; deduplica por telefono dentro del CSV."""
import csv, json, re, sqlite3, sys
CITY1 = {"doral"}; ZIP1 = {"33172","33178","33166","33122","33126","33182"}
CITY2 = {"medley","hialeah","hialeah gardens","miami lakes","miami springs","virginia gardens","fontainebleau","westchester","sweetwater","opa-locka","west miami","tamiami","olympia heights","the crossings","coral terrace"}
ZIP2 = {"33010","33012","33013","33014","33016","33018","33054","33055","33142","33144","33125","33155","33165","33174","33175","33184","33178"}
def zona(addr):
    if not (addr or "").strip(): return "4 - Sin ubicación"
    m = re.search(r",\s*([^,]+),\s*FL\s*(\d{5})?", addr) or re.search(r"^\s*([^,]+),\s*FL\s*(\d{5})?", addr, re.I)
    city, zp = (m.group(1).strip().lower(), m.group(2) or "") if m else ("", "")
    if city in CITY1 or zp in ZIP1: return "1 - Doral / Inmediato"
    if city in CITY2 or zp in ZIP2: return "2 - Norte / Oeste Cercano"
    return "3 - Centro / Sur Miami"
def main(csv_path, db_path):
    rows = list(csv.DictReader(open(csv_path, encoding="utf-8-sig", newline="")))
    cache = {n: json.loads(d) for n, d in sqlite3.connect(db_path).execute("select name,data from results where phase='maps'")}
    out, dropped, seen = [], [], set()
    for r in rows:
        d = cache.get(r["nombre"])
        notas = r.get("notas", "")
        if d and d.get("estado") != "error":
            ok = str(d.get("match_ok")) == "True"
            est = d.get("estado") or ""
            tel = d.get("telefono") or ""
            addr = d.get("direccion") or ""
            if ok and est == "cerrado_permanente": dropped.append((r["nombre"], "cerrado permanente")); continue
            if ok and addr and not re.search(r"\bFL\b", addr): dropped.append((r["nombre"], "fuera de Florida: " + addr[:50])); continue
            if ok:
                r["telefono"], r["direccion"] = tel, addr
                extra = []
                if est != "abierto": extra.append("Maps: " + est.replace("_", " "))
                if d.get("rating"): extra.append(f"⭐{d['rating']} ({d.get('num_resenas') or '?'})")
                if d.get("sitio_web") and d["sitio_web"] != "None" and "Web:" not in notas: extra.append("Web: " + d["sitio_web"])
                if extra: notas += " · " + " · ".join(extra)
            elif tel or d.get("nombre_encontrado"):
                notas += f" · Maps (dudoso): {d.get('nombre_encontrado') or '?'} {tel}".rstrip()
        r["notas"] = notas
        r["zona"] = zona(r.get("direccion"))
        p = re.sub(r"\D", "", r.get("telefono") or "")[-10:]
        if p and p in seen: dropped.append((r["nombre"], "teléfono repetido en el CSV")); continue
        if p: seen.add(p)
        out.append(r)
    with open(csv_path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys())); w.writeheader(); w.writerows(out)
    print(f"in={len(rows)} out={len(out)} con_telefono={sum(1 for r in out if r['telefono'])} descartadas={len(dropped)}")
    for x in dropped: print("  drop:", " | ".join(x))
if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
