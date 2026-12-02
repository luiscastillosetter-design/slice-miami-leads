"""CLI: python -m src.pipeline maps [--limit N] [--reviews] | instagram | score"""
import argparse
import random
import time
from . import config as C, cache
from .http_utils import jitter, with_backoff, BlockedError


def load_names():
    raw = C.INPUT_FILE.read_bytes()
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("cp1252")   # el archivo de entrada puede venir en ANSI
    return [l.strip() for l in text.splitlines() if l.strip()]


def run_maps(limit, reviews):
    from .maps_extractor import MapsSession
    pending = [n for n in load_names() if cache.get("maps", n) is None]
    if limit:
        pending = pending[:limit]
    print(f"Maps: {len(pending)} pendientes (lotes de {C.BATCH_SIZE})")
    blocks = 0
    with MapsSession() as s:
        for i, name in enumerate(pending, 1):
            try:
                d = with_backoff(lambda: s.search(name, reviews),
                                 C.BACKOFF_BASE, C.BACKOFF_MAX, C.MAX_RETRIES)
                blocks = 0
            except BlockedError:
                blocks += 1
                print(f"BLOQUEO en '{name}' ({blocks}/{C.MAX_CONSECUTIVE_BLOCKS})")
                if blocks >= C.MAX_CONSECUTIVE_BLOCKS:
                    print("Corte de seguridad. Progreso guardado; reanuda mas tarde.")
                    return
                continue
            except Exception as e:
                d = {"estado": "error", "error": f"{type(e).__name__}: {e}"[:200]}
            d["input_name"] = name
            cache.put("maps", name, d)
            print(f"[{i}/{len(pending)}] {name} -> {d.get('nombre_encontrado')} | "
                  f"{d.get('estado')} | {d.get('telefono')}")
            if i % C.BATCH_SIZE == 0 and i < len(pending):
                p = random.uniform(*C.BATCH_PAUSE)
                print(f"-- pausa de lote {p:.0f}s --")
                time.sleep(p)
            else:
                jitter(C.JITTER_MAPS)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("phase", choices=["maps", "instagram", "score"])
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--reviews", action="store_true")
    a = ap.parse_args()
    if a.phase == "maps":
        run_maps(a.limit, a.reviews)
    elif a.phase == "instagram":
        from .ig_enricher import run_instagram
        run_instagram(a.limit, load_names())
    else:
        from .scorer import export
        export(load_names())


if __name__ == "__main__":
    main()
