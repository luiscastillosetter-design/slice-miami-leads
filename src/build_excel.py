"""Genera output/CRM_Llamadas_Slice_Listo.xlsx. Uso: python -m src.build_excel"""
from collections import Counter
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.worksheet.datavalidation import DataValidation
from . import config as C
from .crm_data import load_leads, ZONA1, ZONA2, ZONA3

ESTADOS = ["Por llamar", "No contestó", "Recado dejado", "Cita Georel", "No interesa", "Número malo"]
COLS = [("zona_ruta", "Zona_Ruta", 26), ("#", "#", 5), ("nombre_encontrado", "Restaurante", 34), ("score", "Score", 8),
        ("prioridad", "Prioridad", 10), ("telefono", "Teléfono", 18), ("direccion", "Dirección", 44),
        ("rating", "Rating", 8), ("num_resenas", "Reseñas", 9), ("sitio_web", "Sitio web", 28),
        ("instagram", "Instagram", 24), ("notas", "Notas lead", 30), ("maps_url", "Google Maps", 14)]
CALL = [("Estado_Llamada", 16), ("Contacto_Encargado", 22), ("Mejor_Horario", 16),
        ("Fecha_Cita_Georel", 18), ("Notas_Llamada", 40)]


def main():
    leads = load_leads()
    wb = Workbook(); ws = wb.active; ws.title = "Llamadas"
    ws.append([c[1] for c in COLS] + [c[0] for c in CALL])
    for i, r in enumerate(leads, 1):
        ws.append([i if k == "#" else r.get(k, "") for k, _, _ in COLS] + ["Por llamar", "", "", "", ""])
    hdr = PatternFill("solid", fgColor="1F3864"); callh = PatternFill("solid", fgColor="C55A11")
    for j, c in enumerate(ws[1], 1):
        c.font = Font(bold=True, color="FFFFFF"); c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        c.fill = hdr if j <= len(COLS) else callh
    widths = [w for _, _, w in COLS] + [w for _, w in CALL]
    for j, w in enumerate(widths, 1):
        ws.column_dimensions[ws.cell(1, j).column_letter].width = w
    tel = [k for k, _, _ in COLS].index("telefono") + 1
    mp = [k for k, _, _ in COLS].index("maps_url") + 1
    zfill = {ZONA1: "E2EFDA", ZONA2: "FFF2CC", ZONA3: "DDEBF7"}
    for row in ws.iter_rows(min_row=2):
        row[tel - 1].number_format = "@"; row[tel - 1].data_type = "s"
        url = row[mp - 1].value
        if url:
            row[mp - 1].hyperlink = url; row[mp - 1].value = "Abrir mapa"; row[mp - 1].font = Font(color="0563C1", underline="single")
        row[0].fill = PatternFill("solid", fgColor=zfill[row[0].value]); row[0].font = Font(bold=True)
        for c in row[len(COLS):]:
            c.fill = PatternFill("solid", fgColor="FFFBF0")
        for c in row[:len(COLS)]:
            c.alignment = Alignment(vertical="top", wrap_text=c.column in (7, 12))
    ec = ws.cell(1, len(COLS) + 1).column_letter
    dv = DataValidation(type="list", formula1='"' + ",".join(ESTADOS) + '"', allow_blank=True)
    ws.add_data_validation(dv); dv.add(f"{ec}2:{ec}{len(leads) + 1}")
    ws.freeze_panes = "D2"; ws.auto_filter.ref = ws.dimensions; ws.row_dimensions[1].height = 32
    ws.sheet_view.zoomScale = 100
    out = C.OUTPUT_DIR / "CRM_Llamadas_Slice_Listo.xlsx"
    wb.save(out)
    cnt = Counter(r["zona_ruta"] for r in leads)
    print(f"{out}  ({len(leads)} leads)")
    for z in (ZONA1, ZONA2, ZONA3):
        print(f"  {z}: {cnt[z]}")


if __name__ == "__main__":
    main()
