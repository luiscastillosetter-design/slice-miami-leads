#!/usr/bin/env python3
"""Reusable importer: CSV -> Slice CRM as a named group (origen) in slice_crm_manual_leads.

Dry-run by default (no DB writes). One batched insert with --apply.
CSV columns: nombre,telefono,direccion,contacto,horario,notas  (extra columns ignored)
Usage:
  python tools/import_group.py data/taquerias_clean.csv --group "Taquerías"            # dry run
  python import_group.py taquerias_clean.csv --group "Taquerías" --apply    # real insert
Reads SUPABASE_URL / SUPABASE_SERVICE_ROLE_KEY from env or ../.env.local (values are never printed).
Dedupe: normalized phone (last 10 digits) and normalized name vs slice_crm_leads_base + slice_crm_manual_leads.
Supabase usage: 2 selects + 1 batched insert, nothing else.
"""
import argparse, csv, os, re, sys, time, uuid
from pathlib import Path

def load_env():
    for p in (Path(".env.local"), Path(__file__).resolve().parent / ".env.local", Path(__file__).resolve().parent.parent / ".env.local"):
        if p.exists():
            for line in p.read_text(encoding="utf-8").splitlines():
                if "=" in line and not line.lstrip().startswith("#"):
                    k, v = line.split("=", 1)
                    os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))
            return

def norm_name(s):
    s = re.sub(r"[^a-z0-9 ]", " ", str(s).lower().replace("&", " and "))
    s = re.sub(r"\b(the|restaurant|restaurante|miami|inc|llc|cafe|grill|bar)\b", " ", s)
    return re.sub(r"\s+", " ", s).strip()

def norm_phone(t):
    d = re.sub(r"\D", "", str(t or ""))
    return d[-10:] if len(d) >= 10 else ""

def clean_phone(t):
    d = re.sub(r"\D", "", str(t or ""))
    return ("1" + d) if len(d) == 10 else d

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("csv"); ap.add_argument("--group", required=True)
    ap.add_argument("--apply", action="store_true")
    a = ap.parse_args()
    load_env()
    from supabase import create_client
    sb = create_client(os.environ["SUPABASE_URL"], os.environ["SUPABASE_SERVICE_ROLE_KEY"])
    base = sb.table("slice_crm_leads_base").select("nombre,telefono").execute().data
    man = sb.table("slice_crm_manual_leads").select("nombre,telefono").execute().data
    names = {norm_name(r["nombre"]) for r in base + man}
    phones = {norm_phone(r["telefono"]) for r in base + man} - {""}
    rows, skipped = [], []
    now = time.time()
    for r in csv.DictReader(open(a.csv, encoding="utf-8-sig", newline="")):
        nm = (r.get("nombre") or "").strip()
        if not nm: continue
        n, p = norm_name(nm), norm_phone(r.get("telefono"))
        if n in names or (p and p in phones):
            skipped.append(nm); continue
        names.add(n); phones.add(p) if p else None
        rows.append({"id": uuid.uuid4().hex[:8], "nombre": nm[:200], "telefono": clean_phone(r.get("telefono")),
                     "direccion": (r.get("direccion") or "")[:300], "zona": (r.get("zona") or "4 - Sin ubicación")[:100],
                     "contacto": (r.get("contacto") or "")[:200], "horario": (r.get("horario") or "")[:100],
                     "origen": a.group[:100], "notas": (r.get("notas") or "")[:1000],
                     "estado": "Por llamar", "solo_ingles": "no", "ts": now, "updated_at": now})
    print(f"to insert: {len(rows)} | duplicates skipped: {len(skipped)} | group: {a.group}")
    if skipped: print("dups:", "; ".join(skipped[:15]))
    if a.apply and rows:
        for i in range(0, len(rows), 200):
            sb.table("slice_crm_manual_leads").insert(rows[i:i+200]).execute()
        print("inserted", len(rows))
    elif not a.apply:
        print("DRY RUN - nothing written. Re-run with --apply.")

if __name__ == "__main__":
    main()
