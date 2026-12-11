let D=[],E=[],waLead=null;const $=id=>document.getElementById(id);
const esc=s=>String(s==null?'':s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
function showNewModal(){$('modal').classList.add('show');}
function closeNewModal(){$('modal').classList.remove('show');['nm','tel','dir','contact','hrs','src','note'].forEach(id=>$(id).value='');$('src').value='Manual';}
function showWASelector(leadId){waLead=leadId;$('wa-selector').classList.add('show');}
function closeWASelector(){$('wa-selector').classList.remove('show');waLead=null;}
async function createNew(){const n=$(nm).value.trim();const t=$(tel).value.trim();if(!n||!t){toast('⚠ Nombre y teléfono son obligatorios');return;}
 const r=await fetch('/api/leads/nuevo',{method:'POST',body:JSON.stringify({nombre:n,telefono:t,direccion:$(dir).value.trim(),contacto:$(contact).value.trim(),horario:$(hrs).value.trim(),origen:$(src).value,notas:$(note).value.trim()})});
 if(!r.ok){toast('✖ Error al crear');return;}const j=await r.json();if(j.ok){toast('✔ Restaurante creado: '+j.nombre);closeNewModal();load();}else{toast('✖ '+j.error);}}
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
 return(!o||(o=='manual')==isMan||(o=='terr')==isTerr||(o=='279')==is279)&&(!z||x.zona==z)&&(!e||x.estado==e)&&(!q||x.nombre.toLowerCase().includes(q));});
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
async function repT(){const L=D.filter(x=>x.origen=='Territorio Pizzerías'&&nivel(x)<4&&(nivel(x)<3||x.accionable||x.updated_at)).sort((a,b)=>nivel(a)-nivel(b)||a.zona.localeCompare(b.zona)||a.nombre.localeCompare(b.nombre));
 if(!L.length){toast('No hay leads accionables de Territorio Pizzerías (0 copiados).');return;}
 const rows=L.map(x=>{let f='';if(x.updated_at){const d=new Date(x.updated_at*1000);f=d.getFullYear()+'-'+p2(d.getMonth()+1)+'-'+p2(d.getDate())+' '+p2(d.getHours())+':'+p2(d.getMinutes());}
  return [f,x.nombre,x.zona,x.tel,x.dir,x.estado,x.solo_ingles=='si'?'Sí':'No',x.contacto,x.horario,x.fecha_cita,(x.es_dup=='si'?'[DUPLICADO Lista 279] ':'')+x.notas].map(cl).join('\t');}).join('\n');
 try{await navigator.clipboard.writeText(rows)}catch(e){const t=document.createElement('textarea');t.value=rows;document.body.append(t);t.select();document.execCommand('copy');t.remove();}
 toast('✔ '+L.length+' lead(s) de Territorio Pizzerías copiados. Pega con Ctrl+V en Google Sheets.');}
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
