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
from .crm_data import load_leads

PORT = 8050
ESTADOS = ["Por llamar", "No contestó", "Recado dejado", "Cita Georel", "No interesa", "Número malo"]
FIELDS = ["estado", "contacto", "horario", "fecha_cita", "notas"]
LOCK = threading.Lock()


def db():
    c = sqlite3.connect(C.DB_PATH, timeout=30)
    c.execute("""CREATE TABLE IF NOT EXISTS crm_gestion(input_name TEXT PRIMARY KEY, estado TEXT DEFAULT 'Por llamar',
        contacto TEXT DEFAULT '', horario TEXT DEFAULT '', fecha_cita TEXT DEFAULT '', notas TEXT DEFAULT '', ts REAL)""")
    return c


def payload():
    leads = load_leads()
    con = db()
    try:
        g = {r[0]: r[1:] for r in con.execute("SELECT input_name,estado,contacto,horario,fecha_cita,notas FROM crm_gestion")}
    finally:
        con.close()
    out = []
    for r in leads:
        e = g.get(r["input_name"], ("Por llamar", "", "", "", ""))
        out.append({"id": r["input_name"], "nombre": r["nombre_encontrado"], "zona": r["zona_ruta"], "score": r["score"],
                    "prioridad": r["prioridad"], "tel": r["telefono"], "dir": r["direccion"], "rating": r["rating"],
                    "resenas": r["num_resenas"], "web": r["sitio_web"], "ig": r["instagram"], "notas_lead": r["notas"],
                    "maps": r["maps_url"], "estado": e[0] or "Por llamar", "contacto": e[1], "horario": e[2],
                    "fecha_cita": e[3], "notas": e[4]})
    return {"estados": ESTADOS, "leads": out}


def save(d):
    vals = [str(d.get(k, ""))[:2000] for k in FIELDS]
    if vals[0] not in ESTADOS:
        vals[0] = "Por llamar"
    with LOCK:
        con = db()
        try:
            with con:
                con.execute("""INSERT INTO crm_gestion(input_name,estado,contacto,horario,fecha_cita,notas,ts) VALUES(?,?,?,?,?,?,?)
                    ON CONFLICT(input_name) DO UPDATE SET estado=excluded.estado,contacto=excluded.contacto,horario=excluded.horario,
                    fecha_cita=excluded.fecha_cita,notas=excluded.notas,ts=excluded.ts""", [d["id"]] + vals + [time.time()])
        finally:
            con.close()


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
        else:
            self._send("{}", code=404)

    def do_POST(self):
        if self.path != "/api/save":
            return self._send("{}", code=404)
        try:
            save(json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0)))))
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
.grid .n{grid-column:1/-1}textarea{height:50px;resize:vertical}.btns{margin-top:8px;display:flex;gap:8px;align-items:center}
button{padding:8px 14px;border:0;border-radius:6px;font-weight:600;cursor:pointer;font-size:13px}.sv{background:#2e9e4f;color:#fff}.cp{background:#25d366;color:#fff}
.msg{font-size:12px;color:#2e9e4f}a{color:#0563c1}.done{opacity:.6}
</style><header><h1>CRM Slice Miami</h1>
<select id="fz"><option value="">Todas las zonas</option></select><select id="fe"><option value="">Todos los estados</option></select>
<input id="q" placeholder="Buscar por nombre..." size="26"><span id="cnt"></span></header><div id="list"></div>
<script>
let D=[],E=[];const $=id=>document.getElementById(id);
const esc=s=>String(s==null?'':s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
async function load(){const r=await (await fetch('/api/leads')).json();D=r.leads;E=r.estados;
 [...new Set(D.map(x=>x.zona))].forEach(z=>$('fz').add(new Option(z,z)));E.forEach(e=>$('fe').add(new Option(e,e)));render();}
function render(){const z=$('fz').value,e=$('fe').value,q=$('q').value.toLowerCase();
 const L=D.filter(x=>(!z||x.zona==z)&&(!e||x.estado==e)&&(!q||x.nombre.toLowerCase().includes(q)));
 $('cnt').textContent=L.length+' de '+D.length+' leads';
 $('list').innerHTML=L.map(x=>{const i=D.indexOf(x),c=x.zona[0];return `<div class="card z${c} ${['No interesa','Número malo'].includes(x.estado)?'done':''}" id="c${i}">
 <div class="top"><span class="nm">${esc(x.nombre)}</span><span class="sc">${x.score}</span><span class="zt">${esc(x.zona)}</span><span class="tel">${esc(x.tel)||'SIN TELÉFONO'}</span></div>
 <div class="meta">${esc(x.dir)} · ⭐${esc(x.rating)} (${esc(x.resenas)}) · ${esc(x.notas_lead)}${x.web?' · <a target=_blank href="'+esc(x.web)+'">web</a>':''}${x.ig?' · IG '+esc(x.ig):''} · <a target=_blank href="${esc(x.maps)}">mapa</a></div>
 <div class="grid"><div><label>Estado</label><select data-k=estado>${E.map(s=>`<option ${s==x.estado?'selected':''}>${s}</option>`).join('')}</select></div>
 <div><label>Contacto / encargado</label><input data-k=contacto value="${esc(x.contacto)}"></div>
 <div><label>Mejor horario</label><input data-k=horario value="${esc(x.horario)}"></div>
 <div><label>Fecha cita Georel</label><input data-k=fecha_cita value="${esc(x.fecha_cita)}" placeholder="ej. Mar 3 pm"></div>
 <div class="n"><label>Notas de llamada</label><textarea data-k=notas>${esc(x.notas)}</textarea></div></div>
 <div class="btns"><button class="sv" onclick="sv(${i})">Guardar</button><button class="cp" onclick="cp(${i})">Copiar ficha para Georel</button><span class="msg" id="m${i}"></span></div></div>`}).join('');}
function vals(i){const x=D[i];document.querySelectorAll('#c'+i+' [data-k]').forEach(el=>x[el.dataset.k]=el.value);return x;}
async function sv(i){const x=vals(i);const r=await fetch('/api/save',{method:'POST',body:JSON.stringify({id:x.id,estado:x.estado,contacto:x.contacto,horario:x.horario,fecha_cita:x.fecha_cita,notas:x.notas})});
 $('m'+i).textContent=r.ok?'✔ Guardado':'✖ Error';$('m'+i).style.color=r.ok?'#2e9e4f':'#c00';setTimeout(()=>$('m'+i).textContent='',2500);}
async function cp(i){const x=vals(i);const t=[`*${x.nombre}*`,`📞 ${x.tel||'sin teléfono'}`,`📍 ${x.dir}`,`⭐ ${x.rating} (${x.resenas} reseñas)`,
 x.web?`🌐 ${x.web}`:'🌐 sin sitio web propio',x.ig?`📸 ${x.ig}`:'',x.contacto?`👤 Encargado: ${x.contacto}`:'',x.horario?`🕒 Mejor horario: ${x.horario}`:'',
 x.fecha_cita?`📅 Cita Georel: ${x.fecha_cita}`:'',`Estado: ${x.estado}`,x.notas?`📝 ${x.notas}`:'',`🗺️ ${x.maps}`].filter(Boolean).join('\n');
 try{await navigator.clipboard.writeText(t)}catch(e){const a=document.createElement('textarea');a.value=t;document.body.append(a);a.select();document.execCommand('copy');a.remove();}
 $('m'+i).textContent='✔ Ficha copiada';$('m'+i).style.color='#25a244';setTimeout(()=>$('m'+i).textContent='',2500);}
['fz','fe'].forEach(k=>$(k).onchange=render);$('q').oninput=render;load();
</script></html>"""

if __name__ == "__main__":
    main()
