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
