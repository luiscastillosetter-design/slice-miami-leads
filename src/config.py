"""Configuración central. Ajusta aquí lotes, pausas y pesos del score."""
import os
from pathlib import Path
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")
load_dotenv(ROOT / ".env.local", override=True)

INPUT_FILE = Path(os.getenv("SLICE_INPUT_FILE") or ROOT / "data" / "restaurants_input.txt")
OUTPUT_DIR = ROOT / "output"
DB_PATH = Path(os.getenv("SLICE_DB_PATH") or ROOT / "state.db")   # override p.ej. state_taquerias.db para no tocar state.db
BROWSER_PROFILE = ROOT / ".browser_profile"   # perfil aislado, en .gitignore

SEARCH_SUFFIX = os.getenv("SEARCH_SUFFIX", "Miami FL")

# --- Anti-bloqueo ---
BATCH_SIZE = 20
JITTER_MAPS = (4.0, 12.0)         # segundos entre consultas
JITTER_IG = (8.0, 20.0)
BATCH_PAUSE = (60.0, 180.0)       # pausa entre lotes
BACKOFF_BASE = 2.0
BACKOFF_MAX = 64.0
MAX_RETRIES = 4
MAX_CONSECUTIVE_BLOCKS = 3        # corte de seguridad

# --- Matching ---
MATCH_OK = 70       # similitud mínima (0-100) para aceptar el nombre
RECENT_DAYS = 60

# --- Scoring (pesos) ---
W = dict(open=25, phone=20, address=5, rating_reviews=10, recent=20, opportunity=15, instagram=5)
CUT_ALTA, CUT_MEDIA = 85, 55
MATCH_PENALTY = 35          # coincidencia dudosa (match_ok falso o similitud < MATCH_OK)
MATCH_CAP = CUT_ALTA - 1    # tope de score para coincidencias dudosas: nunca Alta limpia

# --- Zona objetivo (Miami / Doral y alrededores) ---
ZONA_SI = {c.lower() for c in [
    "Miami", "Doral", "Miami Beach", "Hialeah", "Hialeah Gardens", "Medley", "Miami Springs", "Miami Lakes",
    "Miami Gardens", "North Miami", "North Miami Beach", "Opa-locka", "Coral Gables", "South Miami",
    "Pinecrest", "Key Biscayne", "Kendall", "Sweetwater", "West Miami", "Westchester", "Cutler Bay",
    "Palmetto Bay", "Homestead", "Florida City", "Aventura", "Sunny Isles Beach", "Bal Harbour",
    "Surfside", "Bay Harbor Islands", "North Bay Village", "Virginia Gardens", "El Portal",
    "Biscayne Park", "Golden Beach", "Princeton", "Naranja", "Goulds", "Perrine", "Tamiami",
    "Fontainebleau", "The Crossings", "Olympia Heights", "Richmond West", "Coral Terrace"]}
# Broward sur y cercanos: revisar manualmente
ZONA_REVISAR = {c.lower() for c in [
    "Hollywood", "Hallandale Beach", "Pembroke Pines", "Miramar", "Cooper City", "Davie",
    "Fort Lauderdale", "Weston", "Pembroke Park", "West Park", "Dania Beach", "Sunrise", "Plantation"]}
ZONA_PENALTY = {"revisar": 10, "fuera_zona": 40}
