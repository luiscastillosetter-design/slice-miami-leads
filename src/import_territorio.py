"""Importa la hoja 'MI TERRITORIO' del Excel de Georel al CRM, como origen separado ('Territorio Pizzerías').

Uso:
  python -m src.import_territorio "C:\\ruta\\CRM GEOREL APP (1).xlsx"           -> solo VISTA PREVIA (no escribe nada)
  python -m src.import_territorio "C:\\ruta\\CRM GEOREL APP (1).xlsx" --apply   -> respalda state.db y escribe

Es idempotente: re-importar actualiza los datos de origen (tabla territorio_leads) pero NUNCA pisa lo que ya
editaste en crm_gestion para un lead de territorio. La Lista 279 no se modifica.
"""
import csv
import datetime as dt
import difflib
import re
import shutil
import sys
import unicodedata
from collections import Counter
from . import config as C

SHEET = "MI TERRITORIO"
ORIGEN_279 = "Lista 279 (Doral/Miami)"
ORIGEN_TERR = "Territorio Pizzerías"
FIRST_NOTE_COL, LAST_NOTE_COL = 5, 28  # E..AB

COLORES_EXCLUIDOS = {"FFF4CCCC": "Rojo", "FFFFF2CC": "Amarillo", "FFD9EAD3": "Verde"}
COLORES_NEUTROS = {"FFFFFFFF", "00000000"}

NAMES = ["christian", "chistian", "rey", "dani", "francisco", "heidy", "lazaro", "macarena", "salvatore",
         "federica", "felix", "raul"]
CANON = {"chistian": "Christian", "lazaro": "Lázaro", "felix": "Félix", "raul": "Raúl"}
STOP = {"el", "la", "los", "las", "que", "de", "del", "a", "al", "un", "una", "y", "o", "no", "es", "esta", "en", "por",
        "para", "quien", "cualquiera", "otro", "otra", "mi", "su", "se", "me", "ya", "con", "siempre", "entra", "entre",
        "llamar", "hablar", "atiende", "esta", "alli", "aqui", "llega", "sale", "dijo", "dice"}


def norm(s):
    s = unicodedata.normalize("NFD", str(s or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"\s+", " ", s).strip()


def digits10(v):
    d = re.sub(r"\D", "", str(int(v)) if isinstance(v, (int, float)) else str(v or ""))
    return d[-10:] if len(d) >= 10 else ""


def fmt_phone(v):
    d = digits10(v)
    return f"+1 {d[:3]}-{d[3:6]}-{d[6:]}" if d else ""


def core_name(n):
    n = re.sub(r"\(.*?\)", " ", norm(n))
    n = re.sub(r"[^a-z0-9 ]", " ", n)
    drop = {"pizzeria", "pizza", "pizzas", "restaurant", "restaurante", "ristorante", "italiano", "italian", "and", "e",
            "the", "at", "miami", "bar", "grill", "cafe", "trattoria", "de", "la", "el", "il"}
    w = [x for x in n.split() if x not in drop]
    return " ".join(w) or n


def zip_of(a):
    m = re.search(r"\b(\d{5})\b", a or "")
    return m.group(1) if m else ""


# ---------- analisis de notas ----------
RE_NOANS = re.compile(r"no contest|no contestan|buzon|contestadora|apagad|desconect|fuera de servicio|no responde|"
                      r"no atienden|no atiende|sin respuesta|no hay respuesta|no han abierto|no cogen|no coge|"
                      r"timbra y|suena ocupado|ocupado")
RE_NOMAS = re.compile(r"no llamar|no mas\b|no les interesa|no interesa|no quiere|no quieren|no estan interesad")
RE_MALO = re.compile(r"desconectad|fuera de servicio|numero equivocado|numero malo|wrong number|disconnected|"
                     r"no existe|equivocado|no es (?:el )?numero|numero incorrecto")
RE_ING = re.compile(r"solo (?:habla )?ingles|only english|english only|no habla(?:n)? espa|no hablan? espanol|"
                    r"speak(?:s)? only english|habla(?:n)? solo ingles")
DAY = r"\b(?:lunes|martes|miercoles|jueves|viernes|sabado|domingo|monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b"
TIME = r"\d{1,2}(?::\d{2})?\s*(?:am|pm|a\.m\.|p\.m\.)"
RE_HOR = re.compile(rf"(?:despues de las? \d{{1,2}}(?::\d{{2}})?\s*(?:am|pm)?|antes de las? \d{{1,2}}(?::\d{{2}})?\s*(?:am|pm)?|"
                    rf"de \d{{1,2}}(?::\d{{2}})?\s*(?:am|pm)?\s*a\s*\d{{1,2}}(?::\d{{2}})?\s*(?:am|pm)|"
                    rf"{DAY}(?:\s*(?:,|y|o|e|a|al)\s*{DAY})*(?:\s+(?:a la|a las|de|en la|por la)?\s*(?:manana|tarde|noche|\d{{1,2}}(?::\d{{2}})?\s*(?:am|pm)?(?:\s*(?:a|-)\s*\d{{1,2}}(?::\d{{2}})?\s*(?:am|pm))?))?|"
                    rf"{TIME}|por la (?:manana|tarde)|en la (?:manana|tarde)|a partir de la \d{{1,2}}\s*(?:am|pm)?)")
RE_PREG = re.compile(r"(?i:preguntar por|pregunta por|preguntando por|dueñ[oa]|manager|encargad[oa]|owner|gerente)\s+(?i:es\s+|se llama\s+)?([A-ZÁÉÍÓÚÑ][a-záéíóúñ]{2,})")


def analizar(notas, fecha_hdr):
    """notas: lista de textos (orden de columnas = cronologico). Devuelve dict con conteos, resumen y extracciones."""
    items = [(fecha_hdr.get(i), t) for i, t in notas]
    n = len(items)
    noans = sum(1 for _, t in items if RE_NOANS.search(norm(t)))
    contacto_n = n - noans
    allnorm = [norm(t) for _, t in items]

    # contactos (los mas recientes primero)
    found = []
    for t in reversed(allnorm):
        for w in re.findall(r"[a-z]+", t):
            if w in NAMES and w not in found:
                found.append(w)
    for t in reversed([t for _, t in items]):
        for m in RE_PREG.finditer(t):
            w = norm(m.group(1))
            if w not in STOP and w not in found and w not in ("manager", "encargado", "encargada", "dueno", "duena", "owner"):
                found.append(w)
    canon = []
    for w in found:
        c = CANON.get(w, w.capitalize())
        if c not in canon and not (w == "chistian" and "Christian" in canon):
            canon.append(c)
    contacto = ", ".join(canon[:3])

    # horario: del dato mas reciente que lo tenga
    horario = ""
    for t in reversed(allnorm):
        hs = [re.sub(r"\s+", " ", m.group(0)).strip() for m in RE_HOR.finditer(t)]
        hs = [h for h in hs if re.search(r"\d|manana|tarde|noche", h) or re.search(DAY, h)]
        if hs:
            horario = "; ".join(dict.fromkeys(hs))
            break

    solo_ing = "si" if any(RE_ING.search(t) for t in allnorm) else "no"

    ultima = allnorm[-1] if allnorm else ""
    estado = "Por llamar"
    if ultima:
        if RE_MALO.search(ultima):
            estado = "Número malo"
        elif RE_NOMAS.search(ultima):
            estado = "No interesa"

    def lab(f, t):
        return (f"[{f}] " if f else "") + re.sub(r"\s+", " ", str(t)).strip()

    if items:
        last = items[-1]
        prev = items[:-1]
        resumen = f"ÚLTIMA NOTA: {lab(*last)}"
        resumen += f" || INTENTOS: {n} ({noans} sin respuesta/buzón/apagado, {contacto_n} con contacto/respuesta/nota activa)"
        if prev:
            resumen += " || HISTORIAL: " + " | ".join(lab(f, t) for f, t in prev)
    else:
        resumen = ""
    accionable = bool(contacto or horario or (contacto_n and estado == "Por llamar" and items))
    return dict(n=n, noans=noans, contacto_n=contacto_n, contacto=contacto, horario=horario, solo_ingles=solo_ing,
                estado=estado, resumen=resumen, ultima=items[-1][1] if items else "", accionable=accionable)


# ---------- lectura del Excel ----------
def fill_rgb(c):
    f = c.fill
    if f.fill_type != "solid":
        return "00000000"
    g = f.fgColor
    return g.rgb if g.type == "rgb" and isinstance(g.rgb, str) else "THEME"


def leer_hoja(path):
    import openpyxl
    wb = openpyxl.load_workbook(path)
    ws = wb[SHEET]
    hdr = {}
    for c in range(FIRST_NOTE_COL, LAST_NOTE_COL + 1):
        v = ws.cell(1, c).value
        if isinstance(v, (dt.datetime, dt.date)):
            hdr[c] = f"{v.day}/{v.month}"
    rows, excl = [], []
    for r in range(2, ws.max_row + 1):
        nombre = ws.cell(r, 1).value
        if not nombre or not str(nombre).strip():
            continue
        color = fill_rgb(ws.cell(r, 1))
        if color in COLORES_EXCLUIDOS:
            excl.append((r, nombre, COLORES_EXCLUIDOS[color]))
            continue
        notas = [(c, str(ws.cell(r, c).value).strip()) for c in range(FIRST_NOTE_COL, LAST_NOTE_COL + 1)
                 if ws.cell(r, c).value is not None and str(ws.cell(r, c).value).strip()]
        rows.append(dict(fila=r, nombre=str(nombre).strip(), plataforma=str(ws.cell(r, 2).value or "").strip(),
                         direccion=str(ws.cell(r, 3).value or "").strip(), tel=fmt_phone(ws.cell(r, 4).value),
                         color=color, notas=notas, hdr=hdr))
    return rows, excl


def cargar_279():
    with open(C.OUTPUT_DIR / "leads.csv", newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def buscar_duplicado(r, base):
    d10 = digits10(r["tel"])
    cn = core_name(r["nombre"])
    zp = zip_of(r["direccion"])
    best = None
    for b in base:
        why = None
        if d10 and digits10(b["telefono"]) == d10:
            why = "teléfono"
        elif cn and cn == core_name(b["nombre_encontrado"]):
            why = "nombre"
        elif zp and zp == zip_of(b["direccion"]) and difflib.SequenceMatcher(None, cn, core_name(b["nombre_encontrado"])).ratio() >= 0.88:
            why = "nombre parecido + mismo ZIP"
        if why:
            return b, why
    return best


def construir(path):
    rows, excl = leer_hoja(path)
    base = cargar_279()
    out = []
    for r in rows:
        a = analizar(r["notas"], r["hdr"])
        r.update(a)
        especial = r["color"] not in COLORES_NEUTROS
        r["color_especial"] = especial
        d = buscar_duplicado(r, base)
        r["dup"] = d
        r["dup_why"] = d[1] if d else ""
        r["dup_row"] = d[0] if d else None
        if d:
            b, why = d
            r["dup_nota"] = (f"Ya estaba en la Lista 279 como «{b['nombre_encontrado']}» (coincide por {why}). "
                             f"Se conservan ambos registros.")
        else:
            r["dup_nota"] = ""
        r["id"] = "TERR:" + core_name(r["nombre"]).replace(" ", "-") + "|" + digits10(r["tel"])
        out.append(r)
    return out, excl


def preview(rows, excl, total_hoja=None):
    print(f"\n=== VISTA PREVIA ({SHEET}) ===")
    print("Excluidas por color:", dict(Counter(c for _, _, c in excl)), f"(total {len(excl)})")
    print(f"A importar: {len(rows)} filas  (blancas/sin color: {sum(1 for r in rows if not r['color_especial'])}, "
          f"color especial: {sum(1 for r in rows if r['color_especial'])})")
    for r in rows:
        if r["color_especial"]:
            print(f"   color especial {r['color']}: {r['nombre']}")
    print("Por estado plataforma:", dict(Counter(r["plataforma"] for r in rows)))
    print("Con notas:", sum(1 for r in rows if r["n"]), "| sin notas:", sum(1 for r in rows if not r["n"]))
    print("Intentos registrados:", sum(r["n"] for r in rows), "(sin respuesta:", sum(r["noans"] for r in rows),
          "| contacto/respuesta:", sum(r["contacto_n"] for r in rows), ")")
    print("Estado asignado:", dict(Counter(r["estado"] for r in rows)))
    print("Contacto detectado:", sum(1 for r in rows if r["contacto"]), "| Horario detectado:", sum(1 for r in rows if r["horario"]),
          "| Solo inglés:", sum(1 for r in rows if r["solo_ingles"] == "si"), "| Accionables:", sum(1 for r in rows if r["accionable"]))
    dups = [r for r in rows if r["dup"]]
    print(f"Duplicados con Lista 279: {len(dups)}  ({dict(Counter(r['dup_why'] for r in dups))})")
    for r in dups:
        print(f"   {r['nombre']!r}  ~  {r['dup_row']['nombre_encontrado']!r}  [{r['dup_why']}]")
    ph = Counter(digits10(r["tel"]) for r in rows if r["tel"])
    internos = {k: v for k, v in ph.items() if v > 1}
    print(f"Teléfonos repetidos dentro del propio territorio: {len(internos)} (se importan ambos, ids distintos por nombre)")
    print("\nMuestra de extracción (contacto | horario | estado):")
    for r in [x for x in rows if x["contacto"] or x["horario"]][:25]:
        print(f"   {r['nombre'][:34]:34} | {r['contacto'][:24]:24} | {r['horario'][:40]:40} | {r['estado']}")


def aplicar(rows):
    from .legacy_db import db
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    bak = C.DB_PATH.with_name(f"state.db.bak_{stamp}")
    if C.DB_PATH.exists():
        shutil.copy(C.DB_PATH, bak)
        print("Respaldo:", bak)
    con = db()
    try:
        with con:
            con.execute("""CREATE TABLE IF NOT EXISTS territorio_leads(input_name TEXT PRIMARY KEY, fila INTEGER, nombre TEXT,
                plataforma TEXT, direccion TEXT, telefono TEXT, color TEXT, color_especial INTEGER, intentos INTEGER,
                sin_respuesta INTEGER, con_contacto INTEGER, ultima_nota TEXT, accionable INTEGER, dup_con TEXT)""")
            nuevos = 0
            for r in rows:
                con.execute("""INSERT INTO territorio_leads VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                    ON CONFLICT(input_name) DO UPDATE SET fila=excluded.fila,nombre=excluded.nombre,plataforma=excluded.plataforma,
                    direccion=excluded.direccion,telefono=excluded.telefono,color=excluded.color,color_especial=excluded.color_especial,
                    intentos=excluded.intentos,sin_respuesta=excluded.sin_respuesta,con_contacto=excluded.con_contacto,
                    ultima_nota=excluded.ultima_nota,accionable=excluded.accionable,dup_con=excluded.dup_con""",
                            (r["id"], r["fila"], r["nombre"], r["plataforma"], r["direccion"], r["tel"], r["color"],
                             int(r["color_especial"]), r["n"], r["noans"], r["contacto_n"], r["ultima"], int(r["accionable"]),
                             r["dup_row"]["input_name"] if r["dup_row"] else ""))
                notas = r["resumen"]
                if r["color_especial"]:
                    notas = (f"[Color especial en Excel: {r['color']}] " + notas).strip()
                if r["dup"]:
                    notas = (r["dup_nota"] + " " + notas).strip()
                cur = con.execute("""INSERT OR IGNORE INTO crm_gestion(input_name,estado,contacto,horario,fecha_cita,notas,
                    solo_ingles,ts,updated_at,origen_lista,es_duplicado,dup_nota) VALUES(?,?,?,?,?,?,?,NULL,NULL,?,?,?)""",
                                  (r["id"], r["estado"], r["contacto"], r["horario"], "", notas[:2000], r["solo_ingles"],
                                   ORIGEN_TERR, "si" if r["dup"] else "no", r["dup_nota"]))
                nuevos += cur.rowcount
        print(f"Importados: {len(rows)} filas ({nuevos} nuevas en crm_gestion; las ya existentes conservan tus ediciones).")
    finally:
        con.close()


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if not args:
        print(__doc__)
        return
    rows, excl = construir(args[0])
    preview(rows, excl)
    if "--apply" in sys.argv:
        aplicar(rows)
    else:
        print("\n(Vista previa: no se escribió nada. Agrega --apply para importar.)")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
