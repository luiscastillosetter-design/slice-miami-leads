# slice-miami-leads

Pipeline para calificar restaurantes de Miami como leads: Google Maps -> Instagram -> score -> CSV.

## Setup
```
python -m venv .venv && .venv\Scripts\activate
pip install -r requirements-pipeline.txt && playwright install chromium
copy .env.example .env
```

## Uso
```
python -m src.pipeline maps --limit 5        # prueba
python -m src.pipeline maps                   # todo lo pendiente (reanuda por checkpoint)
python -m src.pipeline maps --limit 3 --reviews   # + fecha de la resena mas reciente (opcional, mas fragil)
python -m src.pipeline instagram              # enlaces/seguidores IG desde el sitio web
python -m src.pipeline score                  # genera output/leads.csv
```

- Entrada: `data/restaurants_input.txt` (un nombre por linea).
- Checkpoint: `state.db` (SQLite); cada resultado se guarda al instante, se puede cortar y reanudar.
- Anti-bloqueo: jitter, pausas entre lotes, backoff y corte tras 3 bloqueos seguidos (ver `src/config.py`).
- Revisar manualmente filas con `match_ok=False` y telefonos con codigo de area fuera de Miami.
- Aviso: scrapear Google Maps va contra sus ToS; uso moderado.

## CRM web (api/index.py, Vercel + Supabase)
Variables de entorno: SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY, **CRM_PIN** (sin PIN el CRM queda cerrado), CRM_SESSION_SECRET (firma de cookie, expira a los 30 dias en servidor).
Opcionales: CRM_CALENDAR_AUTHUSER, CRM_ORIGENES (grupos validos extra, separados por coma), CRM_WA_INGLES / CRM_WA_INFO (plantillas con {nombre} / {saludo}), CRM_CACHE_TTL (s, default 45).
Lecturas paginadas y cacheadas en memoria; las escrituras parchean la cache (sin releer).
Cola de llamadas: Ctrl+Enter guarda y pasa al siguiente, Alt+N = "No contestó + recado", Alt+flechas = moverse.

## Herramientas (tools/)
- merge_maps.py: mezcla telefonos/direcciones del pipeline maps (SLICE_INPUT_FILE / SLICE_DB_PATH apuntan a otro input y otro .db) en un CSV de grupo.
- import_group.py: importa un CSV como grupo (origen) en slice_crm_manual_leads. Dry-run por defecto, --apply para escribir; deduplica por telefono/nombre.
- flag_junk.py: marca (sin borrar) leads basura/duplicados; dry-run por defecto.


Nota: el limite de intentos de login es en memoria por instancia serverless (sin escrituras a Supabase); es de mejor esfuerzo. El CRM local viejo (crm_app.py / ABRIR_CRM.bat) fue eliminado; src/legacy_db.py conserva el esquema SQLite que usan import_territorio.py y migrate_to_supabase.py.

