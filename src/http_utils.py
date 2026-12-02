"""Utilidades anti-bloqueo: jitter, backoff exponencial y excepción de bloqueo."""
import random, time


class BlockedError(Exception):
    """CAPTCHA / 'unusual traffic' / 429 detectado."""


def jitter(rng, label=""):
    t = random.uniform(*rng)
    time.sleep(t)
    return t


def with_backoff(fn, base, cap, retries):
    """Ejecuta fn(); ante error temporal reintenta con backoff exponencial + ruido.
    BlockedError se propaga tras agotar reintentos."""
    last = None
    for i in range(retries + 1):
        try:
            return fn()
        except BlockedError as e:
            last = e
        except Exception as e:  # errores temporales (timeouts, red)
            last = e
        if i < retries:
            wait = min(cap, base ** (i + 1)) + random.uniform(0, 1.5)
            print(f"   ↻ reintento {i+1}/{retries} en {wait:.0f}s ({type(last).__name__})")
            time.sleep(wait)
    raise last
