"""CRM Slice Miami: funcion serverless (Vercel Python) sobre Supabase.
Reemplaza crm_app.py (SQLite local) manteniendo las mismas funciones del CRM.

Configuracion (variables de entorno, todas opcionales salvo las 3 primeras):
  SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY   conexion (solo servidor)
  CRM_PIN                                   PIN de acceso. Si falta, el CRM queda CERRADO (503)
  CRM_SESSION_SECRET                        secreto para firmar la cookie (si falta se deriva de la service key)
  CRM_CALENDAR_AUTHUSER                     cuenta Google para 'Agregar al Calendar' (default luiscastillosetter@gmail.com)
  CRM_ORIGENES                              lista (separada por comas) de grupos validos, se suma a los default
  CRM_WA_INGLES / CRM_WA_INFO               plantillas WhatsApp ({nombre}, {saludo})
  CRM_CACHE_TTL                             segundos de cache de lecturas (default 45)
  CRM_COOKIE_INSECURE=1                     solo para pruebas locales por http
"""
import hashlib
import hmac
import json
import logging
import os
import re
import threading
import time
import uuid
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler
from urllib.parse import quote, parse_qs

from supabase import create_client

try:
    import webs_telotengo  # apartado Webs Telotengo (/webs)
except ImportError:
    from api import webs_telotengo

log = logging.getLogger("crm")
logging.basicConfig(level=logging.INFO)

ORIGEN_279 = "Lista 279 (Doral/Miami)"
ORIGEN_TERR = "Territorio Pizzerías"
ORIGEN_TAQ = "Taquerías"
ESTADOS = ["Por llamar", "No contestó", "Recado dejado", "Cita Georel", "No interesa", "Número malo"]
FIELDS = ["estado", "contacto", "horario", "fecha_cita", "notas"]
COOKIE_NAME = "crm_auth"
SESSION_TTL = 60 * 60 * 24 * 30  # 30 dias, validado en el servidor
LOGIN_MAX_FAILS = 5              # por IP
LOGIN_GLOBAL_MAX_FAILS = 40      # todas las IP juntas
LOGIN_WINDOW = 15 * 60
PAGE_SIZE = 1000                 # tope de PostgREST por consulta

WA_INGLES_DEFAULT = ("Hi {nombre} team! My colleague Georel, Territory Manager at Slice in Miami, would like to stop "
                     "by for 2 minutes to say hello to the manager and show how Slice helps boost direct online "
                     "orders and reduce third-party delivery fees. What day and time would work best for you?")
WA_INFO_DEFAULT = ("Hola {saludo}, un gusto saludarte. Tal como conversamos por teléfono, te escribo de parte de "
                   "Georel de Slice: ayudamos a restaurantes independientes aquí en Miami a potenciar sus pedidos "
                   "online directos y su sistema de caja sin que las apps de delivery les quiten altas comisiones. "
                   "¿Qué día y hora te queda bien para que Georel pase 5 minuticos a mostrarte cómo funciona, "
                   "sin compromiso?")


def _env_list(name):
    return [s.strip() for s in os.environ.get(name, "").split(",") if s.strip()]


CONFIG = {
    "calendar_authuser": os.environ.get("CRM_CALENDAR_AUTHUSER") or "luiscastillosetter@gmail.com",
    "origenes": list(dict.fromkeys(["Manual", ORIGEN_TERR, ORIGEN_279, ORIGEN_TAQ] + _env_list("CRM_ORIGENES"))),
    "wa_ingles": os.environ.get("CRM_WA_INGLES") or WA_INGLES_DEFAULT,
    "wa_info": os.environ.get("CRM_WA_INFO") or WA_INFO_DEFAULT,
    "cache_ttl": int(os.environ.get("CRM_CACHE_TTL") or 45),
}

CITY1 = {"doral"}
ZIP1 = {"33172", "33178", "33166", "33122", "33126", "33182"}
CITY2 = {"medley", "hialeah", "hialeah gardens", "miami lakes", "miami springs", "virginia gardens",
         "fontainebleau", "westchester", "sweetwater", "opa-locka", "west miami", "tamiami",
         "olympia heights", "the crossings", "coral terrace"}
ZIP2 = {"33010", "33012", "33013", "33014", "33016", "33018", "33054", "33055", "33142", "33144",
        "33125", "33155", "33165", "33174", "33175", "33184", "33178"}
ZONA1, ZONA2, ZONA3 = "1 - Doral / Inmediato", "2 - Norte / Oeste Cercano", "3 - Centro / Sur Miami"
ZONA_NA = "4 - Sin ubicación"


class UserError(Exception):
    """Error de validacion cuyo mensaje es seguro mostrar al cliente."""
    def __init__(self, msg, code=400):
        super().__init__(msg)
        self.msg, self.code = msg, code


# ---------------------------------------------------------------- Supabase
_SB = None


def _sb():
    global _SB
    if _SB is None:
        _SB = create_client(os.environ["SUPABASE_URL"], os.environ["SUPABASE_SERVICE_ROLE_KEY"])
    return _SB


def _fetch_all(table, pk, cols="*"):
    """Lee TODA la tabla en paginas de PAGE_SIZE (PostgREST corta en 1000 filas por defecto)."""
    out, start = [], 0
    while True:
        rows = _sb().table(table).select(cols).order(pk).range(start, start + PAGE_SIZE - 1).execute().data or []
        out.extend(rows)
        if len(rows) < PAGE_SIZE:
            return out
        start += PAGE_SIZE


# ---------------------------------------------------------------- cache de lecturas
# Una instancia serverless guarda las 3 tablas en memoria CRM_CACHE_TTL segundos. Las escrituras
# parchean la copia en memoria (sin releer) e invalidan el payload ya armado.
_LOCK = threading.Lock()
_STATE = {"ts": 0.0, "raw": None, "payload": None}
_MANUAL_IDS = None


def _load_raw():
    global _MANUAL_IDS
    base = _fetch_all("slice_crm_leads_base", "input_name")
    gestion = {r["input_name"]: r for r in _fetch_all("slice_crm_gestion", "input_name")}
    manual = _fetch_all("slice_crm_manual_leads", "id")
    raw = {"base": base, "gestion": gestion, "manual": manual}
    with _LOCK:
        _STATE.update(ts=time.time(), raw=raw, payload=None)
        _MANUAL_IDS = {m["id"] for m in manual}
    return raw


def _raw(stale_ok=False):
    with _LOCK:
        raw, ts = _STATE["raw"], _STATE["ts"]
    if raw is not None and (stale_ok or time.time() - ts < CONFIG["cache_ttl"]):
        return raw
    return _load_raw()


def _patch(is_manual, lead_id, fields):
    with _LOCK:
        raw = _STATE["raw"]
        if raw is not None:
            if is_manual:
                for r in raw["manual"]:
                    if r["id"] == lead_id:
                        r.update(fields)
                        break
            else:
                raw["gestion"].setdefault(lead_id, {"input_name": lead_id}).update(fields)
        _STATE["payload"] = None


def _is_manual(lead_id):
    """Sin lecturas extra: usa los ids en memoria; si la instancia esta fria, una sola lectura liviana de ids."""
    global _MANUAL_IDS
    if _MANUAL_IDS is None:
        ids = {r["id"] for r in _fetch_all("slice_crm_manual_leads", "id", "id")}
        with _LOCK:
            _MANUAL_IDS = ids
    return lead_id in _MANUAL_IDS


# ---------------------------------------------------------------- utilidades
def parse_addr(addr):
    m = re.search(r",\s*([^,]+),\s*FL\s*(\d{5})?", addr or "") or re.search(r"^\s*([^,]+),\s*FL\s*(\d{5})?", addr or "", re.I)
    return (m.group(1).strip().lower(), m.group(2) or "") if m else ("", "")


def zona_ruta(addr):
    if not (addr or "").strip():
        return ZONA_NA
    city, zp = parse_addr(addr)
    if city in CITY1 or zp in ZIP1:
        return ZONA1
    if city in CITY2 or zp in ZIP2:
        return ZONA2
    return ZONA3


def norm_phone(t):
    """Normaliza a 1XXXXXXXXXX (EE.UU.). Devuelve '' si no es valido."""
    d = re.sub(r"\D", "", str(t or ""))
    if len(d) == 10:
        d = "1" + d
    return d if (len(d) == 11 and d[0] == "1") else ""


def _last10(t):
    d = re.sub(r"\D", "", str(t or ""))
    return d[-10:] if len(d) >= 10 else ""


def _text(v, n):
    return str(v if v is not None else "").strip()[:n]


# ---------------------------------------------------------------- autenticacion
def _pin_secret():
    return os.environ.get("CRM_PIN", "")


def _session_key():
    s = os.environ.get("CRM_SESSION_SECRET", "")
    if s:
        return s.encode()
    k = os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "")
    return hashlib.sha256(b"crm-session-v1|" + k.encode()).digest() if k else b""


def _configured():
    return bool(_pin_secret() and _session_key())


def _sign(ts, nonce):
    # el PIN entra en la firma (nunca viaja en la cookie): cambiar el PIN invalida todas las sesiones
    return hmac.new(_session_key(), f"{ts}.{nonce}|{_pin_secret()}".encode(), hashlib.sha256).hexdigest()


def _make_token():
    ts, nonce = str(int(time.time())), uuid.uuid4().hex[:16]
    return f"{ts}.{nonce}.{_sign(ts, nonce)}"


def _valid_token(tok):
    try:
        ts, nonce, sig = tok.split(".")
        age = time.time() - int(ts)
    except Exception:
        return False
    if age < 0 or age > SESSION_TTL:
        return False
    return hmac.compare_digest(sig.encode(), _sign(ts, nonce).encode())


def _is_authed(headers):
    if not _configured():
        return False  # falla cerrado
    c = SimpleCookie()
    try:
        c.load(headers.get("Cookie", ""))
    except Exception:
        return False
    return COOKIE_NAME in c and _valid_token(c[COOKIE_NAME].value)


_FAILS = {}


def _prune(now):
    for k in list(_FAILS):
        _FAILS[k] = [t for t in _FAILS[k] if now - t < LOGIN_WINDOW]
        if not _FAILS[k]:
            del _FAILS[k]


def _locked(ip):
    now = time.time()
    _prune(now)
    return len(_FAILS.get(ip, [])) >= LOGIN_MAX_FAILS or sum(len(v) for v in _FAILS.values()) >= LOGIN_GLOBAL_MAX_FAILS


def _fail(ip):
    _FAILS.setdefault(ip, []).append(time.time())


# ---------------------------------------------------------------- datos
def _gest(gestion, i):
    e = gestion.get(i) or {}
    return {"estado": e.get("estado") or "Por llamar", "contacto": e.get("contacto") or "",
            "horario": e.get("horario") or "", "fecha_cita": e.get("fecha_cita") or "",
            "notas": e.get("notas") or "", "solo_ingles": e.get("solo_ingles") or "no",
            "updated_at": e.get("updated_at"), "origen": e.get("origen_lista") or ORIGEN_279,
            "es_dup": e.get("es_duplicado") or "no", "dup_nota": e.get("dup_nota") or ""}


def _maps_url(nombre, direccion):
    return "https://www.google.com/maps/search/?api=1&query=" + quote(f"{nombre} {direccion or ''}")


def payload():
    with _LOCK:
        cached = _STATE["payload"]
        fresh = _STATE["raw"] is not None and time.time() - _STATE["ts"] < CONFIG["cache_ttl"]
    if cached is not None and fresh:
        return cached
    raw = _raw()
    base, gestion, manual = raw["base"], raw["gestion"], raw["manual"]
    en_terr = {r["dup_con"]: r["nombre"] for r in base if r.get("origen") == ORIGEN_TERR and r.get("dup_con")}
    nombres279 = {r["input_name"]: r["nombre"] for r in base if r.get("origen") == ORIGEN_279}

    out = []
    for r in base:
        i = r["input_name"]
        g = _gest(gestion, i)
        if r.get("origen") == ORIGEN_TERR:
            plat = r.get("plataforma")
            n, sr, cc = r.get("intentos") or 0, r.get("sin_respuesta") or 0, r.get("con_contacto") or 0
            info = f"Plataforma: {plat or '-'} · {n} intento(s): {sr} sin respuesta, {cc} con contacto/nota"
            if r.get("color_especial"):
                info += " · color especial en Excel"
            out.append({"id": i, "nombre": r["nombre"], "zona": r.get("zona_ruta") or zona_ruta(r.get("direccion")),
                        "score": 0, "prioridad": "", "tel": r.get("telefono"), "dir": r.get("direccion"),
                        "rating": "", "resenas": "", "web": "", "ig": "", "notas_lead": info,
                        "maps": _maps_url(r["nombre"], r.get("direccion")),
                        "accionable": bool(r.get("accionable")), "dup_con_nombre": nombres279.get(r.get("dup_con"), ""),
                        **g, "origen": ORIGEN_TERR})
        else:
            out.append({"id": i, "nombre": r["nombre"], "zona": r.get("zona_ruta") or zona_ruta(r.get("direccion")),
                        "score": r.get("score") or 0, "prioridad": r.get("prioridad") or "",
                        "tel": r.get("telefono"), "dir": r.get("direccion"),
                        "rating": r.get("rating") or "", "resenas": r.get("num_resenas") or "",
                        "web": r.get("sitio_web") or "", "ig": r.get("instagram") or "",
                        "notas_lead": r.get("notas_lead") or "", "maps": r.get("maps_url") or "",
                        "tambien_terr": en_terr.get(i, ""), **g, "origen": r.get("origen") or g["origen"]})

    for m in manual:
        out.append({"id": m["id"], "nombre": m["nombre"], "zona": m.get("zona") or zona_ruta(m.get("direccion")),
                    "score": 0, "prioridad": "", "tel": m.get("telefono"), "dir": m.get("direccion"), "rating": "",
                    "resenas": "", "web": "", "ig": "", "notas_lead": "",
                    "maps": _maps_url(m["nombre"], m.get("direccion")),
                    "estado": m.get("estado") or "Por llamar", "contacto": m.get("contacto") or "",
                    "horario": m.get("horario") or "", "fecha_cita": m.get("fecha_cita") or "",
                    "notas": m.get("notas") or "",
                    "solo_ingles": m.get("solo_ingles") or "no", "updated_at": m.get("updated_at"),
                    "origen": m.get("origen") or "Manual", "es_dup": "no", "dup_nota": "", "accionable": False,
                    "dup_con_nombre": ""})

    out.sort(key=lambda x: (x["zona"] or "", x["origen"] == ORIGEN_TERR, -(x["score"] or 0), x["nombre"] or ""))
    result = json.dumps({"estados": ESTADOS, "leads": out,
                         "config": {"calendar_authuser": CONFIG["calendar_authuser"],
                                    "origenes": CONFIG["origenes"]}}, ensure_ascii=False)
    with _LOCK:
        _STATE["payload"] = result
    return result


def save(d):
    lead_id = _text(d.get("id"), 200)
    if not lead_id:
        raise UserError("Falta el id del lead")
    vals = {k: str(d.get(k, ""))[:2000] for k in FIELDS}
    if vals["estado"] not in ESTADOS:
        vals["estado"] = "Por llamar"
    ing = "si" if str(d.get("solo_ingles", "no")).lower() in ("si", "sí", "true", "1") else "no"
    now = time.time()
    manual = _is_manual(lead_id)
    if manual:
        upd = {"estado": vals["estado"], "contacto": vals["contacto"], "horario": vals["horario"],
               "fecha_cita": vals["fecha_cita"], "notas": vals["notas"], "solo_ingles": ing, "updated_at": now}
        _sb().table("slice_crm_manual_leads").update(upd).eq("id", lead_id).execute()
    else:
        upd = {**vals, "solo_ingles": ing, "ts": now, "updated_at": now}
        _sb().table("slice_crm_gestion").upsert({"input_name": lead_id, **upd}, on_conflict="input_name").execute()
    _patch(manual, lead_id, upd)
    return {"ok": True, "updated_at": now}


def nuevo_lead_manual(d):
    nombre = _text(d.get("nombre"), 200)
    if not nombre:
        raise UserError("El nombre es obligatorio")
    tel = norm_phone(d.get("telefono"))
    if not tel:
        raise UserError("Teléfono inválido: usa 10 dígitos (ej. 305 123 4567)")
    origen = _text(d.get("origen") or "Manual", 100)
    if origen not in CONFIG["origenes"]:
        raise UserError("Origen no válido")
    raw = _raw(stale_ok=True)
    key = _last10(tel)
    for r in list(raw["base"]) + list(raw["manual"]):
        if _last10(r.get("telefono")) == key:
            raise UserError("Ese teléfono ya existe: " + _text(r.get("nombre"), 80), 409)
    direccion = _text(d.get("direccion"), 300)
    now = time.time()
    row = {"id": uuid.uuid4().hex[:8], "nombre": nombre, "telefono": tel, "direccion": direccion,
           "zona": zona_ruta(direccion), "contacto": _text(d.get("contacto"), 200),
           "horario": _text(d.get("horario"), 100), "origen": origen, "notas": _text(d.get("notas"), 1000),
           "estado": "Por llamar", "solo_ingles": "no", "ts": now, "updated_at": now}
    _sb().table("slice_crm_manual_leads").insert(row).execute()
    with _LOCK:
        if _STATE["raw"] is not None:
            _STATE["raw"]["manual"].append(row)
        if _MANUAL_IDS is not None:
            _MANUAL_IDS.add(row["id"])
        _STATE["payload"] = None
    return {"ok": True, "id": row["id"], "nombre": nombre, "zona": row["zona"], "updated_at": now}


def _find_lead(lead_id):
    raw = _raw(stale_ok=True)
    for m in raw["manual"]:
        if m["id"] == lead_id:
            return {"nombre": m["nombre"], "tel": m.get("telefono"), "manual": True,
                    "contacto": m.get("contacto") or "", "estado": m.get("estado") or "Por llamar"}
    for b in raw["base"]:
        if b["input_name"] == lead_id:
            g = raw["gestion"].get(lead_id) or {}
            return {"nombre": b["nombre"], "tel": b.get("telefono"), "manual": False,
                    "contacto": g.get("contacto") or "", "estado": g.get("estado") or "Por llamar"}
    return None


def _wa_text(tpl, nombre, saludo):
    return tpl.replace("{nombre}", nombre or "").replace("{saludo}", saludo or "")


def whatsapp_opcion(lead_id, opcion):
    if opcion not in ("ingles", "info"):
        raise UserError("Opción inválida")
    lead = _find_lead(lead_id)
    if not lead:
        raise UserError("Lead no encontrado", 404)
    phone = norm_phone(lead["tel"])
    if not phone:
        raise UserError("Teléfono vacío o inválido")
    now = time.time()
    if opcion == "ingles":
        estado = "Recado dejado" if lead["estado"] == "Por llamar" else lead["estado"]
        fields = {"solo_ingles": "si", "estado": estado, "updated_at": now}
        msg = _wa_text(CONFIG["wa_ingles"], lead["nombre"], lead["nombre"])
    else:
        estado = lead["estado"]
        fields = {"updated_at": now}
        msg = _wa_text(CONFIG["wa_info"], lead["nombre"], lead["contacto"] or lead["nombre"])
    if lead["manual"]:
        _sb().table("slice_crm_manual_leads").update(fields).eq("id", lead_id).execute()
    else:
        _sb().table("slice_crm_gestion").upsert({"input_name": lead_id, "ts": now, **fields},
                                                on_conflict="input_name").execute()
    _patch(lead["manual"], lead_id, fields)
    return {"ok": True, "phone": phone, "msg": msg, "estado": estado, "updated_at": now,
            "solo_ingles": "si" if opcion == "ingles" else None}


# ---------------------------------------------------------------- HTTP
class handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, body, ctype="application/json; charset=utf-8", code=200, headers=None):
        b = body if isinstance(body, bytes) else body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(b)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(b)

    def _err(self, msg, code):
        self._send(json.dumps({"ok": False, "error": msg}, ensure_ascii=False), code=code)

    def _ip(self):
        h = self.headers
        for k in ("x-vercel-forwarded-for", "x-real-ip"):
            if h.get(k):
                return h.get(k).split(",")[0].strip()
        return (h.get("x-forwarded-for") or "").split(",")[0].strip() or self.client_address[0]

    def _same_origin(self):
        o = self.headers.get("Origin")
        if not o:
            return True
        return re.sub(r"^https?://", "", o).split("/")[0] == (self.headers.get("Host") or "")

    def _login_page(self, error="", code=None, nxt="/"):
        err_html = f'<p style="color:#c00;margin:0 0 10px">{error}</p>' if error else ""
        html = f"""<!doctype html><html lang="es"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
        <title>Acceso CRM Slice Miami</title>
        <body style="font-family:system-ui;background:#1f3864;height:100vh;margin:0;display:flex;align-items:center;justify-content:center">
        <form method="POST" action="/api/login{'?next=/webs' if nxt == '/webs' else ''}" style="background:#fff;padding:30px;border-radius:12px;width:280px;text-align:center">
        <h2 style="margin:0 0 15px">{'Webs Telotengo' if nxt == '/webs' else 'CRM Slice Miami'}</h2>{err_html}
        <input name="pin" type="password" placeholder="PIN de acceso" autofocus style="width:100%;padding:10px;font-size:18px;text-align:center;border:1px solid #ccc;border-radius:6px;margin-bottom:12px">
        <button style="width:100%;padding:10px;background:#1f3864;color:#fff;border:0;border-radius:6px;font-size:15px;font-weight:700">Entrar</button>
        </form></body></html>"""
        self._send(html, "text/html; charset=utf-8", code or (401 if error else 200))

    def do_GET(self):
        path = self.path.split("?")[0]
        if not _configured():
            log.error("CRM_PIN / secreto de sesion sin configurar: acceso denegado")
            if path in ("/", "/index.html"):
                return self._send("<h3>CRM no configurado (falta CRM_PIN).</h3>", "text/html; charset=utf-8", 503)
            return self._err("No configurado", 503)
        if path in ("/", "/index.html"):
            if not _is_authed(self.headers):
                return self._login_page()
            return self._send(CRM_PAGE, "text/html; charset=utf-8")
        if path in ("/webs", "/webs/"):
            if not _is_authed(self.headers):
                return self._login_page(nxt="/webs")
            return self._send(CRM_PAGE, "text/html; charset=utf-8")
        if path == "/api/webs/prospectos":
            if not _is_authed(self.headers):
                return self._err("No autorizado", 401)
            try:
                return self._send(webs_telotengo.payload(_sb, CONFIG["cache_ttl"]))
            except Exception:
                log.exception("GET /api/webs/prospectos fallo")
                return self._err("Error interno. Intenta de nuevo.", 500)
        if not _is_authed(self.headers):
            return self._err("No autorizado", 401)
        if path == "/api/leads":
            try:
                return self._send(payload())
            except Exception:
                log.exception("GET /api/leads fallo")
                return self._err("Error interno. Intenta de nuevo.", 500)
        if path == "/favicon.ico":
            self.send_response(204)
            self.end_headers()
            return
        self._err("No encontrado", 404)

    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0) or 0)
        body = self.rfile.read(min(length, 200_000)) if length else b""
        path = self.path.split("?")[0]
        if not _configured():
            log.error("CRM_PIN / secreto de sesion sin configurar: acceso denegado")
            return self._err("No configurado", 503)
        if not self._same_origin():
            return self._err("Origen no permitido", 403)

        if path == "/api/login":
            ip = self._ip()
            nxt = "/webs" if "next=/webs" in self.path else "/"
            if _locked(ip):
                return self._login_page("Demasiados intentos. Espera 15 minutos.", 429, nxt)
            qs = parse_qs(body.decode("utf-8", "ignore"))
            pin = (qs.get("pin") or [""])[0]
            nxt = "/webs" if (qs.get("next") or [""])[0] == "/webs" or "next=/webs" in self.path else "/"
            if hmac.compare_digest(pin.encode(), _pin_secret().encode()):
                _FAILS.pop(ip, None)
                cookie = SimpleCookie()
                cookie[COOKIE_NAME] = _make_token()
                cookie[COOKIE_NAME]["path"] = "/"
                cookie[COOKIE_NAME]["max-age"] = SESSION_TTL
                cookie[COOKIE_NAME]["httponly"] = True
                cookie[COOKIE_NAME]["samesite"] = "Lax"
                if os.environ.get("CRM_COOKIE_INSECURE") != "1":
                    cookie[COOKIE_NAME]["secure"] = True
                nxt = (parse_qs(self.path.split("?", 1)[1]).get("next") or [""])[0] if "?" in self.path else ""
                self.send_response(302)
                self.send_header("Location", "/webs" if nxt == "/webs" else "/")
                self.send_header("Set-Cookie", cookie[COOKIE_NAME].OutputString())
                self.end_headers()
                return
            _fail(ip)
            log.warning("login fallido desde %s", ip)
            time.sleep(0.6)
            return self._login_page("PIN incorrecto", nxt=nxt)

        if not _is_authed(self.headers):
            return self._err("No autorizado", 401)
        if path not in ("/api/save", "/api/whatsapp", "/api/leads/nuevo", "/api/whatsapp_opcion", "/api/webs/save", "/api/webs/nuevo"):
            return self._err("No encontrado", 404)
        try:
            try:
                d = json.loads(body or b"{}")
                assert isinstance(d, dict)
            except Exception:
                raise UserError("Solicitud inválida")
            if path == "/api/webs/save":
                result = webs_telotengo.save(_sb, d, UserError)
            elif path == "/api/webs/nuevo":
                result = webs_telotengo.crear(_sb, d, UserError, CONFIG["cache_ttl"])
            elif path == "/api/whatsapp":
                result = whatsapp_opcion(_text(d.get("id"), 200), "ingles")
            elif path == "/api/leads/nuevo":
                result = nuevo_lead_manual(d)
            elif path == "/api/whatsapp_opcion":
                result = whatsapp_opcion(_text(d.get("id"), 200), _text(d.get("opcion"), 20))
            else:
                result = save(d)
            self._send(json.dumps(result, ensure_ascii=False))
        except UserError as e:
            self._err(e.msg, e.code)
        except Exception:
            log.exception("POST %s fallo", path)
            self._err("Error interno. Intenta de nuevo.", 500)


PAGE = r"""<!doctype html><html lang="es"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>CRM Slice Miami</title><style>
*{box-sizing:border-box}body{font:14px system-ui,Segoe UI,sans-serif;margin:0;background:#f3f4f6;color:#111}
header{position:sticky;top:0;background:#1f3864;color:#fff;padding:10px 16px;z-index:5;display:flex;gap:10px;flex-wrap:wrap;align-items:center}
header h1{font-size:17px;margin:0 10px 0 0}header select,header input{padding:7px;border-radius:6px;border:0;font-size:14px}
#cnt{margin-left:auto;font-size:13px}.card{background:#fff;margin:10px 16px;border-radius:10px;padding:12px 14px;border-left:6px solid #999;box-shadow:0 1px 3px #0002}
.z1{border-color:#2e9e4f}.z2{border-color:#e0a800}.z3{border-color:#3b82c4}.top{display:flex;gap:10px;align-items:baseline;flex-wrap:wrap}
.nm{font-weight:700;font-size:16px}.sc{background:#1f3864;color:#fff;border-radius:12px;padding:1px 9px;font-size:12px}
.tel{font-size:16px;font-weight:700;color:#0a5}.meta{color:#555;margin:3px 0;font-size:13px}.zt{font-size:12px;font-weight:600}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:8px;margin-top:8px}
.grid label{font-size:11px;color:#666;display:block}.grid input,.grid select,.grid textarea{width:100%;padding:6px;border:1px solid #ccc;border-radius:6px;font:inherit}
.grid .n{grid-column:1/-1}textarea{height:50px;resize:vertical}.btns{margin-top:8px;display:flex;gap:8px;align-items:center;flex-wrap:wrap}
.wa{background:#128c7e;color:#fff}.call{background:#0066cc;color:#fff}.sms{background:#ff9500;color:#fff}.cal{background:#4285f4;color:#fff}.rep{background:#f59e0b;color:#111}.bt{background:#7c3aed;color:#fff;border-radius:4px;padding:1px 8px;font-size:11px;font-weight:700}.b279{background:#e5e7eb;color:#374151;border-radius:4px;padding:1px 8px;font-size:11px;font-weight:700}.bd{background:#dc2626;color:#fff;border-radius:4px;padding:1px 8px;font-size:11px;font-weight:700}.vis{margin:6px 0;padding:6px 10px;border-radius:6px;background:#eef2ff;font-size:13px}.vis.v1{background:#dcfce7;border:1px solid #16a34a}.vis.v4{background:#f3f4f6;color:#777}.ing{font-size:12px;color:#b45309;font-weight:700}
#toast{position:fixed;bottom:20px;left:50%;transform:translateX(-50%);background:#111;color:#fff;padding:12px 20px;border-radius:8px;display:none;z-index:9;font-size:15px;box-shadow:0 4px 12px #0006}
button{padding:8px 14px;border:0;border-radius:6px;font-weight:600;cursor:pointer;font-size:13px}.sv{background:#2e9e4f;color:#fff}.cp{background:#25d366;color:#fff}.new{background:#6366f1;color:#fff}
.next{outline:3px solid #6366f1}.nc{background:#f97316;color:#fff}#hint{font-size:11px;opacity:.8}.msg{font-size:12px;color:#2e9e4f}a{color:#0563c1}.done{opacity:.6}
#modal{display:none;position:fixed;top:0;left:0;width:100%;height:100%;background:#0007;z-index:10;align-items:center;justify-content:center}
#modal.show{display:flex}
#modal-content{background:#fff;border-radius:12px;padding:20px;max-width:600px;width:90%;box-shadow:0 20px 25px #0002}
#modal-content h2{margin:0 0 15px 0;font-size:18px}
.modal-grid{display:grid;grid-template-columns:1fr 1fr;gap:12px}
.modal-grid .full{grid-column:1/-1}
.modal-grid input,.modal-grid textarea,.modal-grid select{width:100%;padding:8px;border:1px solid #ccc;border-radius:6px;font:inherit}
.modal-grid textarea{height:60px;resize:vertical}
.modal-btns{display:flex;gap:8px;margin-top:15px;justify-content:flex-end}
#wa-selector{display:none;position:fixed;top:50%;left:50%;transform:translate(-50%,-50%);background:#fff;border-radius:12px;padding:20px;box-shadow:0 20px 25px #0002;z-index:11}
#wa-selector.show{display:block}
.wa-opt{background:#f0f0f0;border:1px solid #ccc;padding:12px;border-radius:8px;cursor:pointer;margin:8px 0;text-align:left}
.wa-opt:hover{background:#e0e0e0}
.wa-opt-title{font-weight:700;font-size:14px}
.wa-opt-desc{font-size:12px;color:#555;margin-top:4px}
""" + webs_telotengo.EMBED_CSS + r"""</style>""" + webs_telotengo.TYPEBAR + r"""<header><h1>CRM Slice Miami</h1>
<select id="fz"><option value="">Todas las zonas</option></select><select id="fe"><option value="">Todos los estados</option></select>
<input id="q" placeholder="Buscar por nombre..." size="26"><button class="rep" onclick="rep()">Reporte del día (Copiar para Sheets)</button><button class="new" onclick="abrirAgregar()">+ Agregar nuevo</button><select id="fo"><option value="">Origen: Todos</option></select><label style="font-size:13px;display:flex;align-items:center;gap:4px"><input type="checkbox" id="fq" checked style="width:auto"> Cola de llamadas</label><button class="rep" onclick="repT()">Reporte Territorio para Georel (Copiar Sheets)</button><span id="cnt"></span><span id="hint">Ctrl+Enter guardar y siguiente · Alt+N no contestó + recado · Alt+↑/↓ moverse</span></header><div id="list"></div><div id="toast"></div>
<div id="modal"><div id="modal-content"><h2>+ Nuevo Restaurante</h2><div class="modal-grid"><div class="full"><label>Nombre del restaurante *</label><input id="nm" placeholder="Ej: Pizzería San Miguel"></div><div><label>Teléfono *</label><input id="tel" placeholder="Ej: 305 123 4567"></div><div><label>Ciudad/ZIP</label><input id="dir" placeholder="Ej: Doral, FL 33172"></div><div><label>Contacto / Encargado</label><input id="contact" placeholder="Ej: Juan"></div><div><label>Mejor horario</label><input id="hrs" placeholder="Ej: 11am-2pm, 5pm-10pm"></div><div><label>Origen</label><select id="src"><option value="Manual">Manual</option></select></div><div class="full"><label>Notas iniciales</label><textarea id="note" placeholder="Ej: Recomendado por..."></textarea></div></div><div class="modal-btns"><button class="sv" onclick="createNew()">Crear</button><button class="bt" onclick="closeNewModal()">Cancelar</button></div></div></div>
<div id="wa-selector"><div><h3 style="margin:0 0 15px 0;font-size:16px">Selecciona mensaje de WhatsApp</h3><div class="wa-opt" onclick="sendWAMsg('ingles')"><div class="wa-opt-title">🇺🇸 Hablan solo inglés</div><div class="wa-opt-desc">Marca solo inglés, cambia estado a "Recado dejado"</div></div><div class="wa-opt" onclick="sendWAMsg('info')"><div class="wa-opt-title">📋 Pidieron info del servicio</div><div class="wa-opt-desc">Envía info personalizada del servicio de Slice</div></div><div style="text-align:right;margin-top:15px"><button class="bt" onclick="closeWASelector()">Cancelar</button></div></div></div>
<script>
let D=[],E=[],CFG={},waLead=null,waIdx=null;const $=id=>document.getElementById(id);
const esc=s=>String(s==null?'':s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
function showNewModal(){$('modal').classList.add('show');}
function closeNewModal(){$('modal').classList.remove('show');['nm','tel','dir','contact','hrs','src','note'].forEach(id=>$(id).value='');$('src').value='Manual';}
function showWASelector(i){waLead=D[i].id;waIdx=i;$('wa-selector').classList.add('show');}
function closeWASelector(){$('wa-selector').classList.remove('show');waLead=null;}
async function createNew(){const n=$('nm').value.trim();const t=$('tel').value.trim();if(!n||!t){toast('⚠ Nombre y teléfono son obligatorios');return;}
 try{const r=await fetch('/api/leads/nuevo',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({nombre:n,telefono:t,direccion:$('dir').value.trim(),contacto:$('contact').value.trim(),horario:$('hrs').value.trim(),origen:$('src').value,notas:$('note').value.trim()})});
 if(!r.ok){let er='';try{er=(await r.json()).error}catch(_){}toast('✖ '+(er||'Error '+r.status));return;}const j=await r.json();if(j.ok){toast('✔ Restaurante creado: '+j.nombre);closeNewModal();load();}else{toast('✖ '+j.error);}}catch(e){console.error('Exception:',e);toast('✖ Excepción: '+e.message);}}
async function sendWAMsg(opt){if(!waLead){toast('Error: lead no encontrado');return;}const wi=waIdx;
 const r=await fetch('/api/whatsapp_opcion',{method:'POST',body:JSON.stringify({id:waLead,opcion:opt})});
 if(!r.ok){const j=await r.json();toast('✖ '+((j&&j.error)||'Error '+r.status));closeWASelector();return;}const j=await r.json();if(!j.ok){toast('✖ '+j.error);closeWASelector();return;}
 closeWASelector();const p='+'+j.phone;const msg=j.msg;let left=false;const f=()=>left=true;window.addEventListener('blur',f,{once:true});
 location.href='whatsapp://send?phone='+j.phone+'&text='+encodeURIComponent(msg);
 setTimeout(()=>{window.removeEventListener('blur',f);if(!left)window.open('https://wa.me/'+j.phone+'?text='+encodeURIComponent(msg),'_blank');},2000);
 const x=D[wi];if(x){x.estado=j.estado||x.estado;if(opt=='ingles')x.solo_ingles='si';x.updated_at=j.updated_at||Date.now()/1000;const c=$('c'+wi);if(c){c.querySelector('[data-k=estado]').value=x.estado;const ck=c.querySelector('[data-k=solo_ingles]');if(ck)ck.checked=x.solo_ingles=='si';}}toast('✔ WhatsApp abierto');}
const PRIO={alta:0,media:1,baja:2};
const MALOSQ=['No interesa','Número malo'];
function safeUrl(u){u=String(u||'').trim();if(!u)return'';if(/^https?:\/\//i.test(u))return u;if(/^[a-z][a-z0-9+.-]*:/i.test(u))return'';return /^[\w-]+(\.[\w-]+)+/.test(u)?'https://'+u:'';}
function fillSel(id,first,vals){const s=$(id),cur=s.value;s.innerHTML='';s.add(new Option(first,''));vals.forEach(v=>s.add(new Option(v,v)));if(vals.includes(cur))s.value=cur;}
async function load(){const r=await fetch('/api/leads');if(r.status==401){location.href='/';return;}if(!r.ok){toast('✖ No se pudo cargar ('+r.status+')');return;}
 const R=await r.json();D=R.leads;E=R.estados;CFG=R.config||{};
 fillSel('fz','Todas las zonas',[...new Set(D.map(x=>x.zona))].sort());fillSel('fe','Todos los estados',E);
 fillSel('fo','Origen: Todos',[...new Set(D.map(x=>x.origen).filter(Boolean))].sort());
 const src=$('src');src.innerHTML='';(CFG.origenes||['Manual']).forEach(v=>src.add(new Option(v,v)));render();}
function badge(x){if(x.origen=='Territorio Pizzerías')return '<span class="bt">TERRITORIO PIZZERÍAS</span>';
 if((x.origen||'').includes('279'))return '<span class="sc">'+esc(x.score)+'</span><span class="b279">LISTA 279</span>';
 if(x.origen==='Manual')return '<span class="bt" style="background:#6366f1">MANUAL</span>';
 return '<span class="bt" style="background:#0d9488">'+esc(String(x.origen||'').toUpperCase())+'</span>';}
function visibles(){const z=$('fz').value,e=$('fe').value,q=$('q').value.toLowerCase(),o=$('fo').value,qq=$('fq').checked,T='Territorio Pizzerías';
 const L=D.filter(x=>(!o||x.origen===o)&&(!z||x.zona==z)&&(!e||x.estado==e)&&(!q||x.nombre.toLowerCase().includes(q))&&!(qq&&!e&&MALOSQ.includes(x.estado)));
 if(qq){const er=s=>({'Por llamar':0,'No contestó':1,'Recado dejado':2}[s]??3);
  L.sort((a,b)=>(a.zona||'').localeCompare(b.zona||'')||((PRIO[a.prioridad]??3)-(PRIO[b.prioridad]??3))||((b.score||0)-(a.score||0))||(a.origen==T&&b.origen==T?nivel(a)-nivel(b):0)||(er(a.estado)-er(b.estado))||a.nombre.localeCompare(b.nombre));}
 else if(o==T||!o)L.sort((a,b)=>(+(a.origen==T)-+(b.origen==T))||(a.origen==T?nivel(a)-nivel(b):0));
 return L;}
function render(){const L=visibles(),qq=$('fq').checked;
 $('cnt').textContent=L.length+' de '+D.length+' leads'+(qq?' · cola activa':'');
 $('list').innerHTML=L.map((x,k)=>{const i=D.indexOf(x),c=(x.zona||'?')[0];const telDigits=(x.tel||'').replace(/\D/g,'');const tel11=(telDigits.length==10?'1':'')+telDigits;const web=safeUrl(x.web);
 return `<div class="card z${c} ${MALOSQ.includes(x.estado)?'done':''} ${k==0&&qq?'next':''}" id="c${i}">
 <div class="top"><span class="nm">${esc(x.nombre)}</span>${badge(x)}${x.es_dup=='si'?'<span class="bd" title="'+esc(x.dup_nota)+'">DUPLICADO'+(x.dup_con_nombre?' · ya en Lista 279: '+esc(x.dup_con_nombre):'')+'</span>':''}${x.tambien_terr?'<span class="bd">También en MI TERRITORIO: '+esc(x.tambien_terr)+'</span>':''}<span class="zt">${esc(x.zona)}</span>${x.solo_ingles=='si'?'<span class="ing">SOLO INGLÉS</span>':''}</div>
 <div style="font-size:16px;font-weight:700;color:#0a5;margin:6px 0">${esc(x.tel)||'SIN TELÉFONO'}</div>
 ${x.origen=='Territorio Pizzerías'||x.contacto||x.horario||x.fecha_cita?visita(x):''}
 <div class="meta">${esc(x.dir)}${x.rating?' · ⭐'+esc(x.rating)+' ('+esc(x.resenas)+')':''} · ${esc(x.notas_lead)}${web?' · <a target=_blank rel="noopener noreferrer" href="'+esc(web)+'">web</a>':''}${x.ig?' · IG '+esc(x.ig):''} · <a target=_blank rel="noopener noreferrer" href="https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(x.nombre+' '+(x.dir||''))}">mapa</a></div>
 <div class="grid"><div><label>Estado</label><select data-k=estado>${E.map(s=>`<option ${s==x.estado?'selected':''}>${s}</option>`).join('')}</select></div>
 <div><label>Contacto / encargado</label><input data-k=contacto value="${esc(x.contacto)}"></div>
 <div><label>Mejor horario</label><input data-k=horario value="${esc(x.horario)}"></div>
 <div><label>Fecha cita Georel</label><input data-k=fecha_cita value="${esc(x.fecha_cita)}" placeholder="ej. Mar 3 pm"><input type="datetime-local" title="Elegir fecha y hora exacta" onchange="pick(${i},this)" style="margin-top:4px"></div>
 <div><label>Idioma</label><label style="font-size:13px;color:#111"><input type="checkbox" style="width:auto" data-k=solo_ingles ${x.solo_ingles=='si'?'checked':''}> Solo en inglés</label></div>
 <div class="n"><label>Notas de llamada</label><textarea data-k=notas>${esc(x.notas)}</textarea></div></div>
 <div class="btns"><button class="sv" onclick="sv(${i})">Guardar</button><button class="nc" title="Alt+N" onclick="nc(${i},true)">📵 No contestó + recado</button><button class="cp" onclick="cp(${i})">Copiar ficha</button>${x.tel?`<button class="call" onclick="location.href='tel:+${tel11}'">📞 Llamar</button><button class="sms" onclick="location.href='sms:+${tel11}?body=${encodeURIComponent('Hola! Contacto de Slice Miami.')}'">💬 SMS</button>`:''}<button class="wa" onclick="showWASelector(${i})">WhatsApp</button><button class="cal" onclick="cal(${i})">Agregar al Calendar</button><span class="msg" id="m${i}"></span></div></div>`;}).join('');}
function vals(i){const x=D[i];document.querySelectorAll('#c'+i+' [data-k]').forEach(el=>x[el.dataset.k]=el.type=='checkbox'?(el.checked?'si':'no'):el.value);return x;}
async function sv(i,adv){const x=vals(i);
 try{const r=await fetch('/api/save',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({id:x.id,estado:x.estado,contacto:x.contacto,horario:x.horario,fecha_cita:x.fecha_cita,notas:x.notas,solo_ingles:x.solo_ingles})});
  const j=await r.json().catch(()=>({}));
  if(r.ok&&j.ok!==false){x.updated_at=j.updated_at||Date.now()/1000;flash(i,'✔ Guardado',true);$('c'+i).classList.toggle('done',MALOSQ.includes(x.estado));if(adv)goNext(i);return true;}
  flash(i,'✖ '+(j.error||'Error '+r.status),false);}catch(e){flash(i,'✖ Sin conexión',false);}return false;}
function nc(i,adv){const c=$('c'+i);if(!c)return;const t=new Date();const st=p2(t.getMonth()+1)+'/'+p2(t.getDate())+' '+p2(t.getHours())+':'+p2(t.getMinutes());
 c.querySelector('[data-k=estado]').value='Recado dejado';const ta=c.querySelector('[data-k=notas]');ta.value=(ta.value.trim()?ta.value.trim()+'\n':'')+st+' No contestó, recado dejado';return sv(i,adv);}
function cardIdx(){return [...document.querySelectorAll('#list .card')].map(c=>+c.id.slice(1));}
function goNext(i,dir){const v=cardIdx(),k=v.indexOf(i),n=v[k+(dir||1)];if(n==null){toast(dir<0?'Inicio de la cola':'Fin de la cola');return;}
 const c=$('c'+n);c.scrollIntoView({block:'center',behavior:'smooth'});const s=c.querySelector('[data-k=estado]');if(s)s.focus({preventScroll:true});}
async function cp(i){const x=vals(i);const t=[`*${x.nombre}*`,`📞 ${x.tel||'sin teléfono'}`,`📍 ${x.dir}`,`⭐ ${x.rating} (${x.resenas} reseñas)`,
 x.web?`🌐 ${x.web}`:'🌐 sin sitio web propio',x.ig?`📸 ${x.ig}`:'',x.contacto?`👤 Encargado: ${x.contacto}`:'',x.horario?`🕒 Mejor horario: ${x.horario}`:'',
 x.fecha_cita?`📅 Cita Georel: ${x.fecha_cita}`:'',x.solo_ingles=='si'?'🇺🇸 Solo inglés: SÍ (WhatsApp inglés enviado)':'',`Estado: ${x.estado}`,x.notas?`📝 ${x.notas}`:'',`🗺️ ${x.maps}`].filter(Boolean).join('\n');
 try{await navigator.clipboard.writeText(t)}catch(e){const a=document.createElement('textarea');a.value=t;document.body.append(a);a.select();document.execCommand('copy');a.remove();}
 $('m'+i).textContent='✔ Ficha copiada';$('m'+i).style.color='#25a244';setTimeout(()=>$('m'+i).textContent='',2500);}

function toast(t){const e=$('toast');e.textContent=t;e.style.display='block';clearTimeout(toast.t);toast.t=setTimeout(()=>e.style.display='none',5000);}
function flash(i,t,ok){const m=$('m'+i);if(!m)return;m.textContent=t;m.style.color=ok?'#2e9e4f':'#c00';setTimeout(()=>m.textContent='',3500);}
function city(x){const m=(x.dir||'').match(/,\s*([^,]+),\s*FL/)||(x.dir||'').match(/^\s*([^,]+),\s*FL/i);return m?m[1].trim():(x.zona||'').replace(/^\d\s*-\s*/,'');}
function phone(t){let d=String(t||'').replace(/\D/g,'');if(d.length==10)d='1'+d;return d;}
const MESES={ene:0,jan:0,feb:1,mar:2,abr:3,apr:3,may:4,jun:5,jul:6,ago:7,aug:7,sep:8,set:8,oct:9,nov:10,dic:11,dec:11};
const DIAS={dom:0,sun:0,lun:1,mon:1,mar:2,tue:2,mie:3,wed:3,jue:4,thu:4,vie:5,fri:5,sab:6,sat:6};
function parseCita(t){t=(t||'').toLowerCase().normalize('NFD').replace(/[̀-ͯ]/g,'').trim();if(!t)return null;
 const now=new Date();let d=null,h=null,mi=0,ex=false,m;
 m=t.match(/(\d{4})-(\d{1,2})-(\d{1,2})/);if(m)d=new Date(+m[1],m[2]-1,+m[3]);
 if(!d&&(m=t.match(/(\d{1,2})[\/-](\d{1,2})(?:[\/-](\d{2,4}))?/))){let y=m[3]?+m[3]:now.getFullYear();if(y<100)y+=2000;d=new Date(y,m[1]-1,+m[2]);}
 if(!d&&(m=t.match(/\b(ene|jan|feb|mar|abr|apr|may|jun|jul|ago|aug|sep|set|oct|nov|dic|dec)[a-z]*\.?\s+(\d{1,2})\b(?!\s*(?:am|pm|a\.m|p\.m|:))/))){d=new Date(now.getFullYear(),MESES[m[1]],+m[2]);}
 if(!d&&(m=t.match(/\b(\d{1,2})\s+(?:de\s+)?(ene|jan|feb|mar|abr|apr|may|jun|jul|ago|aug|sep|set|oct|nov|dic|dec)/))){d=new Date(now.getFullYear(),MESES[m[2]],+m[1]);}
 if(!d&&/\b(hoy|today)\b/.test(t))d=new Date(now.getFullYear(),now.getMonth(),now.getDate());
 if(!d&&/\b(manana|tomorrow)\b/.test(t))d=new Date(now.getFullYear(),now.getMonth(),now.getDate()+1);
 if(!d&&(m=t.match(/\b(dom|sun|lun|mon|mar|tue|mie|wed|jue|thu|vie|fri|sab|sat)[a-z]*\b/))){d=new Date(now.getFullYear(),now.getMonth(),now.getDate());d.setDate(d.getDate()+(DIAS[m[1]]-d.getDay()+7)%7);}
 const rest=t.replace(/\d{4}-\d{1,2}-\d{1,2}/,'').replace(/\d{1,2}[\/-]\d{1,2}([\/-]\d{2,4})?/,'');
 if(m=rest.match(/(\d{1,2})(?::(\d{2}))?\s*(am|pm|a\.m\.|p\.m\.)/)){h=+m[1]%12;if(/^p/.test(m[3]))h+=12;mi=+(m[2]||0);ex=true;}
 else if(m=rest.match(/\b(\d{1,2}):(\d{2})\b/)){h=+m[1];mi=+m[2];ex=true;}
 else if(m=rest.match(/\b(?:a las|at)\s+(\d{1,2})\b/)){h=+m[1];if(h<8)h+=12;ex=true;}
 if(!d&&!ex)return null;if(!d)d=new Date(now.getFullYear(),now.getMonth(),now.getDate());
 if(ex)d.setHours(h,mi,0,0);else d.setHours(10,0,0,0);
 return {start:d,exact:ex};}
const p2=n=>String(n).padStart(2,'0');
const fdt=d=>''+d.getFullYear()+p2(d.getMonth()+1)+p2(d.getDate())+'T'+p2(d.getHours())+p2(d.getMinutes())+'00';
function cal(i){const x=vals(i);let c=parseCita(x.fecha_cita),note='';
 if(!c){const n=new Date();n.setDate(n.getDate()+1);n.setHours(10,0,0,0);c={start:n,exact:false};note=' (sin fecha/hora: mañana 10:00, ajústala en Calendar)';}
 else if(!c.exact)note=' (sin hora exacta: 10:00, ajústala en Calendar)';
 const end=new Date(c.start.getTime()+30*60000);
 const det=[`Teléfono: ${x.tel||'-'}`,x.contacto?`Contacto/encargado: ${x.contacto}`:'',x.solo_ingles=='si'?'Idioma: SOLO INGLÉS':'',x.notas?`Notas de la llamada: ${x.notas}`:''].filter(Boolean).join('\n');
 const q=new URLSearchParams({action:'TEMPLATE',text:'Visita Slice - '+x.nombre,dates:fdt(c.start)+'/'+fdt(end),ctz:'America/New_York',location:x.dir||'',details:det,add:'georel@slice.com',authuser:(CFG.calendar_authuser||'')});
 window.open('https://calendar.google.com/calendar/render?'+q.toString(),'_blank');if(note)flash(i,'Calendar abierto'+note,true);}
const MALOS=['No interesa','Número malo'];
function nivel(x){const cita=!!(x.fecha_cita&&x.fecha_cita.trim())||x.estado=='Cita Georel';
 if(MALOS.includes(x.estado)&&!cita)return 4;
 const c=!!(x.contacto&&x.contacto.trim()),h=!!((x.horario&&x.horario.trim())||(x.fecha_cita&&x.fecha_cita.trim()));
 if(c&&h)return 1;if(c||h||cita||x.estado!='Por llamar')return 2;return 3;}
const NIV={1:'PRIORIDAD 1 · encargado + horario',2:'PRIORIDAD 2',3:'PRIORIDAD 3',4:'NO LLAMAR / DESCARTADO'};
function visita(x){const n=nivel(x);if(x.origen!='Territorio Pizzerías'&&!(x.contacto||x.horario||x.fecha_cita))return '';
 return `<div class="vis v${n}">${x.origen=='Territorio Pizzerías'?'<b>'+NIV[n]+'</b> · ':''}👤 <b>${esc(x.contacto)||'sin encargado'}</b> · 🕒 <b>${esc(x.horario)||'sin horario'}</b> · 📅 <b>${esc(x.fecha_cita)||'sin cita (elige fecha y hora abajo)'}</b></div>`;}
function pick(i,el){if(!el.value)return;const t=el.value.replace('T',' ');document.querySelector('#c'+i+' [data-k=fecha_cita]').value=t;flash(i,'Fecha puesta: '+t+' · pulsa Guardar y luego Agregar al Calendar',true);}
const lbl=o=>(o||'').includes('279')?'Lista 279':(o||'');
function ultimaGestion(x){if(x.origen!='Territorio Pizzerías')return {f:x.updated_at?fmtFecha(x.updated_at):'',n:x.notas};
 if(Array.isArray(x.historial)&&x.historial.length){const h=x.historial[x.historial.length-1];return {f:h.fecha||h.date||'',n:h.nota||h.notas||h.texto||''};}
 const ls=String(x.notas||'').split(/\r?\n/).map(s=>s.trim()).filter(Boolean);
 return {f:x.updated_at?fmtFecha(x.updated_at):'',n:ls.length?ls[ls.length-1]:''};}
function fmtFecha(ts){const d=new Date(ts*1000);return d.getFullYear()+'-'+p2(d.getMonth()+1)+'-'+p2(d.getDate())+' '+p2(d.getHours())+':'+p2(d.getMinutes());}
function filtradosActivos(){const z=$('fz').value,e=$('fe').value,q=$('q').value.toLowerCase(),o=$('fo').value;
 return D.filter(x=>{const virgen=x.estado=='Por llamar'&&!x.updated_at&&!String(x.notas||'').trim();
 return(!o||x.origen===o)&&(!z||x.zona==z)&&(!e||x.estado==e)&&(!q||x.nombre.toLowerCase().includes(q))&&(e||!virgen);});}
async function repT(){const L=filtradosActivos().sort((a,b)=>(a.origen||'').localeCompare(b.origen||'')||(b.updated_at||0)-(a.updated_at||0));
 if(!L.length){toast('No hay leads que coincidan con los filtros activos (0 copiados).');return;}
 const etiqueta=x=>lbl(x.origen);
 const rows=L.map(x=>{const u=ultimaGestion(x);return [etiqueta(x),x.nombre,x.tel,[x.dir,x.zona].filter(Boolean).join(' / '),x.estado,x.contacto,x.horario,x.fecha_cita,u.f,u.n].map(cl).join('\t');});
 const txt=['Origen','Restaurante','Teléfono','Dirección / Zona','Estado','Contacto / Encargado','Mejor Horario','Fecha Cita Georel','Fecha Último Contacto','Última Nota / Gestión'].join('\t')+'\n'+rows.join('\n');
 try{await navigator.clipboard.writeText(txt)}catch(e){const t=document.createElement('textarea');t.value=txt;document.body.append(t);t.select();document.execCommand('copy');t.remove();}
 const cnt={};L.forEach(x=>{const k=lbl(x.origen);cnt[k]=(cnt[k]||0)+1;});
 toast('✔ '+L.length+' copiados · '+Object.entries(cnt).map(([k,v])=>k+': '+v).join(' · ')+'. Pega con Ctrl+V en Google Sheets.');}
const cl=s=>String(s==null?'':s).replace(/[\t\r\n]+/g,' ').replace(/"/g,"'").trim();
async function rep(){const t0=new Date();t0.setHours(0,0,0,0);const a=t0.getTime(),b=a+864e5;
 const L=D.filter(x=>x.updated_at&&x.updated_at*1000>=a&&x.updated_at*1000<b);
 if(!L.length){toast('Hoy no hay leads gestionados todavía (0 copiados).');return;}
 L.sort((p,q)=>p.updated_at-q.updated_at);
 const rows=L.map(x=>{const d=new Date(x.updated_at*1000);return [d.getFullYear()+'-'+p2(d.getMonth()+1)+'-'+p2(d.getDate())+' '+p2(d.getHours())+':'+p2(d.getMinutes()),
  x.nombre,x.zona,x.tel,x.dir,x.estado,x.solo_ingles=='si'?'Sí':'No',x.contacto,x.horario,x.fecha_cita,x.notas].map(cl).join('\t');}).join('\n');
 try{await navigator.clipboard.writeText(rows)}catch(e){const t=document.createElement('textarea');t.value=rows;document.body.append(t);t.select();document.execCommand('copy');t.remove();}
 toast('✔ '+L.length+' lead(s) de hoy copiados al portapapeles. Pega con Ctrl+V en Google Sheets.');}
['fz','fe','fo','fq'].forEach(k=>$(k).onchange=render);$('q').oninput=render;
document.addEventListener('keydown',e=>{if(document.body.classList.contains('webs-on'))return;const f=document.activeElement,c=f&&f.closest?f.closest('.card'):null;const i=c?+c.id.slice(1):cardIdx()[0];if(i==null)return;
 if(e.ctrlKey&&e.key==='Enter'){e.preventDefault();sv(i,true);}
 else if(e.altKey&&(e.key==='n'||e.key==='N')){e.preventDefault();nc(i,true);}
 else if(e.altKey&&e.key==='ArrowDown'){e.preventDefault();goNext(i,1);}
 else if(e.altKey&&e.key==='ArrowUp'){e.preventDefault();goNext(i,-1);}});
load();
</script>""" + webs_telotengo.EMBED_HTML + "<script>" + webs_telotengo.EMBED_JS + r"""</script></html>"""

CRM_PAGE = PAGE

