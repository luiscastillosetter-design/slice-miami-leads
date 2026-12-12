"""Mini CRM local (solo libreria estandar). Lee leads de output/leads.csv, guarda gestion en state.db.crm_gestion.
Uso: python -m src.crm_app  ->  http://127.0.0.1:8050"""
import json
import os
import sqlite3
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from . import config as C
from .crm_data import load_leads, zona_ruta, parse_addr
from urllib.parse import quote
import uuid

ORIGEN_279 = "Lista 279 (Doral/Miami)"
ORIGEN_TERR = "Territorio Pizzerías"

PORT = 8050
ESTADOS = ["Por llamar", "No contestó", "Recado dejado", "Cita Georel", "No interesa", "Número malo"]
FIELDS = ["estado", "contacto", "horario", "fecha_cita", "notas"]
LOCK = threading.Lock()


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


def payload():
    leads = load_leads()
    con = db()
    try:
        g = {r[0]: r[1:] for r in con.execute(
            "SELECT input_name,estado,contacto,horario,fecha_cita,notas,solo_ingles,updated_at,origen_lista,es_duplicado,dup_nota FROM crm_gestion")}
        try:
            terr = con.execute("SELECT input_name,nombre,plataforma,direccion,telefono,color_especial,intentos,sin_respuesta,con_contacto,"
                               "accionable,dup_con FROM territorio_leads").fetchall()
        except sqlite3.OperationalError:
            terr = []
        try:
            manual = con.execute("SELECT id,nombre,telefono,direccion,zona,contacto,horario,origen,notas,estado,solo_ingles,updated_at FROM manual_leads").fetchall()
        except sqlite3.OperationalError:
            manual = []
    finally:
        con.close()
    # ids de la lista 279 que tambien estan en MI TERRITORIO (solo lectura, no se escribe en sus registros)
    en_terr = {t[10]: t[1] for t in terr if t[10]}
    nombres279 = {r["input_name"]: r["nombre_encontrado"] for r in leads}
    blank = ("Por llamar", "", "", "", "", "no", None, ORIGEN_279, "no", "")
    out = []

    def gest(i):
        e = g.get(i, blank)
        return {"estado": e[0] or "Por llamar", "contacto": e[1] or "", "horario": e[2] or "", "fecha_cita": e[3] or "",
                "notas": e[4] or "", "solo_ingles": e[5] or "no", "updated_at": e[6],
                "origen": e[7] or ORIGEN_279, "es_dup": e[8] or "no", "dup_nota": e[9] or ""}
    for r in leads:
        out.append({"id": r["input_name"], "nombre": r["nombre_encontrado"], "zona": r["zona_ruta"], "score": r["score"],
                    "prioridad": r["prioridad"], "tel": r["telefono"], "dir": r["direccion"], "rating": r["rating"],
                    "resenas": r["num_resenas"], "web": r["sitio_web"], "ig": r["instagram"], "notas_lead": r["notas"],
                    "maps": r["maps_url"], "tambien_terr": en_terr.get(r["input_name"], ""), **gest(r["input_name"])})
    for t in terr:
        i, nombre, plat, dire, tel, esp, n, sr, cc, acc, dupcon = t
        info = f"Plataforma: {plat or '-'} · {n} intento(s): {sr} sin respuesta, {cc} con contacto/nota"
        if esp:
            info += " · color especial en Excel"
        out.append({"id": i, "nombre": nombre, "zona": zona_ruta(dire), "score": 0, "prioridad": "", "tel": tel, "dir": dire,
                    "rating": "", "resenas": "", "web": "", "ig": "", "notas_lead": info,
                    "maps": "https://www.google.com/maps/search/?api=1&query=" + quote(f"{nombre} {dire}"),
                    "accionable": bool(acc), "dup_con_nombre": nombres279.get(dupcon, ""), **gest(i)})
    # Agregar leads creados manualmente
    for m in manual:
        mid, mnombre, mtel, mdir, mzona, mcontacto, mhorario, morigen, mnotas, mestado, msolo_ing, mupdated_at = m
        out.append({"id": mid, "nombre": mnombre, "zona": mzona or zona_ruta(mdir), "score": 0, "prioridad": "",
                    "tel": mtel, "dir": mdir, "rating": "", "resenas": "", "web": "", "ig": "", "notas_lead": mnotas,
                    "maps": "https://www.google.com/maps/search/?api=1&query=" + quote(f"{mnombre} {mdir}"),
                    "estado": mestado or "Por llamar", "contacto": mcontacto or "", "horario": mhorario or "",
                    "fecha_cita": "", "notas": "", "solo_ingles": msolo_ing or "no", "updated_at": mupdated_at,
                    "origen": morigen or "Manual", "es_dup": "no", "dup_nota": "", "accionable": False, "dup_con_nombre": ""})
    out.sort(key=lambda x: (x["zona"], x["origen"] == ORIGEN_TERR, -x["score"], x["nombre"]))
    return {"estados": ESTADOS, "leads": out}


def save(d):
    vals = [str(d.get(k, ""))[:2000] for k in FIELDS]
    if vals[0] not in ESTADOS:
        vals[0] = "Por llamar"
    ing = "si" if str(d.get("solo_ingles", "no")).lower() in ("si", "sí", "true", "1") else "no"
    now = time.time()
    with LOCK:
        con = db()
        try:
            with con:
                con.execute("""INSERT INTO crm_gestion(input_name,estado,contacto,horario,fecha_cita,notas,solo_ingles,ts,updated_at)
                    VALUES(?,?,?,?,?,?,?,?,?)
                    ON CONFLICT(input_name) DO UPDATE SET estado=excluded.estado,contacto=excluded.contacto,horario=excluded.horario,
                    fecha_cita=excluded.fecha_cita,notas=excluded.notas,solo_ingles=excluded.solo_ingles,ts=excluded.ts,
                    updated_at=excluded.updated_at""", [d["id"]] + vals + [ing, now, now])
        finally:
            con.close()


def whatsapp_ingles(lead_id):
    """Marca solo_ingles=si, actualiza updated_at y pasa 'Por llamar' -> 'Recado dejado'. No toca otros campos."""
    now = time.time()
    with LOCK:
        con = db()
        try:
            with con:
                con.execute("INSERT OR IGNORE INTO crm_gestion(input_name,ts,updated_at) VALUES(?,?,?)", (lead_id, now, now))
                con.execute("""UPDATE crm_gestion SET solo_ingles='si', ts=?, updated_at=?,
                    estado=CASE WHEN estado IS NULL OR estado='' OR estado='Por llamar' THEN 'Recado dejado' ELSE estado END
                    WHERE input_name=?""", (now, now, lead_id))
            estado, = con.execute("SELECT estado FROM crm_gestion WHERE input_name=?", (lead_id,)).fetchone()
        finally:
            con.close()
    return {"ok": True, "estado": estado, "solo_ingles": "si", "updated_at": now}


def nuevo_lead_manual(nombre, telefono, direccion, origen="Manual", contacto="", horario="", notas=""):
    """Crea un nuevo lead manualmente en manual_leads. Devuelve id generado y zona detectada."""
    ciudad, zp = parse_addr(direccion)
    zona = zona_ruta(direccion)
    lead_id = str(uuid.uuid4())[:8]
    now = time.time()

    # Limpiar teléfono: solo dígitos
    tel_clean = "".join(c for c in str(telefono or "") if c.isdigit())
    if tel_clean and not tel_clean.startswith("1"):
        if len(tel_clean) == 10:
            tel_clean = "1" + tel_clean
        elif len(tel_clean) == 11 and tel_clean[0] != "1":
            tel_clean = tel_clean

    with LOCK:
        con = db()
        try:
            with con:
                con.execute("""INSERT INTO manual_leads(id,nombre,telefono,direccion,zona,contacto,horario,origen,notas,estado,solo_ingles,ts,updated_at)
                    VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (lead_id, str(nombre).strip()[:200], tel_clean, str(direccion).strip()[:300], zona,
                     str(contacto).strip()[:200], str(horario).strip()[:100], str(origen).strip()[:100],
                     str(notas).strip()[:1000], "Por llamar", "no", now, now))
        finally:
            con.close()
    return {"ok": True, "id": lead_id, "nombre": nombre, "zona": zona, "updated_at": now}


def whatsapp_opcion(lead_id, opcion):
    """Procesa opciones de WhatsApp: 'ingles' o 'info'.
    Devuelve instrucciones para abrir WhatsApp con el mensaje apropiado."""
    now = time.time()
    con = db()
    try:
        # Buscar en manual_leads o crm_gestion
        manual_row = con.execute("SELECT nombre,telefono FROM manual_leads WHERE id=?", (lead_id,)).fetchone()
        if manual_row:
            nombre, tel = manual_row
            is_manual = True
        else:
            # Buscar en leads.csv o territorio_leads a través de crm_gestion
            leads = load_leads()
            lead_data = None
            for l in leads:
                if l["input_name"] == lead_id:
                    lead_data = l
                    break
            if not lead_data:
                # Revisar territorio_leads
                try:
                    terr_row = con.execute("SELECT nombre,telefono FROM territorio_leads WHERE input_name=?", (lead_id,)).fetchone()
                    if terr_row:
                        nombre, tel = terr_row
                        is_manual = False
                    else:
                        return {"ok": False, "error": "Lead no encontrado"}
                except sqlite3.OperationalError:
                    return {"ok": False, "error": "Lead no encontrado"}
            else:
                nombre = lead_data["nombre_encontrado"]
                tel = lead_data["telefono"]
                is_manual = False
    finally:
        con.close()

    # Limpiar teléfono: convertir a +1XXXXXXXXXX
    tel_digits = "".join(c for c in str(tel or "") if c.isdigit())
    if not tel_digits:
        return {"ok": False, "error": "Teléfono vacío"}
    if len(tel_digits) == 10:
        tel_digits = "1" + tel_digits
    elif len(tel_digits) != 11:
        return {"ok": False, "error": "Teléfono inválido"}

    if opcion == "ingles":
        # Opción 1: Inglés - marcar solo_ingles, cambiar estado a Recado dejado
        with LOCK:
            con = db()
            try:
                with con:
                    if is_manual:
                        con.execute("""UPDATE manual_leads SET solo_ingles='si', updated_at=?, estado='Recado dejado' WHERE id=?""", (now, lead_id))
                    else:
                        con.execute("INSERT OR IGNORE INTO crm_gestion(input_name,ts,updated_at) VALUES(?,?,?)", (lead_id, now, now))
                        con.execute("""UPDATE crm_gestion SET solo_ingles='si', ts=?, updated_at=?,
                            estado=CASE WHEN estado IS NULL OR estado='' OR estado='Por llamar' THEN 'Recado dejado' ELSE estado END
                            WHERE input_name=?""", (now, now, lead_id))
            finally:
                con.close()

        msg = f"Hi {nombre} team! My colleague Georel is in the Miami area this week visiting local independent restaurants to share how Slice helps boost direct online orders and reduce third-party delivery fees. What day and time would work best this week for him to stop by for 2 minutes to say hello to the manager?"
        return {"ok": True, "phone": tel_digits, "msg": msg, "estado": "Recado dejado"}

    elif opcion == "info":
        # Opción 2: Info - solo actualizar updated_at y agregar nota de WhatsApp si no existe
        contacto = ""
        if is_manual:
            con = db()
            try:
                row = con.execute("SELECT contacto, notas FROM manual_leads WHERE id=?", (lead_id,)).fetchone()
                if row:
                    contacto, notas = row
            finally:
                con.close()

        with LOCK:
            con = db()
            try:
                with con:
                    if is_manual:
                        con.execute("""UPDATE manual_leads SET updated_at=? WHERE id=?""", (now, lead_id))
                    else:
                        con.execute("INSERT OR IGNORE INTO crm_gestion(input_name,ts,updated_at) VALUES(?,?,?)", (lead_id, now, now))
                        con.execute("""UPDATE crm_gestion SET updated_at=? WHERE input_name=?""", (now, lead_id))
            finally:
                con.close()

        saludo = contacto if contacto else nombre
        msg = f"Hola {saludo}, un gusto saludarte. Tal como conversamos por teléfono, te escribo de parte de Georel de Slice: ayudamos a restaurantes independientes aquí en Miami a potenciar sus pedidos online directos y su sistema de caja sin que las apps de delivery les quiten altas comisiones. Como Georel va a estar por Miami esta semana, ¿qué día y hora te queda bien que pase 5 minuticos a mostrarte cómo funciona sin compromiso?"
        return {"ok": True, "phone": tel_digits, "msg": msg, "estado": "Por llamar"}

    return {"ok": False, "error": "Opción inválida"}


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, body, ctype="application/json; charset=utf-8", code=200):
        b = body if isinstance(body, bytes) else body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(b)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        if self.path in ("/", "/index.html"):
            self._send(PAGE, "text/html; charset=utf-8")
        elif self.path == "/api/leads":
            self._send(json.dumps(payload(), ensure_ascii=False))
        elif self.path == "/favicon.ico":
            self.send_response(204)
            self.end_headers()
        else:
            self._send("{}", code=404)

    def do_POST(self):
        if self.path not in ("/api/save", "/api/whatsapp", "/api/leads/nuevo", "/api/whatsapp_opcion"):
            return self._send("{}", code=404)
        try:
            d = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
            if self.path == "/api/whatsapp":
                return self._send(json.dumps(whatsapp_ingles(d["id"])))
            elif self.path == "/api/leads/nuevo":
                result = nuevo_lead_manual(
                    d.get("nombre", "").strip(),
                    d.get("telefono", "").strip(),
                    d.get("direccion", "").strip(),
                    d.get("origen", "Manual"),
                    d.get("contacto", "").strip(),
                    d.get("horario", "").strip(),
                    d.get("notas", "").strip()
                )
                return self._send(json.dumps(result, ensure_ascii=False))
            elif self.path == "/api/whatsapp_opcion":
                result = whatsapp_opcion(d.get("id", ""), d.get("opcion", ""))
                return self._send(json.dumps(result))
            save(d)
            self._send('{"ok":true}')
        except Exception as e:
            self._send(json.dumps({"ok": False, "error": str(e)}), code=500)


def main():
    db().close()
    srv = ThreadingHTTPServer(("127.0.0.1", PORT), H)
    print(f"CRM Slice Miami en http://127.0.0.1:{PORT}  (Ctrl+C para cerrar)")
    if not os.environ.get("CRM_NO_BROWSER"):
        threading.Timer(1.0, lambda: webbrowser.open(f"http://127.0.0.1:{PORT}")).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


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
.msg{font-size:12px;color:#2e9e4f}a{color:#0563c1}.done{opacity:.6}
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
</style><header><h1>CRM Slice Miami</h1>
<select id="fz"><option value="">Todas las zonas</option></select><select id="fe"><option value="">Todos los estados</option></select>
<input id="q" placeholder="Buscar por nombre..." size="26"><button class="rep" onclick="rep()">Reporte del día (Copiar para Sheets)</button><button class="new" onclick="showNewModal()">+ Nuevo Restaurante</button><select id="fo"><option value="">Origen: Todos</option><option value="279">Lista 279</option><option value="terr">Territorio Pizzerías</option><option value="manual">Manual</option></select><button class="rep" onclick="repT()">Reporte Territorio para Georel (Copiar Sheets)</button><span id="cnt"></span></header><div id="list"></div><div id="toast"></div>
<div id="modal"><div id="modal-content"><h2>+ Nuevo Restaurante</h2><div class="modal-grid"><div class="full"><label>Nombre del restaurante *</label><input id="nm" placeholder="Ej: Pizzería San Miguel"></div><div><label>Teléfono *</label><input id="tel" placeholder="Ej: 305 123 4567"></div><div><label>Ciudad/ZIP</label><input id="dir" placeholder="Ej: Doral, FL 33172"></div><div><label>Contacto / Encargado</label><input id="contact" placeholder="Ej: Juan"></div><div><label>Mejor horario</label><input id="hrs" placeholder="Ej: 11am-2pm, 5pm-10pm"></div><div><label>Origen</label><select id="src"><option value="Manual">Manual</option><option value="Territorio Pizzerías">Territorio Pizzerías</option><option value="Lista 279 (Doral/Miami)">Lista 279</option></select></div><div class="full"><label>Notas iniciales</label><textarea id="note" placeholder="Ej: Recomendado por..."></textarea></div></div><div class="modal-btns"><button class="sv" onclick="createNew()">Crear</button><button class="bt" onclick="closeNewModal()">Cancelar</button></div></div></div>
<div id="wa-selector"><div><h3 style="margin:0 0 15px 0;font-size:16px">Selecciona mensaje de WhatsApp</h3><div class="wa-opt" onclick="sendWAMsg('ingles')"><div class="wa-opt-title">🇺🇸 Hablan solo inglés</div><div class="wa-opt-desc">Marca solo inglés, cambia estado a "Recado dejado"</div></div><div class="wa-opt" onclick="sendWAMsg('info')"><div class="wa-opt-title">📋 Pidieron info del servicio</div><div class="wa-opt-desc">Envía info personalizada del servicio de Slice</div></div><div style="text-align:right;margin-top:15px"><button class="bt" onclick="closeWASelector()">Cancelar</button></div></div></div>
<script>
let D=[],E=[],waLead=null;const $=id=>document.getElementById(id);
const esc=s=>String(s==null?'':s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
function showNewModal(){$('modal').classList.add('show');}
function closeNewModal(){$('modal').classList.remove('show');['nm','tel','dir','contact','hrs','src','note'].forEach(id=>$(id).value='');$('src').value='Manual';}
function showWASelector(leadId){waLead=leadId;$('wa-selector').classList.add('show');}
function closeWASelector(){$('wa-selector').classList.remove('show');waLead=null;}
async function createNew(){const n=$('nm').value.trim();const t=$('tel').value.trim();if(!n||!t){toast('⚠ Nombre y teléfono son obligatorios');return;}
 try{const r=await fetch('/api/leads/nuevo',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({nombre:n,telefono:t,direccion:$('dir').value.trim(),contacto:$('contact').value.trim(),horario:$('hrs').value.trim(),origen:$('src').value,notas:$('note').value.trim()})});
 if(!r.ok){const err=await r.text();console.error('Error HTTP '+r.status,err);toast('✖ Error '+r.status+': '+err);return;}const j=await r.json();if(j.ok){toast('✔ Restaurante creado: '+j.nombre);closeNewModal();load();}else{toast('✖ '+j.error);}}catch(e){console.error('Exception:',e);toast('✖ Excepción: '+e.message);}}
async function sendWAMsg(opt){if(!waLead){toast('Error: lead no encontrado');return;}
 const r=await fetch('/api/whatsapp_opcion',{method:'POST',body:JSON.stringify({id:waLead,opcion:opt})});
 if(!r.ok){toast('✖ Error');closeWASelector();return;}const j=await r.json();if(!j.ok){toast('✖ '+j.error);closeWASelector();return;}
 closeWASelector();const p='+'+j.phone;const msg=j.msg;let left=false;const f=()=>left=true;window.addEventListener('blur',f,{once:true});
 location.href='whatsapp://send?phone='+j.phone+'&text='+encodeURIComponent(msg);
 setTimeout(()=>{window.removeEventListener('blur',f);if(!left)window.open('https://wa.me/'+j.phone+'?text='+encodeURIComponent(msg),'_blank');},2000);
 const y=window.scrollY;load();window.scrollTo(0,y);toast('✔ Mensaje WhatsApp enviado');}
async function load(){const r=await (await fetch('/api/leads')).json();D=r.leads;E=r.estados;
 [...new Set(D.map(x=>x.zona))].forEach(z=>$('fz').add(new Option(z,z)));E.forEach(e=>$('fe').add(new Option(e,e)));render();}
function render(){const z=$('fz').value,e=$('fe').value,q=$('q').value.toLowerCase();
 const o=$('fo').value;const L=D.filter(x=>{const isMan=x.origen==='Manual';const isTerr=x.origen==='Territorio Pizzerías';const is279=(x.origen||'').includes('279');
 return(!o||(o=='manual'&&isMan)||(o=='terr'&&isTerr)||(o=='279'&&is279))&&(!z||x.zona==z)&&(!e||x.estado==e)&&(!q||x.nombre.toLowerCase().includes(q));});
 if(o=='terr'||!o)L.sort((a,b)=>(+(a.origen=='Territorio Pizzerías')-+(b.origen=='Territorio Pizzerías'))||(a.origen=='Territorio Pizzerías'?nivel(a)-nivel(b):0));
 $('cnt').textContent=L.length+' de '+D.length+' leads';
 $('list').innerHTML=L.map(x=>{const i=D.indexOf(x),c=x.zona[0];const telDigits=''.concat(...(x.tel||'').match(/\d/g)||[]);const tel11=(telDigits.length==10?'1':'')+telDigits;return `<div class="card z${c} ${['No interesa','Número malo'].includes(x.estado)?'done':''}" id="c${i}">
 <div class="top"><span class="nm">${esc(x.nombre)}</span>${x.origen=='Territorio Pizzerías'?'<span class="bt">TERRITORIO PIZZERÍAS</span>':x.origen==='Manual'?'<span class="bt" style="background:#6366f1">MANUAL</span>':'<span class="sc">'+x.score+'</span><span class="b279">LISTA 279</span>'}${x.es_dup=='si'?'<span class="bd" title="'+esc(x.dup_nota)+'">DUPLICADO · ya en Lista 279'+(x.dup_con_nombre?': '+esc(x.dup_con_nombre):'')+'</span>':''}${x.tambien_terr?'<span class="bd">También en MI TERRITORIO: '+esc(x.tambien_terr)+'</span>':''}<span class="zt">${esc(x.zona)}</span>${x.solo_ingles=='si'?'<span class="ing">SOLO INGLÉS</span>':''}</div>
 <div style="font-size:16px;font-weight:700;color:#0a5;margin:6px 0">${esc(x.tel)||'SIN TELÉFONO'}</div>
 ${x.origen=='Territorio Pizzerías'||x.contacto||x.horario||x.fecha_cita?visita(x):''}
 <div class="meta">${esc(x.dir)} · ⭐${esc(x.rating)} (${esc(x.resenas)}) · ${esc(x.notas_lead)}${x.web?' · <a target=_blank href="'+esc(x.web)+'">web</a>':''}${x.ig?' · IG '+esc(x.ig):''} · <a target=_blank href="https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(x.nombre+' '+x.dir)}">mapa</a></div>
 <div class="grid"><div><label>Estado</label><select data-k=estado>${E.map(s=>`<option ${s==x.estado?'selected':''}>${s}</option>`).join('')}</select></div>
 <div><label>Contacto / encargado</label><input data-k=contacto value="${esc(x.contacto)}"></div>
 <div><label>Mejor horario</label><input data-k=horario value="${esc(x.horario)}"></div>
 <div><label>Fecha cita Georel</label><input data-k=fecha_cita value="${esc(x.fecha_cita)}" placeholder="ej. Mar 3 pm"><input type="datetime-local" title="Elegir fecha y hora exacta" onchange="pick(${i},this)" style="margin-top:4px"></div>
 <div><label>Idioma</label><label style="font-size:13px;color:#111"><input type="checkbox" style="width:auto" data-k=solo_ingles ${x.solo_ingles=='si'?'checked':''}> Solo en inglés</label></div>
 <div class="n"><label>Notas de llamada</label><textarea data-k=notas>${esc(x.notas)}</textarea></div></div>
 <div class="btns"><button class="sv" onclick="sv(${i})">Guardar</button><button class="cp" onclick="cp(${i})">Copiar ficha</button>${x.tel?`<button class="call" onclick="location.href='tel:+${tel11}'">📞 Llamar</button><button class="sms" onclick="location.href='sms:+${tel11}?body=${encodeURIComponent('Hola! Contacto de Slice Miami.')}'">💬 SMS</button>`:''}<button class="wa" onclick="showWASelector('${esc(x.id)}')">WhatsApp</button><button class="cal" onclick="cal(${i})">Agregar al Calendar</button><span class="msg" id="m${i}"></span></div></div>`;}).join('');}
function vals(i){const x=D[i];document.querySelectorAll('#c'+i+' [data-k]').forEach(el=>x[el.dataset.k]=el.type=='checkbox'?(el.checked?'si':'no'):el.value);return x;}
async function sv(i){const x=vals(i);const r=await fetch('/api/save',{method:'POST',body:JSON.stringify({id:x.id,estado:x.estado,contacto:x.contacto,horario:x.horario,fecha_cita:x.fecha_cita,notas:x.notas,solo_ingles:x.solo_ingles})});
 if(r.ok)x.updated_at=Date.now()/1000;
 $('m'+i).textContent=r.ok?'✔ Guardado':'✖ Error';$('m'+i).style.color=r.ok?'#2e9e4f':'#c00';setTimeout(()=>$('m'+i).textContent='',2500);}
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
 const q=new URLSearchParams({action:'TEMPLATE',text:'Visita Slice - '+x.nombre,dates:fdt(c.start)+'/'+fdt(end),ctz:'America/New_York',location:x.dir||'',details:det,add:'georel@slice.com',authuser:'luiscastillo7@gmail.com'});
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
const ORIGEN_RPT={'Lista 279':x=>(x.origen||'').includes('279'),'Territorio Pizzerías':x=>x.origen=='Territorio Pizzerías',Manual:x=>x.origen==='Manual'};
function filtradosActivos(){const z=$('fz').value,e=$('fe').value,q=$('q').value.toLowerCase(),o=$('fo').value;
 return D.filter(x=>{const virgen=x.estado=='Por llamar'&&!x.updated_at&&!String(x.notas||'').trim();
 return(!o||(o=='manual'&&x.origen==='Manual')||(o=='terr'&&x.origen=='Territorio Pizzerías')||(o=='279'&&(x.origen||'').includes('279')))&&(!z||x.zona==z)&&(!e||x.estado==e)&&(!q||x.nombre.toLowerCase().includes(q))&&(e||!virgen);});}
function fmtFecha(ts){const d=new Date(ts*1000);return d.getFullYear()+'-'+p2(d.getMonth()+1)+'-'+p2(d.getDate())+' '+p2(d.getHours())+':'+p2(d.getMinutes());}
function ultimaGestion(x){if(x.origen!='Territorio Pizzerías')return {f:x.updated_at?fmtFecha(x.updated_at):'',n:x.notas};
 if(Array.isArray(x.historial)&&x.historial.length){const h=x.historial[x.historial.length-1];return {f:h.fecha||h.date||'',n:h.nota||h.notas||h.texto||''};}
 const ls=String(x.notas||'').split(/\r?\n/).map(s=>s.trim()).filter(Boolean);
 return {f:x.updated_at?fmtFecha(x.updated_at):'',n:ls.length?ls[ls.length-1]:''};}
async function repT(){const L=filtradosActivos().sort((a,b)=>(a.origen||'').localeCompare(b.origen||'')||(b.updated_at||0)-(a.updated_at||0));
 if(!L.length){toast('No hay leads que coincidan con los filtros activos (0 copiados).');return;}
 const etiqueta=x=>Object.keys(ORIGEN_RPT).find(k=>ORIGEN_RPT[k](x))||x.origen||'';
 const rows=L.map(x=>{const u=ultimaGestion(x);return [etiqueta(x),x.nombre,x.tel,[x.dir,x.zona].filter(Boolean).join(' / '),x.estado,x.contacto,x.horario,x.fecha_cita,u.f,u.n].map(cl).join('\t');});
 const txt=['Origen','Restaurante','Teléfono','Dirección / Zona','Estado','Contacto / Encargado','Mejor Horario','Fecha Cita Georel','Fecha Último Contacto','Última Nota / Gestión'].join('\t')+'\n'+rows.join('\n');
 try{await navigator.clipboard.writeText(txt)}catch(e){const t=document.createElement('textarea');t.value=txt;document.body.append(t);t.select();document.execCommand('copy');t.remove();}
 const c=k=>L.filter(ORIGEN_RPT[k]).length;
 toast('✔ '+L.length+' copiados · Lista 279: '+c('Lista 279')+' · Territorio Pizzerías: '+c('Territorio Pizzerías')+' · Manual: '+c('Manual')+'. Pega con Ctrl+V en Google Sheets.');}
const cl=s=>String(s==null?'':s).replace(/[\t\r\n]+/g,' ').replace(/"/g,"'").trim();
async function rep(){const t0=new Date();t0.setHours(0,0,0,0);const a=t0.getTime(),b=a+864e5;
 const L=D.filter(x=>x.updated_at&&x.updated_at*1000>=a&&x.updated_at*1000<b);
 if(!L.length){toast('Hoy no hay leads gestionados todavía (0 copiados).');return;}
 L.sort((p,q)=>p.updated_at-q.updated_at);
 const rows=L.map(x=>{const d=new Date(x.updated_at*1000);return [d.getFullYear()+'-'+p2(d.getMonth()+1)+'-'+p2(d.getDate())+' '+p2(d.getHours())+':'+p2(d.getMinutes()),
  x.nombre,x.zona,x.tel,x.dir,x.estado,x.solo_ingles=='si'?'Sí':'No',x.contacto,x.horario,x.fecha_cita,x.notas].map(cl).join('\t');}).join('\n');
 try{await navigator.clipboard.writeText(rows)}catch(e){const t=document.createElement('textarea');t.value=rows;document.body.append(t);t.select();document.execCommand('copy');t.remove();}
 toast('✔ '+L.length+' lead(s) de hoy copiados al portapapeles. Pega con Ctrl+V en Google Sheets.');}
['fz','fe','fo'].forEach(k=>$(k).onchange=render);$('q').oninput=render;load();
</script></html>"""

if __name__ == "__main__":
    main()
