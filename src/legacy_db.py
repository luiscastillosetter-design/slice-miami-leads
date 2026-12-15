"""Esquema SQLite legado (state.db: crm_gestion, manual_leads). Solo lo usan import_territorio.py y migrate_to_supabase.py."""
import sqlite3
from . import config as C

ORIGEN_279 = "Lista 279 (Doral/Miami)"


def db():
    c = sqlite3.connect(C.DB_PATH, timeout=30)
    c.execute("""CREATE TABLE IF NOT EXISTS crm_gestion(input_name TEXT PRIMARY KEY, estado TEXT DEFAULT 'Por llamar',
        contacto TEXT DEFAULT '', horario TEXT DEFAULT '', fecha_cita TEXT DEFAULT '', notas TEXT DEFAULT '', ts REAL)""")
    # Migracion segura: solo agrega columnas nuevas, nunca borra ni reescribe datos existentes.
    cols = {r[1] for r in c.execute("PRAGMA table_info(crm_gestion)")}
    if "solo_ingles" not in cols:
        c.execute("ALTER TABLE crm_gestion ADD COLUMN solo_ingles TEXT DEFAULT 'no'")
    if "updated_at" not in cols:
        c.execute("ALTER TABLE crm_gestion ADD COLUMN updated_at REAL")
        c.execute("UPDATE crm_gestion SET updated_at=ts WHERE updated_at IS NULL")
    for col, ddl in (("origen_lista", f"TEXT DEFAULT '{ORIGEN_279}'"), ("es_duplicado", "TEXT DEFAULT 'no'"), ("dup_nota", "TEXT DEFAULT ''")):
        if col not in cols:
            c.execute(f"ALTER TABLE crm_gestion ADD COLUMN {col} {ddl}")
    # Nueva tabla para leads creados manualmente
    c.execute("""CREATE TABLE IF NOT EXISTS manual_leads(id TEXT PRIMARY KEY, nombre TEXT, telefono TEXT, direccion TEXT, zona TEXT,
        contacto TEXT DEFAULT '', horario TEXT DEFAULT '', origen TEXT DEFAULT 'Manual', notas TEXT DEFAULT '',
        estado TEXT DEFAULT 'Por llamar', solo_ingles TEXT DEFAULT 'no', updated_at REAL, ts REAL)""")
    c.commit()
    return c
