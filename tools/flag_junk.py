#!/usr/bin/env python3
"""Marca (sin borrar) leads basura del CRM usando campos que ya existen en el esquema.

Criterios (config arriba): nombre vacio o 'sponsored', direccion fuera de Florida, telefono repetido.
- Basura / fuera de FL: slice_crm_gestion.estado='No interesa' (solo si sigue 'Por llamar') + nota [AUTO-ARCHIVADO ...].
  Con la 'Cola de llamadas' del CRM quedan ocultos y se pueden restaurar cambiando el estado.
- Telefono repetido: es_duplicado='si' + dup_nota (no cambia el estado; el lead con mas score/gestion queda como original).
Dry-run por defecto; --apply escribe en lotes (un upsert por categoria, claves homogeneas).
Lee SUPABASE_URL / SUPABASE_SERVICE_ROLE_KEY de ../.env.local (nunca los imprime).
"""
import argparse, os, re, sys, collections
from pathlib import Path

TAG = "[AUTO-ARCHIVADO 2026-12-15]"
JUNK_NAMES = {"", "sponsored"}
PAGE = 1000

def load_env():
    p = Path(__file__).resolve().parent.parent / ".env.local"
    for line in p.read_text(encoding="utf-8").splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            k, v = line.split("=", 1); os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))

def fetch_all(sb, table, pk):
    out, s = [], 0
    while True:
        r = sb.table(table).select("*").order(pk).range(s, s + PAGE - 1).execute().data or []
        out += r
        if len(r) < PAGE: return out
        s += PAGE

def last10(t):
    d = re.sub(r"\D", "", str(t or "")); return d[-10:] if len(d) >= 10 else ""

def clean_name(n): return re.sub(r"[^a-z0-9]", "", str(n or "").lower())

def not_florida(addr):
    a = str(addr or "")
    return bool(a.strip()) and not re.search(r"\bFL\b|Florida", a, re.I)

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--apply", action="store_true"); a = ap.parse_args()
    load_env()
    from supabase import create_client
    sb = create_client(os.environ["SUPABASE_URL"], os.environ["SUPABASE_SERVICE_ROLE_KEY"])
    base = fetch_all(sb, "slice_crm_leads_base", "input_name")
    gest = {g["input_name"]: g for g in fetch_all(sb, "slice_crm_gestion", "input_name")}
    print("base rows:", len(base), "| gestion rows:", len(gest))
    archive, dups, report = [], [], collections.defaultdict(list)
    flagged = set()
    for r in base:
        i, g = r["input_name"], gest.get(r["input_name"], {})
        reason = None
        if clean_name(r.get("nombre")) in JUNK_NAMES: reason = "nombre vacío/sponsored (basura de scraping)"
        elif not_florida(r.get("direccion")): reason = "fuera de Florida: " + str(r.get("direccion"))[:60]
        if reason:
            flagged.add(i); report["archivar"].append((r.get("nombre") or i, reason, g.get("estado") or "Por llamar"))
            if (g.get("estado") or "Por llamar") == "Por llamar":
                nota = ((g.get("notas") or "").strip() + "\n" if g.get("notas") else "") + f"{TAG} {reason}"
                archive.append({"input_name": i, "estado": "No interesa", "notas": nota[:2000]})
    groups = collections.defaultdict(list)
    for r in base:
        p = last10(r.get("telefono"))
        if p and r["input_name"] not in flagged: groups[(r.get("origen"), p)].append(r)
    for (o, p), rows in groups.items():
        if len(rows) < 2: continue
        rows.sort(key=lambda r: (-(1 if (gest.get(r["input_name"], {}).get("estado") or "Por llamar") != "Por llamar" else 0), -(r.get("score") or 0)))
        keep = rows[0]
        for r in rows[1:]:
            if (gest.get(r["input_name"], {}).get("es_duplicado") or "no") == "si": continue
            nota = f"Teléfono repetido con '{keep.get('nombre')}' ({p})"
            dups.append({"input_name": r["input_name"], "es_duplicado": "si", "dup_nota": nota[:300]})
            report["duplicado"].append((r.get("nombre"), nota, ""))
    for k, v in report.items():
        print(f"\n== {k}: {len(v)}")
        for x in v: print("  -", " | ".join(str(y) for y in x))
    if a.apply:
        for name, rows in (("archivar", archive), ("duplicados", dups)):
            for s in range(0, len(rows), 200):
                sb.table("slice_crm_gestion").upsert(rows[s:s+200], on_conflict="input_name").execute()
            print("applied", name, len(rows))
    else:
        print("\nDRY RUN: nada escrito. Usa --apply.")

if __name__ == "__main__":
    main()
