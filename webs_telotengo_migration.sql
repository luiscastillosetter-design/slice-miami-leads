-- Webs Telotengo: prospectos de venta de paginas web (contratistas Miami-Dade).
-- Tabla propia, separada de las tablas de Slice (tipo "Contratistas (webs)"). Idempotente.
-- Aplicada en produccion 2026-12-26 (proyecto Supabase del CRM).
CREATE TABLE IF NOT EXISTS webs_telotengo_prospectos (
    id                   TEXT PRIMARY KEY,
    lote                 INTEGER,
    orden                INTEGER,
    negocio              TEXT NOT NULL,
    rubro                TEXT DEFAULT '',
    zona                 TEXT DEFAULT '',
    direccion            TEXT DEFAULT '',
    telefono             TEXT DEFAULT '',
    telefono_norm        TEXT NOT NULL UNIQUE,
    rating               TEXT DEFAULT '',
    resenas              TEXT DEFAULT '',
    web_actual           TEXT DEFAULT '',
    estado_web           TEXT DEFAULT '',
    diagnostico          TEXT DEFAULT '',
    prioridad            TEXT DEFAULT '',
    gancho               TEXT DEFAULT '',
    demo_url             TEXT DEFAULT '',
    place_id             TEXT DEFAULT '',
    contacto             TEXT DEFAULT '',
    estado               TEXT NOT NULL DEFAULT 'Por llamar'
                         CHECK (estado IN ('Por llamar','No contestó','Interesado','Seguimiento','Descartado','Cerrado')),
    notas                TEXT DEFAULT '',
    proximo_seguimiento  DATE,
    updated_at           TIMESTAMPTZ DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_webs_telotengo_seguimiento ON webs_telotengo_prospectos (proximo_seguimiento);

ALTER TABLE webs_telotengo_prospectos ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS service_role_all ON webs_telotengo_prospectos;
CREATE POLICY service_role_all ON webs_telotengo_prospectos
    FOR ALL TO service_role USING (true) WITH CHECK (true);
