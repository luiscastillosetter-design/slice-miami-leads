"""Reintenta registros desconocido/no_encontrado; solo sobrescribe si mejora."""
import random, time
from src import config as C, cache
from src.maps_extractor import MapsSession
from src.http_utils import with_backoff, BlockedError, jitter
from src.pipeline import load_names

BAD = ("desconocido", "no_encontrado")
names = [n for n in load_names() if (cache.get("maps", n) or {}).get("estado") in BAD]
print(f"Reintentando {len(names)}", flush=True)
rec = 0; blocks = 0
with MapsSession() as s:
    for i, n in enumerate(names, 1):
        try:
            d = with_backoff(lambda: s.search(n, True), C.BACKOFF_BASE, C.BACKOFF_MAX, C.MAX_RETRIES)
            blocks = 0
        except BlockedError:
            blocks += 1; print("BLOQUEO", n, flush=True)
            if blocks >= C.MAX_CONSECUTIVE_BLOCKS: break
            continue
        except Exception as e:
            print(f"[{i}] {n} ERROR {type(e).__name__}", flush=True); continue
        ok = d.get("estado") not in BAD
        rec += ok
        if ok:
            d["input_name"] = n; cache.put("maps", n, d)
        print(f"[{i}/{len(names)}] {n} -> {d.get('nombre_encontrado')} | {d.get('estado')} | {'RECUPERADO' if ok else 'sigue igual'}", flush=True)
        if i % C.BATCH_SIZE == 0 and i < len(names):
            time.sleep(random.uniform(*C.BATCH_PAUSE))
        else:
            jitter(C.JITTER_MAPS)
print(f"Recuperados {rec}/{len(names)}", flush=True)
