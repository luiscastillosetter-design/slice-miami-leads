"""Webs Telotengo: apartado del CRM para llamadas de venta de paginas web (contratistas Miami-Dade).

Separado de los leads de Slice: usa su propia tabla (webs_telotengo_prospectos) y su propia cache.
Misma sesion/PIN que el CRM Slice. Sin realtime ni polling: una lectura cacheada, las escrituras parchean la cache.
"""
import json
import re
import threading
import uuid
import time
from datetime import date, datetime, timezone

TABLE = "webs_telotengo_prospectos"
ESTADOS_WEB = ["Por llamar", "No contestó", "Interesado", "Seguimiento", "Demo listo", "Descartado", "Cerrado"]
COLS = ("id,lote,orden,negocio,rubro,zona,direccion,telefono,telefono_norm,rating,resenas,web_actual,estado_web,"
        "diagnostico,prioridad,gancho,demo_url,contacto,estado,notas,proximo_seguimiento,updated_at")

_LOCK = threading.Lock()
_CACHE = {"ts": 0.0, "rows": None, "payload": None}


def _rows(sb, ttl):
    with _LOCK:
        rows, ts = _CACHE["rows"], _CACHE["ts"]
    if rows is not None and time.time() - ts < ttl:
        return rows
    rows = sb().table(TABLE).select(COLS).order("lote").order("orden").limit(500).execute().data or []
    with _LOCK:
        _CACHE.update(ts=time.time(), rows=rows, payload=None)
    return rows


def payload(sb, ttl):
    _rows(sb, ttl)
    with _LOCK:
        if _CACHE["payload"] is not None:
            return _CACHE["payload"]
        rows = list(_CACHE["rows"] or [])
    p = json.dumps({"estados": ESTADOS_WEB, "prospectos": rows}, ensure_ascii=False, default=str)
    with _LOCK:
        _CACHE["payload"] = p
    return p


def save(sb, d, user_error):
    pid = str(d.get("id") or "").strip()[:40]
    if not pid:
        raise user_error("Falta el id del prospecto")
    estado = str(d.get("estado") or "Por llamar").strip()
    if estado not in ESTADOS_WEB:
        raise user_error("Estado no válido")
    fecha = str(d.get("proximo_seguimiento") or "").strip()
    if fecha:
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", fecha):
            raise user_error("Fecha de seguimiento inválida")
        try:
            date.fromisoformat(fecha)
        except ValueError:
            raise user_error("Fecha de seguimiento inválida")
    upd = {"estado": estado, "notas": str(d.get("notas") or "").strip()[:2000],
           "contacto": str(d.get("contacto") or "").strip()[:200],
           "proximo_seguimiento": fecha or None,
           "updated_at": datetime.now(timezone.utc).isoformat()}
    res = sb().table(TABLE).update(upd).eq("id", pid).execute()
    if not res.data:
        raise user_error("Prospecto no encontrado", 404)
    with _LOCK:
        if _CACHE["rows"] is not None:
            for r in _CACHE["rows"]:
                if r.get("id") == pid:
                    r.update(upd)
                    break
        _CACHE["payload"] = None
    return {"ok": True, "updated_at": upd["updated_at"]}


PAGE = r"""<!doctype html><html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Webs Telotengo · CRM</title><style>
*{box-sizing:border-box}html,body{width:100%;margin:0}body{font:15px system-ui,Segoe UI,sans-serif;background:#f3f4f6;color:#111}
header{position:sticky;top:0;z-index:5;background:#0f172a;color:#fff;padding:10px 12px}
.hb{display:flex;gap:8px;align-items:center;flex-wrap:wrap}.hb h1{font-size:18px;margin:0 auto 0 0}
.tabs{display:flex;gap:6px;margin-top:8px}.tab{flex:1;background:#1e293b;color:#fff;border:1px solid #334155;padding:9px 8px;border-radius:8px;font-weight:700}
.tab.on{background:#f59e0b;color:#111;border-color:#f59e0b}
.filters{display:grid;grid-template-columns:1fr 1fr;gap:6px;margin-top:8px}.filters input{grid-column:1/-1}
.filters select,.filters input{width:100%;padding:8px;border-radius:6px;border:0;font-size:15px}
.stats{margin-top:6px;font-size:12px;opacity:.9}
a.lnk{color:#fff;font-size:13px;text-decoration:underline}
main{width:100%;padding:8px 10px 40px;display:grid;grid-template-columns:1fr;gap:10px}
.card{background:#fff;border-radius:10px;padding:12px;border-left:6px solid #94a3b8;box-shadow:0 1px 3px #0002;min-width:0}
.card.s-seguimiento{border-color:#f59e0b}.card.s-interesado{border-color:#16a34a}.card.s-nocontesto{border-color:#f97316}
.card.s-cerrado{border-color:#2563eb}.card.s-descartado{border-color:#cbd5e1;opacity:.7}.card.due{box-shadow:0 0 0 2px #f59e0b}
.top{display:flex;gap:6px;align-items:baseline;flex-wrap:wrap}.nm{font-weight:700;font-size:17px}
.b{border-radius:4px;padding:1px 7px;font-size:11px;font-weight:700;background:#e5e7eb;color:#374151}
.b.alta{background:#fee2e2;color:#991b1b}.b.demo{background:#dbeafe;color:#1e40af}
.tel{display:inline-block;font-size:19px;font-weight:800;color:#047857;text-decoration:none;margin:6px 0}
.meta{font-size:13px;color:#444;margin:2px 0}.meta b{color:#111}
.hook{font-size:13px;background:#fffbeb;border:1px solid #fde68a;border-radius:6px;padding:6px 8px;margin:6px 0}
.grid{display:grid;grid-template-columns:1fr 1fr;gap:8px;margin-top:8px}
.grid label{font-size:11px;color:#666;display:block}.grid input,.grid select,.grid textarea{width:100%;padding:8px;border:1px solid #ccc;border-radius:6px;font:inherit}
.grid .n{grid-column:1/-1}textarea{min-height:56px;resize:vertical}
.btns{margin-top:8px;display:flex;gap:8px;align-items:center;flex-wrap:wrap}
button{padding:9px 14px;border:0;border-radius:6px;font-weight:600;cursor:pointer;font-size:14px}
.sv{background:#16a34a;color:#fff}.call{background:#0066cc;color:#fff;text-decoration:none;padding:9px 14px;border-radius:6px;font-weight:600;font-size:14px}
.wa{background:#128c7e;color:#fff;text-decoration:none;padding:9px 14px;border-radius:6px;font-weight:600;font-size:14px}
.msg{font-size:13px;color:#16a34a}.empty{padding:30px;text-align:center;color:#555;grid-column:1/-1}
#toast{position:fixed;bottom:20px;left:50%;transform:translateX(-50%);background:#111;color:#fff;padding:10px 18px;border-radius:8px;display:none;z-index:9}
@media (min-width:760px){main{grid-template-columns:repeat(2,minmax(0,1fr));padding:12px 16px 40px}header{padding:10px 16px}.filters{grid-template-columns:2fr 1fr 1fr 1fr}.filters input{grid-column:auto}.tabs{max-width:520px}}
@media (min-width:1280px){main{grid-template-columns:repeat(3,minmax(0,1fr))}}
</style></head><body>
<header><div class="hb"><h1>Webs Telotengo</h1><a class="lnk" href="/">CRM Slice</a></div>
<div class="tabs"><button class="tab on" id="tAll" onclick="setView('all')">Todos</button><button class="tab" id="tDue" onclick="setView('due')">Pendientes de hoy</button></div>
<div class="filters"><input id="q" placeholder="Buscar negocio, zona o rubro..." oninput="render()">
<select id="fe" onchange="render()"><option value="">Todos los estados</option></select>
<select id="fr" onchange="render()"><option value="">Todos los rubros</option></select>
<select id="fw" onchange="render()"><option value="">Estado web: todos</option></select></div>
<div class="stats" id="cnt"></div></header>
<main id="list"></main><div id="toast"></div>
<script>
let D=[],E=[],VIEW='all';const $=id=>document.getElementById(id);
const esc=s=>String(s==null?'':s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const safe=u=>{u=String(u||'').trim();return /^https?:\/\//i.test(u)?u:'';};
function hoy(){const d=new Date();return d.getFullYear()+'-'+String(d.getMonth()+1).padStart(2,'0')+'-'+String(d.getDate()).padStart(2,'0');}
function fdate(s){if(!s)return '';const [y,m,d]=s.slice(0,10).split('-');return d+'/'+m+'/'+y;}
const CERRADOS=['Descartado','Cerrado'];
function esPend(x){return !!x.proximo_seguimiento&&x.proximo_seguimiento.slice(0,10)<=hoy()&&!CERRADOS.includes(x.estado);}
function fill(id,first,vals){const s=$(id);s.innerHTML='';s.add(new Option(first,''));[...new Set(vals.filter(Boolean))].sort().forEach(v=>s.add(new Option(v,v)));}
async function load(){const r=await fetch('/api/webs/prospectos');if(r.status==401){location.href='/webs';return;}
 const R=await r.json();D=R.prospectos;E=R.estados;fill('fe','Todos los estados',E);fill('fr','Todos los rubros',D.map(x=>x.rubro));fill('fw','Estado web: todos',D.map(x=>x.estado_web));render();}
function setView(v){VIEW=v;$('tAll').classList.toggle('on',v=='all');$('tDue').classList.toggle('on',v=='due');render();}
function render(){const q=$('q').value.trim().toLowerCase(),e=$('fe').value,ru=$('fr').value,w=$('fw').value;
 let L=D.filter(x=>(!e||x.estado==e)&&(!ru||x.rubro==ru)&&(!w||x.estado_web==w)&&(!q||[x.negocio,x.zona,x.rubro,x.contacto].join(' ').toLowerCase().includes(q)));
 const pend=D.filter(esPend).length;
 if(VIEW=='due'){L=L.filter(esPend);L.sort((a,b)=>a.proximo_seguimiento.localeCompare(b.proximo_seguimiento));}
 $('tDue').textContent='Pendientes de hoy ('+pend+')';
 const porEstado=E.map(s=>s+' '+D.filter(x=>x.estado==s).length).join(' · ');
 $('cnt').textContent=L.length+' mostrados de '+D.length+' prospectos · '+porEstado;
 if(!L.length){$('list').innerHTML='<div class="empty">'+(VIEW=='due'?'No hay seguimientos pendientes para hoy.':'Sin resultados.')+'</div>';return;}
 $('list').innerHTML=L.map(x=>card(x)).join('');}
function cls(s){return String(s||'').toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g,'').replace(/\s/g,'');}
function card(x){const d=(x.telefono_norm||'').replace(/\D/g,'');const tel=d?'+1'+d:'';const demo=safe(x.demo_url),web=safe(x.web_actual);
 const wa=demo?'Hola, le comparto la demo de página web que preparamos para '+x.negocio+': '+demo:'';
 return `<div class="card s-${cls(x.estado)} ${esPend(x)?'due':''}" id="c-${esc(x.id)}">
 <div class="top"><span class="nm">${esc(x.negocio)}</span><span class="b">${esc(x.rubro)}</span>${x.prioridad?'<span class="b '+esc(x.prioridad.toLowerCase())+'">'+esc(x.prioridad)+'</span>':''}${demo?'<span class="b demo">CON DEMO</span>':''}<span class="b">Lote ${esc(x.lote)}</span></div>
 ${tel?`<a class="tel" href="tel:${tel}">📞 ${esc(x.telefono)}</a>`:'<div class="meta">SIN TELÉFONO</div>'}
 <div class="meta">📍 <b>${esc(x.zona)}</b>${x.direccion?' · '+esc(x.direccion):''}</div>
 <div class="meta">⭐ <b>${esc(x.rating)||'-'}</b> · <b>${esc(x.resenas)||'0'}</b> reseñas · Web actual: <b>${esc(x.estado_web)||'-'}</b>${web?' · <a target="_blank" rel="noopener noreferrer" href="'+esc(web)+'">ver</a>':''}</div>
 ${x.diagnostico?'<div class="meta">'+esc(x.diagnostico)+'</div>':''}
 ${x.gancho?'<div class="hook">💡 <b>Gancho:</b> '+esc(x.gancho)+'</div>':''}
 ${demo?'<div class="meta">🖥️ <a target="_blank" rel="noopener noreferrer" href="'+esc(demo)+'"><b>Ver demo</b></a></div>':''}
 ${x.proximo_seguimiento?'<div class="meta">📅 Próximo seguimiento: <b>'+fdate(x.proximo_seguimiento)+'</b>'+(esPend(x)?' · <b style="color:#b45309">PENDIENTE</b>':'')+'</div>':''}
 <div class="grid"><div><label>Estado</label><select data-k="estado">${E.map(s=>`<option ${s==x.estado?'selected':''}>${s}</option>`).join('')}</select></div>
 <div><label>Próximo seguimiento</label><input type="date" data-k="proximo_seguimiento" value="${esc((x.proximo_seguimiento||'').slice(0,10))}"></div>
 <div><label>Contacto</label><input data-k="contacto" value="${esc(x.contacto)}" placeholder="Nombre de quien atendió"></div>
 <div class="n"><label>Notas</label><textarea data-k="notas" placeholder="Qué dijo, objeciones, cuándo volver a llamar...">${esc(x.notas)}</textarea></div></div>
 <div class="btns"><button class="sv" onclick="sv('${esc(x.id)}')">Guardar</button>${tel?`<a class="call" href="tel:${tel}">Llamar</a>`:''}${tel?`<a class="wa" target="_blank" rel="noopener" href="https://wa.me/${tel.slice(1)}${wa?'?text='+encodeURIComponent(wa):''}">WhatsApp</a>`:''}<span class="msg" id="m-${esc(x.id)}"></span></div></div>`;}
async function sv(id){const x=D.find(p=>p.id==id),c=$('c-'+id);if(!x||!c)return;const v={id};
 c.querySelectorAll('[data-k]').forEach(el=>v[el.dataset.k]=el.value);
 try{const r=await fetch('/api/webs/save',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(v)});
  const j=await r.json().catch(()=>({}));
  if(r.ok&&j.ok){Object.assign(x,{estado:v.estado,notas:v.notas,contacto:v.contacto,proximo_seguimiento:v.proximo_seguimiento||null});
   render();toast('✔ Guardado: '+x.negocio);return;}
  toast('✖ '+(j.error||'Error '+r.status));}catch(e){toast('✖ Sin conexión');}}
function toast(t){const e=$('toast');e.textContent=t;e.style.display='block';clearTimeout(e._t);e._t=setTimeout(()=>e.style.display='none',2200);}
load();
</script></body></html>"""


def crear(sb, d, user_error, ttl):
    """Alta manual de un contratista (tipo 'Contratistas (webs)')."""
    negocio = str(d.get("negocio") or "").strip()[:200]
    if not negocio:
        raise user_error("El nombre del negocio es obligatorio")
    rubro_in = str(d.get("rubro") or "").strip()[:100]
    es_ve = rubro_in.lower().startswith("caucheras")
    raw_tel = str(d.get("telefono") or "").strip()
    # Si vienen varios números separados por "/", el primero es el principal.
    dig = re.sub(r"\D", "", raw_tel.split("/")[0])
    if es_ve:
        if dig.startswith("58") and len(dig) == 12:
            pass
        elif dig.startswith("0") and len(dig) == 11:
            dig = "58" + dig[1:]
        elif len(dig) == 10 and dig[0] in "24":
            dig = "58" + dig
        else:
            raise user_error("Teléfono venezolano inválido: usa 0414-xxx-xxxx o 0251-xxx-xxxx")
        telefono_fmt = raw_tel[:80]
    else:
        if len(dig) == 11 and dig[0] == "1":
            dig = dig[1:]
        if len(dig) != 10:
            raise user_error("Teléfono inválido: usa 10 dígitos (ej. 786 337 5012)")
        telefono_fmt = "(%s) %s-%s" % (dig[:3], dig[3:6], dig[6:])
    if rubro_in.lower() == "oficinas de taxes (miami)":
        rubro_in = "Oficinas de Taxes"
    for r in _rows(sb, ttl):
        if r.get("telefono_norm") == dig:
            raise user_error("Ese teléfono ya existe: " + str(r.get("negocio") or "")[:80], 409)
    estado = str(d.get("estado") or "Por llamar").strip()
    if estado not in ESTADOS_WEB:
        estado = "Por llamar"
    fecha = str(d.get("proximo_seguimiento") or "").strip()
    if fecha:
        try:
            if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", fecha):
                raise ValueError
            date.fromisoformat(fecha)
        except ValueError:
            raise user_error("Fecha de seguimiento inválida")
    demo = str(d.get("demo_url") or "").strip()[:500]
    if demo and not re.match(r"https?://", demo, re.I):
        raise user_error("El link de demo debe empezar por https://")
    def t(k, n):
        return str(d.get(k) or "").strip()[:n]
    row = {"id": "wt-m-" + uuid.uuid4().hex[:8], "negocio": negocio,
           "telefono": telefono_fmt, "telefono_norm": dig,
           "contacto": t("contacto", 200), "rubro": rubro_in, "zona": t("zona", 100),
           "direccion": t("direccion", 300), "estado_web": t("estado_web", 50), "demo_url": demo,
           "gancho": t("gancho", 1000), "notas": t("notas", 2000), "estado": estado,
           "proximo_seguimiento": fecha or None, "updated_at": datetime.now(timezone.utc).isoformat()}
    sb().table(TABLE).insert(row).execute()
    with _LOCK:
        if _CACHE["rows"] is not None:
            _CACHE["rows"].append(row)
        _CACHE["payload"] = None
    return {"ok": True, "id": row["id"], "negocio": negocio}


# ---- Integrado en el CRM unico (pestanas por tipo) ----
EMBED_CSS = """#websRoot .whead{position:sticky;top:0;z-index:5;background:#0f172a;color:#fff;padding:10px 12px}
#websRoot .hb{display:flex;gap:8px;align-items:center;flex-wrap:wrap}
#websRoot .hb h1{font-size:18px;margin:0 auto 0 0}
#websRoot .wtabs{display:flex;gap:6px;margin-top:8px}
#websRoot .wtab{flex:1;background:#1e293b;color:#fff;border:1px solid #334155;padding:9px 8px;border-radius:8px;font-weight:700}
#websRoot .wtab.on{background:#f59e0b;color:#111;border-color:#f59e0b}
#websRoot .filters{display:grid;grid-template-columns:1fr 1fr;gap:6px;margin-top:8px}
#websRoot .filters input{grid-column:1/-1}
#websRoot .filters select,#websRoot .filters input{width:100%;padding:8px;border-radius:6px;border:0;font-size:15px}
#websRoot .stats{margin-top:6px;font-size:12px;opacity:.9}
#websRoot a.lnk{color:#fff;font-size:13px;text-decoration:underline}
#websRoot .wmain{width:100%;padding:8px 10px 40px;display:grid;grid-template-columns:1fr;gap:10px}
#websRoot .card{background:#fff;border-radius:10px;padding:12px;border-left:6px solid #94a3b8;box-shadow:0 1px 3px #0002;min-width:0}
#websRoot .card.s-seguimiento{border-color:#f59e0b}
#websRoot .card.s-interesado{border-color:#16a34a}
#websRoot .card.s-nocontesto{border-color:#f97316}
#websRoot .card.s-cerrado{border-color:#2563eb}
#websRoot .card.s-descartado{border-color:#cbd5e1;opacity:.7}
#websRoot .card.due{box-shadow:0 0 0 2px #f59e0b}
#websRoot .top{display:flex;gap:6px;align-items:baseline;flex-wrap:wrap}
#websRoot .nm{font-weight:700;font-size:17px}
#websRoot .b{border-radius:4px;padding:1px 7px;font-size:11px;font-weight:700;background:#e5e7eb;color:#374151}
#websRoot .b.alta{background:#fee2e2;color:#991b1b}
#websRoot .b.demo{background:#dbeafe;color:#1e40af}
#websRoot .tel{display:inline-block;font-size:19px;font-weight:800;color:#047857;text-decoration:none;margin:6px 0}
#websRoot .meta{font-size:13px;color:#444;margin:2px 0}
#websRoot .meta b{color:#111}
#websRoot .hook{font-size:13px;background:#fffbeb;border:1px solid #fde68a;border-radius:6px;padding:6px 8px;margin:6px 0}
#websRoot .grid{display:grid;grid-template-columns:1fr 1fr;gap:8px;margin-top:8px}
#websRoot .grid label{font-size:11px;color:#666;display:block}
#websRoot .grid input,#websRoot .grid select,#websRoot .grid textarea{width:100%;padding:8px;border:1px solid #ccc;border-radius:6px;font:inherit}
#websRoot .grid .n{grid-column:1/-1}
#websRoot textarea{min-height:56px;resize:vertical}
#websRoot .btns{margin-top:8px;display:flex;gap:8px;align-items:center;flex-wrap:wrap}
#websRoot button{padding:9px 14px;border:0;border-radius:6px;font-weight:600;cursor:pointer;font-size:14px}
#websRoot .sv{background:#16a34a;color:#fff}
#websRoot .call{background:#0066cc;color:#fff;text-decoration:none;padding:9px 14px;border-radius:6px;font-weight:600;font-size:14px}
#websRoot .wa{background:#128c7e;color:#fff;text-decoration:none;padding:9px 14px;border-radius:6px;font-weight:600;font-size:14px}
#websRoot .msg{font-size:13px;color:#16a34a}
#websRoot .empty{padding:30px;text-align:center;color:#555;grid-column:1/-1}
@media (min-width:760px){#websRoot .wmain{grid-template-columns:repeat(2,minmax(0,1fr));padding:12px 16px 40px}
#websRoot .whead{padding:10px 16px}
#websRoot .filters{grid-template-columns:2fr 1fr 1fr 1fr}
#websRoot .filters input{grid-column:auto}
#websRoot .wtabs{max-width:520px}}
@media (min-width:1280px){#websRoot .wmain{grid-template-columns:repeat(3,minmax(0,1fr))}}
#typebar{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:6px;background:#111827;padding:8px 12px;position:sticky;top:0;z-index:6}
#typebar button{min-width:0;padding:10px 6px;border-radius:8px;border:1px solid #374151;background:#1f2937;color:#fff;font-weight:700;font-size:13px;cursor:pointer;line-height:1.2}
@media (min-width:760px){#typebar{grid-template-columns:repeat(4,minmax(0,1fr))}#typebar button{font-size:14px;padding:10px}}
#typebar button.on{background:#f59e0b;color:#111;border-color:#f59e0b}
#websRoot{display:none;width:100%}
body.webs-on #websRoot{display:block}
body.webs-on header:not(.whead),body.webs-on #list{display:none}
#websRoot .whead{position:static}
.tipo-pick{display:grid;grid-template-columns:1fr 1fr;gap:10px;margin:10px 0}
.tipo-pick button{padding:18px 10px;font-size:15px;border-radius:10px;color:#fff}
#tpSlice{background:#1f3864}#tpWebs{background:#b45309}#tpTaxes{background:#0f766e}#tpCauch{background:#7c3aed}
#websRoot .card.s-demolisto{border-color:#7c3aed}
#websRoot .tel2{font-size:14px;font-weight:700;margin-left:8px}
"""
TYPEBAR = """<div id="typebar"><button id="tabSlice" class="on" onclick="setTipo('slice')">Slice (restaurantes)</button><button id="tabWebs" onclick="setTipo('contratistas')">Contratistas (Miami)</button><button id="tabTaxes" onclick="setTipo('taxes')">Oficinas de Taxes (Miami)</button><button id="tabCauch" onclick="setTipo('caucheras')">Caucheras (Barquisimeto)</button></div>"""
EMBED_HTML = """<div id="tipoModal" style="display:none;position:fixed;inset:0;background:#0007;z-index:13;align-items:center;justify-content:center;padding:12px"><div style="background:#fff;border-radius:12px;padding:18px;width:100%;max-width:460px"><h2 style="margin:0 0 6px;font-size:18px">+ Agregar nuevo</h2><p style="margin:0;color:#555">¿Qué tipo de registro quieres agregar?</p><div class="tipo-pick"><button id="tpSlice" onclick="abrirAgregar('slice')">Slice<br>(restaurantes)</button><button id="tpWebs" onclick="abrirAgregar('contratistas')">Contratistas<br>(Miami)</button><button id="tpTaxes" onclick="abrirAgregar('taxes')">Oficinas de Taxes<br>(Miami)</button><button id="tpCauch" onclick="abrirAgregar('caucheras')">Caucheras<br>(Barquisimeto)</button></div><div style="text-align:right"><button class="bt" onclick="cerrarTipo()">Cancelar</button></div></div></div>
<div id="websRoot">
<div class="whead"><div class="hb"><h1 id="wtitle">Webs Telotengo · Contratistas (Miami)</h1><button class="wtab" style="flex:0 0 auto;background:#b45309;border-color:#b45309" onclick="abrirAgregar(WTAB)">+ Agregar nuevo</button></div>
<div class="wtabs"><button class="wtab on" id="wtAll" onclick="wsetView('all')">Todos</button><button class="wtab" id="wtDue" onclick="wsetView('due')">Pendientes de hoy</button></div>
<div class="filters"><input id="wq" placeholder="Buscar negocio, zona o rubro..." oninput="wrender()">
<select id="wfe" onchange="wrender()"><option value="">Todos los estados</option></select>
<select id="wfr" onchange="wrender()"><option value="">Todos los rubros</option></select>
<select id="wfw" onchange="wrender()"><option value="">Estado web: todos</option></select></div>
<div class="stats" id="wcnt"></div></div>
<div class="wmain" id="wlist"></div>
</div>
<div id="wmodal" style="display:none;position:fixed;inset:0;background:#0007;z-index:12;align-items:flex-start;justify-content:center;overflow:auto;padding:16px 8px"><div style="background:#fff;border-radius:12px;padding:18px;width:100%;max-width:640px"><h2 id="wn_title" style="margin:0 0 10px;font-size:18px">+ Nuevo prospecto (Webs Telotengo)</h2><div class="modal-grid">
<div class="full"><label>Negocio *</label><input id="wn_negocio" placeholder="Ej: Enyel's Remodeling"></div>
<div><label>Teléfono *</label><input id="wn_telefono" placeholder="Ej: 786 337 5012"></div>
<div><label>Contacto</label><input id="wn_contacto" placeholder="Ej: Juan"></div>
<div><label>Rubro</label><select id="wn_rubro" onchange="wnRubroChange()"><option value="">-</option><optgroup label="Pestaña"><option value="Contratistas (Miami)">Contratistas (Miami)</option><option value="Oficinas de Taxes">Oficinas de Taxes (Miami)</option><option value="Caucheras (Barquisimeto)">Caucheras (Barquisimeto)</option></optgroup><optgroup label="Tipo de contratista"><option>HVAC</option><option>Remodelación</option><option>Electricidad</option><option>Plomería</option><option>Cercas</option><option>Handyman</option><option>Pintura</option></optgroup></select></div>
<div><label>Zona</label><input id="wn_zona" placeholder="Ej: Kendall"></div>
<div class="full"><label>Dirección</label><input id="wn_direccion"></div>
<div><label>Estado web</label><select id="wn_estado_web"><option value="">-</option><option>Web rota</option><option>Solo redes</option><option>Sin web</option><option>Web débil</option><option>Web OK</option></select></div>
<div><label>Link de demo</label><input id="wn_demo_url" placeholder="https://..."></div>
<div class="full"><label>Gancho sugerido</label><input id="wn_gancho"></div>
<div><label>Estado</label><select id="wn_estado"></select></div>
<div><label>Próximo seguimiento</label><input type="date" id="wn_seguimiento"></div>
<div class="full"><label>Notas</label><textarea id="wn_notas"></textarea></div></div>
<div class="modal-btns"><button class="sv" onclick="crearWeb()">Crear</button><button class="bt" onclick="cerrarWebModal()">Cancelar</button></div></div></div>
"""
EMBED_JS = """(function(){
let WD=[],WE=[],WVIEW='all',WLOADED=false,WTAB='contratistas';const W$=id=>document.getElementById(id);
const wesc=s=>String(s==null?'':s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const wsafe=u=>{u=String(u||'').trim();return /^https?:\/\//i.test(u)?u:'';};
function whoy(){const d=new Date();return d.getFullYear()+'-'+String(d.getMonth()+1).padStart(2,'0')+'-'+String(d.getDate()).padStart(2,'0');}
function wfdate(s){if(!s)return '';const [y,m,d]=s.slice(0,10).split('-');return d+'/'+m+'/'+y;}
const CERRADOS=['Descartado','Cerrado'];
function wesPend(x){return !!x.proximo_seguimiento&&x.proximo_seguimiento.slice(0,10)<=whoy()&&!CERRADOS.includes(x.estado);}
function wfill(id,first,vals){const s=W$(id);s.innerHTML='';s.add(new Option(first,''));[...new Set(vals.filter(Boolean))].sort().forEach(v=>s.add(new Option(v,v)));}
async function wload(){const r=await fetch('/api/webs/prospectos');if(r.status==401){location.href='/';return;}
 const R=await r.json();WD=R.prospectos;WE=R.estados;WLOADED=true;wfill('wfe','Todos los estados',WE);wfillTabFilters();wrender();}
function wfillTabFilters(){const T=wtabRows();wfill('wfr','Todos los rubros',T.map(x=>x.rubro));wfill('wfw','Estado web: todos',T.map(x=>x.estado_web));}
function wsetView(v){WVIEW=v;W$('wtAll').classList.toggle('on',v=='all');W$('wtDue').classList.toggle('on',v=='due');wrender();}
const WTABS={contratistas:'Contratistas (Miami)',taxes:'Oficinas de Taxes (Miami)',caucheras:'Caucheras (Barquisimeto)'};
function wgrupo(x){const r=String(x.rubro||'').trim().toLowerCase();if(r.indexOf('oficinas de taxes')==0)return 'taxes';if(r.indexOf('caucheras')==0)return 'caucheras';return 'contratistas';}
function wtabRows(){return WD.filter(x=>wgrupo(x)==WTAB);}
function wrender(){const q=W$('wq').value.trim().toLowerCase(),e=W$('wfe').value,ru=W$('wfr').value,w=W$('wfw').value;
 const T=wtabRows();
 let L=T.filter(x=>(!e||x.estado==e)&&(!ru||x.rubro==ru)&&(!w||x.estado_web==w)&&(!q||[x.negocio,x.zona,x.rubro,x.contacto,x.telefono,x.diagnostico].join(' ').toLowerCase().includes(q)));
 const pend=T.filter(wesPend).length;
 if(WVIEW=='due'){L=L.filter(wesPend);L.sort((a,b)=>a.proximo_seguimiento.localeCompare(b.proximo_seguimiento));}
 W$('wtDue').textContent='Pendientes de hoy ('+pend+')';
 const porEstado=WE.map(s=>s+' '+T.filter(x=>x.estado==s).length).join(' · ');
 W$('wcnt').textContent=L.length+' mostrados de '+T.length+' prospectos · '+porEstado;
 if(!L.length){W$('wlist').innerHTML='<div class="empty">'+(WVIEW=='due'?'No hay seguimientos pendientes para hoy.':'Sin resultados.')+'</div>';return;}
 W$('wlist').innerHTML=L.map(x=>wcard(x)).join('');}
function wcls(s){return String(s||'').toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g,'').replace(/\s/g,'');}
function wintl(x,raw){let d=String(raw||'').replace(/\D/g,'');if(!d)return '';
 if(wgrupo(x)=='caucheras'||/^58\d{10}$/.test(d)){if(d.length==11&&d[0]=='0')d='58'+d.slice(1);else if(d.length==10)d='58'+d;return d.length==12&&d.indexOf('58')==0?'+'+d:'';}
 if(d.length==11&&d[0]=='1')d=d.slice(1);return '+1'+d;}
function wphones(x){const parts=String(x.telefono||'').split('/').map(s=>s.trim()).filter(s=>s.replace(/\D/g,''));
 if(!parts.length)return [];
 const first=wintl(x,/\d/.test(x.telefono_norm||'')?x.telefono_norm:parts[0]);
 const out=[{txt:parts[0],tel:first}];parts.slice(1).forEach(p=>out.push({txt:p,tel:wintl(x,p)}));return out.filter(p=>p.tel);}
function wcard(x){const P=wphones(x),tel=P.length?P[0].tel:'';const demo=wsafe(x.demo_url),web=wsafe(x.web_actual);
 const wa=demo?'Hola, le comparto la demo de página web que preparamos para '+x.negocio+': '+demo:'';
 return `<div class="card s-${wcls(x.estado)} ${wesPend(x)?'due':''}" id="c-${wesc(x.id)}">
 <div class="top"><span class="nm">${wesc(x.negocio)}</span><span class="b">${wesc(x.rubro)}</span>${x.prioridad?'<span class="b '+wesc(x.prioridad.toLowerCase())+'">'+wesc(x.prioridad)+'</span>':''}${demo?'<span class="b demo">CON DEMO</span>':''}${x.lote?'<span class="b">Lote '+wesc(x.lote)+'</span>':''}</div>
 ${tel?`<a class="tel" href="tel:${tel}">📞 ${wesc(P[0].txt)}</a>`+P.slice(1).map(p=>`<a class="tel tel2" href="tel:${p.tel}">📞 ${wesc(p.txt)}</a>`).join(''):'<div class="meta">SIN TELÉFONO</div>'}
 <div class="meta">📍 <b>${wesc(x.zona)}</b>${x.direccion?' · '+wesc(x.direccion):''}</div>
 <div class="meta">⭐ <b>${wesc(x.rating)||'-'}</b> · <b>${wesc(x.resenas)||'0'}</b> reseñas · Web actual: <b>${wesc(x.estado_web)||'-'}</b>${web?' · <a target="_blank" rel="noopener noreferrer" href="'+wesc(web)+'">ver</a>':''}</div>
 ${x.diagnostico?'<div class="meta">'+wesc(x.diagnostico)+'</div>':''}
 ${x.gancho?'<div class="hook">💡 <b>Gancho:</b> '+wesc(x.gancho)+'</div>':''}
 ${demo?'<div class="meta">🖥️ <a target="_blank" rel="noopener noreferrer" href="'+wesc(demo)+'"><b>Ver demo</b></a></div>':''}
 ${x.proximo_seguimiento?'<div class="meta">📅 Próximo seguimiento: <b>'+wfdate(x.proximo_seguimiento)+'</b>'+(wesPend(x)?' · <b style="color:#b45309">PENDIENTE</b>':'')+'</div>':''}
 <div class="grid"><div><label>Estado</label><select data-k="estado">${WE.map(s=>`<option ${s==x.estado?'selected':''}>${s}</option>`).join('')}</select></div>
 <div><label>Próximo seguimiento</label><input type="date" data-k="proximo_seguimiento" value="${wesc((x.proximo_seguimiento||'').slice(0,10))}"></div>
 <div><label>Contacto</label><input data-k="contacto" value="${wesc(x.contacto)}" placeholder="Nombre de quien atendió"></div>
 <div class="n"><label>Notas</label><textarea data-k="notas" placeholder="Qué dijo, objeciones, cuándo volver a llamar...">${wesc(x.notas)}</textarea></div></div>
 <div class="btns"><button class="sv" onclick="wsv('${wesc(x.id)}')">Guardar</button>${tel?`<a class="call" href="tel:${tel}">Llamar</a>`:''}${P.map((p,i)=>`<a class="wa" target="_blank" rel="noopener" href="https://wa.me/${p.tel.slice(1)}${wa?'?text='+encodeURIComponent(wa):''}">WhatsApp${P.length>1?' '+(i+1):''}</a>`).join('')}<span class="msg" id="m-${wesc(x.id)}"></span></div></div>`;}
async function wsv(id){const x=WD.find(p=>p.id==id),c=W$('c-'+id);if(!x||!c)return;const v={id};
 c.querySelectorAll('[data-k]').forEach(el=>v[el.dataset.k]=el.value);
 try{const r=await fetch('/api/webs/save',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(v)});
  const j=await r.json().catch(()=>({}));
  if(r.ok&&j.ok){Object.assign(x,{estado:v.estado,notas:v.notas,contacto:v.contacto,proximo_seguimiento:v.proximo_seguimiento||null});
   wrender();wtoast('✔ Guardado: '+x.negocio);return;}
  wtoast('✖ '+(j.error||'Error '+r.status));}catch(e){wtoast('✖ Sin conexión');}}
function wtoast(t){const e=W$('toast');e.textContent=t;e.style.display='block';clearTimeout(e._t);e._t=setTimeout(()=>e.style.display='none',2200);}

function setTipo(t){if(t=='webs')t='contratistas';const w=t!='slice';if(w&&WTABS[t])WTAB=t;document.body.classList.toggle('webs-on',w);
 W$('tabSlice').classList.toggle('on',!w);W$('tabWebs').classList.toggle('on',w&&WTAB=='contratistas');W$('tabTaxes').classList.toggle('on',w&&WTAB=='taxes');W$('tabCauch').classList.toggle('on',w&&WTAB=='caucheras');
 try{history.replaceState(null,'',w?(WTAB=='contratistas'?'/webs':'/webs?rubro='+WTAB):'/');}catch(e){}
 if(w){W$('wtitle').textContent='Webs Telotengo · '+WTABS[WTAB];if(!WLOADED)wload();else{W$('wfr').value='';W$('wfw').value='';wfillTabFilters();wrender();}}}
function abrirAgregar(t){if(!t){W$('tipoModal').style.display='flex';return;}
 if(t=='webs')t=document.body.classList.contains('webs-on')?WTAB:'contratistas';
 W$('tipoModal').style.display='none';
 if(t=='slice'){showNewModal();return;}
 setTipo(t);const s=W$('wn_estado');s.innerHTML='';(WE.length?WE:['Por llamar','No contestó','Interesado','Seguimiento','Demo listo','Descartado','Cerrado']).forEach(v=>s.add(new Option(v,v)));
 W$('wn_rubro').value=t=='taxes'?'Oficinas de Taxes':t=='caucheras'?'Caucheras (Barquisimeto)':'Contratistas (Miami)';wnRubroChange();
 W$('wmodal').style.display='flex';}
function wnRubroChange(){const ve=W$('wn_rubro').value.toLowerCase().indexOf('caucheras')==0;W$('wn_telefono').placeholder=ve?'Ej: 0414-5546223':'Ej: 786 337 5012';}
function cerrarTipo(){W$('tipoModal').style.display='none';}
function cerrarWebModal(){W$('wmodal').style.display='none';}
async function crearWeb(){const g=id=>W$(id).value.trim();const d={negocio:g('wn_negocio'),telefono:g('wn_telefono'),contacto:g('wn_contacto'),rubro:g('wn_rubro'),zona:g('wn_zona'),direccion:g('wn_direccion'),estado_web:g('wn_estado_web'),demo_url:g('wn_demo_url'),gancho:g('wn_gancho'),estado:g('wn_estado'),proximo_seguimiento:g('wn_seguimiento'),notas:g('wn_notas')};
 if(!d.negocio||!d.telefono){wtoast('⚠ Negocio y teléfono son obligatorios');return;}
 try{const r=await fetch('/api/webs/nuevo',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(d)});const j=await r.json().catch(()=>({}));
  if(r.ok&&j.ok){cerrarWebModal();['wn_negocio','wn_telefono','wn_contacto','wn_rubro','wn_zona','wn_direccion','wn_demo_url','wn_gancho','wn_seguimiento','wn_notas'].forEach(id=>W$(id).value='');W$('wn_estado_web').value='';
   wtoast('✔ Prospecto creado: '+d.negocio);const nr=(d.rubro||'').toLowerCase();setTipo(nr.indexOf('oficinas de taxes')==0?'taxes':nr.indexOf('caucheras')==0?'caucheras':'contratistas');await wload();const c=W$('c-'+j.id);if(c)c.scrollIntoView({block:'center'});return;}
  wtoast('✖ '+(j.error||'Error '+r.status));}catch(e){wtoast('✖ Sin conexión');}}
if(location.pathname.indexOf('/webs')==0||/[?&]tipo=webs/.test(location.search)){const m=/[?&]rubro=(taxes|caucheras|contratistas)/.exec(location.search);setTipo(m?m[1]:'contratistas');}

window.wnRubroChange=wnRubroChange;window.setTipo=setTipo;window.abrirAgregar=abrirAgregar;window.cerrarTipo=cerrarTipo;window.cerrarWebModal=cerrarWebModal;window.crearWeb=crearWeb;window.wsetView=wsetView;window.wrender=wrender;window.wsv=wsv;
})();
"""
