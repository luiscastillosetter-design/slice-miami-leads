"""Migra el 100% de state.db (leads.csv + territorio_leads + crm_gestion + manual_leads) a Supabase.
Lee state.db en modo solo lectura (no modifica el archivo local). Verifica conteos exactos al final.

Uso: python -m src.migrate_to_supabase
Requiere SUPABASE_URL y SUPABASE_SERVICE_ROLE_KEY en .env (o .env.local).
"""
import csv
import os
import sqlite3
import sys

from supabase import create_client
from . import config as C
from .crm_data import zona_ruta

BATCH = 500


def env(name):
    v = os.getenv(name)
    if not v:
        print(f"ERROR: falta variable de entorno {name}")
        sys.exit(1)
    return v


def ro_conn():
    uri = f"file:{C.DB_PATH.as_posix()}?mode=ro"
    return sqlite3.connect(uri, uri=True)


def cargar_279():
    with open(C.OUTPUT_DIR / "leads.csv", newline="", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    out = []
    for r in rows:
        out.append({
            "input_name": r["input_name"],
            "origen": "Lista 279 (Doral/Miami)",
            "nombre": r["nombre_encontrado"],
            "telefono": r["telefono"],
            "direccion": r["direccion"],
            "zona_ruta": zona_ruta(r["direccion"]),
            "score": int(float(r["score"] or 0)),
            "prioridad": r["prioridad"],
            "rating": r["rating"],
            "num_resenas": r["num_resenas"],
            "sitio_web": r["sitio_web"],
            "instagram": r["instagram"],
            "maps_url": r["maps_url"],
            "notas_lead": r["notas"],
            "plataforma": None,
            "color": None,
            "color_especial": None,
            "intentos": None,
            "sin_respuesta": None,
            "con_contacto": None,
            "accionable": None,
            "dup_con": None,
        })
    return out, len(rows)


def cargar_territorio(con):
    try:
        rows = con.execute("""SELECT input_name,nombre,plataforma,direccion,telefono,color,color_especial,
            intentos,sin_respuesta,con_contacto,ultima_nota,accionable,dup_con FROM territorio_leads""").fetchall()
    except sqlite3.OperationalError:
        return [], 0
    out = []
    for (input_name, nombre, plataforma, direccion, telefono, color, color_especial,
         intentos, sin_respuesta, con_contacto, ultima_nota, accionable, dup_con) in rows:
        out.append({
            "input_name": input_name,
            "origen": "Territorio Pizzerías",
            "nombre": nombre,
            "telefono": telefono,
            "direccion": direccion,
            "zona_ruta": zona_ruta(direccion),
            "score": 0,
            "prioridad": None,
            "rating": None,
            "num_resenas": None,
            "sitio_web": None,
            "instagram": None,
            "maps_url": None,
            "notas_lead": ultima_nota,
            "plataforma": plataforma,
            "color": color,
            "color_especial": color_especial,
            "intentos": intentos,
            "sin_respuesta": sin_respuesta,
            "con_contacto": con_contacto,
            "accionable": accionable,
            "dup_con": dup_con,
        })
    return out, len(rows)


def cargar_gestion(con):
    rows = con.execute("""SELECT input_name,estado,contacto,horario,fecha_cita,notas,ts,solo_ingles,
        updated_at,origen_lista,es_duplicado,dup_nota FROM crm_gestion""").fetchall()
    out = []
    for (input_name, estado, contacto, horario, fecha_cita, notas, ts, solo_ingles,
         updated_at, origen_lista, es_duplicado, dup_nota) in rows:
        out.append({
            "input_name": input_name, "estado": estado, "contacto": contacto, "horario": horario,
            "fecha_cita": fecha_cita, "notas": notas, "ts": ts, "solo_ingles": solo_ingles,
            "updated_at": updated_at, "origen_lista": origen_lista, "es_duplicado": es_duplicado,
            "dup_nota": dup_nota,
        })
    return out, len(rows)


def cargar_manual(con):
    try:
        rows = con.execute("""SELECT id,nombre,telefono,direccion,zona,contacto,horario,origen,notas,
            estado,solo_ingles,updated_at,ts FROM manual_leads""").fetchall()
    except sqlite3.OperationalError:
        return [], 0
    out = []
    for (id_, nombre, telefono, direccion, zona, contacto, horario, origen, notas,
         estado, solo_ingles, updated_at, ts) in rows:
        out.append({
            "id": id_, "nombre": nombre, "telefono": telefono, "direccion": direccion, "zona": zona,
            "contacto": contacto, "horario": horario, "origen": origen, "notas": notas, "estado": estado,
            "solo_ingles": solo_ingles, "updated_at": updated_at, "ts": ts,
        })
    return out, len(rows)


def upsert_batches(sb, table, rows, on_conflict):
    for i in range(0, len(rows), BATCH):
        chunk = rows[i:i + BATCH]
        sb.table(table).upsert(chunk, on_conflict=on_conflict).execute()


def main():
    url = env("SUPABASE_URL")
    key = env("SUPABASE_SERVICE_ROLE_KEY")
    sb = create_client(url, key)

    con = ro_conn()
    try:
        leads279, n279 = cargar_279()
        territorio, nterr = cargar_territorio(con)
        gestion, ngest = cargar_gestion(con)
        manual, nman = cargar_manual(con)
    finally:
        con.close()

    base_rows = leads279 + territorio
    print(f"Leyendo: {n279} Lista 279, {nterr} Territorio, {ngest} crm_gestion, {nman} manual_leads")

    print("Subiendo slice_crm_leads_base...")
    upsert_batches(sb, "slice_crm_leads_base", base_rows, "input_name")

    print("Subiendo slice_crm_gestion...")
    upsert_batches(sb, "slice_crm_gestion", gestion, "input_name")

    print("Subiendo slice_crm_manual_leads...")
    upsert_batches(sb, "slice_crm_manual_leads", manual, "id")

    # Verificacion de conteos exactos
    cnt_base = sb.table("slice_crm_leads_base").select("input_name", count="exact").execute().count
    cnt_gest = sb.table("slice_crm_gestion").select("input_name", count="exact").execute().count
    cnt_man = sb.table("slice_crm_manual_leads").select("id", count="exact").execute().count

    ok = True
    if cnt_base != len(base_rows):
        print(f"ERROR conteo slice_crm_leads_base: esperado {len(base_rows)}, obtenido {cnt_base}")
        ok = False
    if cnt_gest != ngest:
        print(f"ERROR conteo slice_crm_gestion: esperado {ngest}, obtenido {cnt_gest}")
        ok = False
    if cnt_man != nman:
        print(f"ERROR conteo slice_crm_manual_leads: esperado {nman}, obtenido {cnt_man}")
        ok = False

    if ok:
        print(f"OK: migración completa y verificada ({cnt_base} base, {cnt_gest} gestión, {cnt_man} manual).")
    else:
        print("FALLO: revisa los conteos arriba antes de continuar.")
        sys.exit(1)


if __name__ == "__main__":
    main()
