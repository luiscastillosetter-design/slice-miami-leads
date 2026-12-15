-- Migración Slice Miami CRM -> Supabase (idempotente, no toca tablas de Stockeo)
-- Ejecutar completo en el SQL Editor de Supabase.

CREATE TABLE IF NOT EXISTS slice_crm_leads_base (
    input_name       TEXT PRIMARY KEY,
    origen           TEXT NOT NULL DEFAULT 'Lista 279 (Doral/Miami)',
    nombre            TEXT,
    telefono          TEXT,
    direccion         TEXT,
    zona_ruta         TEXT,
    score             INTEGER DEFAULT 0,
    prioridad         TEXT,
    rating            TEXT,
    num_resenas       TEXT,
    sitio_web         TEXT,
    instagram         TEXT,
    maps_url          TEXT,
    notas_lead        TEXT,
    -- columnas especificas de Territorio Pizzerías (NULL para Lista 279)
    plataforma        TEXT,
    color              TEXT,
    color_especial    INTEGER,
    intentos          INTEGER,
    sin_respuesta     INTEGER,
    con_contacto      INTEGER,
    accionable        INTEGER,
    dup_con           TEXT,
    created_at        TIMESTAMPTZ DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_slice_crm_leads_base_origen ON slice_crm_leads_base (origen);
CREATE INDEX IF NOT EXISTS idx_slice_crm_leads_base_zona ON slice_crm_leads_base (zona_ruta);

CREATE TABLE IF NOT EXISTS slice_crm_gestion (
    input_name     TEXT PRIMARY KEY REFERENCES slice_crm_leads_base(input_name) ON DELETE CASCADE,
    estado         TEXT DEFAULT 'Por llamar',
    contacto       TEXT DEFAULT '',
    horario        TEXT DEFAULT '',
    fecha_cita     TEXT DEFAULT '',
    notas          TEXT DEFAULT '',
    solo_ingles    TEXT DEFAULT 'no',
    origen_lista   TEXT DEFAULT 'Lista 279 (Doral/Miami)',
    es_duplicado   TEXT DEFAULT 'no',
    dup_nota       TEXT DEFAULT '',
    ts             DOUBLE PRECISION,
    updated_at     DOUBLE PRECISION
);

CREATE INDEX IF NOT EXISTS idx_slice_crm_gestion_estado ON slice_crm_gestion (estado);
CREATE INDEX IF NOT EXISTS idx_slice_crm_gestion_updated_at ON slice_crm_gestion (updated_at);

CREATE TABLE IF NOT EXISTS slice_crm_manual_leads (
    id             TEXT PRIMARY KEY,
    nombre         TEXT,
    telefono       TEXT,
    direccion      TEXT,
    zona           TEXT,
    contacto       TEXT DEFAULT '',
    horario        TEXT DEFAULT '',
    origen         TEXT DEFAULT 'Manual',
    notas          TEXT DEFAULT '',
    estado         TEXT DEFAULT 'Por llamar',
    solo_ingles    TEXT DEFAULT 'no',
    updated_at     DOUBLE PRECISION,
    ts             DOUBLE PRECISION,
    fecha_cita     TEXT DEFAULT ''
);

-- Migracion para tablas ya creadas (aplicada en produccion 2026-12-15)
ALTER TABLE slice_crm_manual_leads ADD COLUMN IF NOT EXISTS fecha_cita TEXT DEFAULT '';

CREATE INDEX IF NOT EXISTS idx_slice_crm_manual_leads_estado ON slice_crm_manual_leads (estado);

-- Acceso abierto para service_role (backend propio, sin anon key expuesta)
ALTER TABLE slice_crm_leads_base ENABLE ROW LEVEL SECURITY;
ALTER TABLE slice_crm_gestion ENABLE ROW LEVEL SECURITY;
ALTER TABLE slice_crm_manual_leads ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS service_role_all ON slice_crm_leads_base;
CREATE POLICY service_role_all ON slice_crm_leads_base
    FOR ALL TO service_role USING (true) WITH CHECK (true);

DROP POLICY IF EXISTS service_role_all ON slice_crm_gestion;
CREATE POLICY service_role_all ON slice_crm_gestion
    FOR ALL TO service_role USING (true) WITH CHECK (true);

DROP POLICY IF EXISTS service_role_all ON slice_crm_manual_leads;
CREATE POLICY service_role_all ON slice_crm_manual_leads
    FOR ALL TO service_role USING (true) WITH CHECK (true);
