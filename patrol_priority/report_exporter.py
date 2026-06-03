# -*- coding: utf-8 -*-
"""
report_exporter.py  –  PatrolPriority
----------------------------------------
Generates briefing-ready reports from scoring results.

Outputs:
  - Excel (.xlsx) with ranking table, sub-scores and metadata
  - PDF  (.pdf)  with district priority map image + ranking table
                 formatted for operational briefings

Dependencies:
  - openpyxl  (bundled with most QGIS installations)
  - reportlab (PDF; installed separately or via OSGeo4W)

The exporter degrades gracefully: if reportlab is unavailable,
PDF export is skipped and the user is notified.
"""

import os
from datetime import datetime

try:
    import openpyxl
    from openpyxl.styles import (
        PatternFill, Font, Alignment, Border, Side, numbers
    )
    from openpyxl.utils import get_column_letter
    HAS_OPENPYXL = True
except ImportError:
    HAS_OPENPYXL = False

try:
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib import colors as rl_colors
    from reportlab.lib.units import cm
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.platypus import (
        SimpleDocTemplate, Table, TableStyle, Paragraph,
        Spacer, Image as RLImage
    )
    from reportlab.lib.enums import TA_CENTER, TA_LEFT
    HAS_REPORTLAB = True
except ImportError:
    HAS_REPORTLAB = False


# ---------------------------------------------------------------------------
# Colour constants
# ---------------------------------------------------------------------------
PRIORITY_COLORS = {
    "HIGH":   {"hex": "#E8393A", "rgb_rl": (0.91, 0.22, 0.23)},
    "MEDIUM": {"hex": "#F5A623", "rgb_rl": (0.96, 0.65, 0.14)},
    "LOW":    {"hex": "#3DA85C", "rgb_rl": (0.24, 0.66, 0.36)},
}
HEADER_BG  = "1E2A38"
HEADER_FG  = "FFFFFF"
ROW_ALT_BG = "F4F6F8"


def _priority_fill(priority: str):
    """Returns an openpyxl PatternFill for the given priority."""
    color = PRIORITY_COLORS.get(priority, {}).get("hex", "FFFFFF").lstrip("#")
    return PatternFill(start_color=color, end_color=color, fill_type="solid")


def _thin_border():
    thin = Side(style="thin", color="CCCCCC")
    return Border(left=thin, right=thin, top=thin, bottom=thin)


# ---------------------------------------------------------------------------
# Excel export
# ---------------------------------------------------------------------------

def export_excel(results: list, output_path: str, metadata: dict = None) -> str:
    """
    Export results to Excel. Returns the output path or raises on failure.
    metadata: optional dict with keys like analysis_date, district_layer, weights.
    """
    if not HAS_OPENPYXL:
        raise RuntimeError(
            "openpyxl is not installed. Install it via: "
            "pip install openpyxl"
        )

    wb = openpyxl.Workbook()

    # ------------------------------------------------------------------
    # Sheet 1: Ranking
    # ------------------------------------------------------------------
    ws = wb.active
    ws.title = "Ranking Patrullaje"

    # Title block
    ws.merge_cells("A1:J1")
    ws["A1"] = "PatrolPriority — Ranking de Sectores"
    ws["A1"].font      = Font(bold=True, size=16, color=HEADER_FG)
    ws["A1"].fill      = PatternFill(start_color=HEADER_BG, end_color=HEADER_BG, fill_type="solid")
    ws["A1"].alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[1].height = 30

    if metadata:
        ws.merge_cells("A2:J2")
        date_str = metadata.get("analysis_date", datetime.now().strftime("%d/%m/%Y %H:%M"))
        ws["A2"] = f"Análisis generado: {date_str}"
        ws["A2"].font      = Font(italic=True, size=10, color="666666")
        ws["A2"].alignment = Alignment(horizontal="center")

    # Column headers
    headers = [
        "Rango", "Sector", "Prioridad", "Score",
        "Delitos", "Sub: Delitos", "Sub: Alumbrado",
        "Sub: Transporte", "Sub: Población", "Sub: Cámaras"
    ]
    col_widths = [8, 28, 12, 10, 10, 14, 14, 14, 14, 12]

    header_row = 3
    for col, (h, w) in enumerate(zip(headers, col_widths), start=1):
        cell = ws.cell(row=header_row, column=col, value=h)
        cell.font      = Font(bold=True, color=HEADER_FG, size=11)
        cell.fill      = PatternFill(start_color=HEADER_BG, end_color=HEADER_BG, fill_type="solid")
        cell.alignment = Alignment(horizontal="center", vertical="center")
        cell.border    = _thin_border()
        ws.column_dimensions[get_column_letter(col)].width = w
    ws.row_dimensions[header_row].height = 20

    # Data rows
    for i, r in enumerate(results, start=1):
        row = header_row + i
        sub = r["sub_scores"]
        values = [
            i,
            r["district_name"],
            r["priority"],
            round(r["score"], 4),
            r["crime_count"],
            round(sub["crimes"],     3),
            round(sub["lighting"],   3),
            round(sub["transport"],  3),
            round(sub["population"], 3),
            round(sub["cameras"],    3),
        ]
        bg = ROW_ALT_BG if i % 2 == 0 else "FFFFFF"
        for col, val in enumerate(values, start=1):
            cell = ws.cell(row=row, column=col, value=val)
            cell.alignment = Alignment(horizontal="center")
            cell.border    = _thin_border()
            if col == 3:  # Priority column gets traffic-light colour
                cell.fill = _priority_fill(r["priority"])
                cell.font = Font(bold=True, color="FFFFFF")
            else:
                cell.fill = PatternFill(start_color=bg, end_color=bg, fill_type="solid")

    # Freeze top rows
    ws.freeze_panes = f"A{header_row + 1}"

    # ------------------------------------------------------------------
    # Sheet 2: Sub-score detail
    # ------------------------------------------------------------------
    ws2 = wb.create_sheet("Detalle Sub-scores")
    ws2.append(["Sector", "Score Compuesto", "Prioridad",
                "Delitos (raw)", "Alumbrado", "Transporte",
                "Población", "Cámaras"])
    for r in results:
        sub = r["sub_scores"]
        ws2.append([
            r["district_name"],
            round(r["score"],        4),
            r["priority"],
            round(sub["crimes"],     3),
            round(sub["lighting"],   3),
            round(sub["transport"],  3),
            round(sub["population"], 3),
            round(sub["cameras"],    3),
        ])

    # ------------------------------------------------------------------
    # Sheet 3: Config / metadata
    # ------------------------------------------------------------------
    if metadata:
        ws3 = wb.create_sheet("Configuración")
        ws3.append(["Parámetro", "Valor"])
        for k, v in metadata.items():
            ws3.append([str(k), str(v)])

    wb.save(output_path)
    return output_path


# ---------------------------------------------------------------------------
# PDF export
# ---------------------------------------------------------------------------

def export_pdf(results: list, output_path: str,
               map_image_path: str = None,
               metadata: dict = None) -> str:
    """
    Export results to PDF. Returns output path or raises on failure.
    map_image_path: optional path to a PNG/JPG map snapshot.
    """
    if not HAS_REPORTLAB:
        raise RuntimeError(
            "reportlab is not installed. Install it via: "
            "pip install reportlab"
        )

    doc = SimpleDocTemplate(
        output_path,
        pagesize=landscape(A4),
        rightMargin=1.5*cm, leftMargin=1.5*cm,
        topMargin=1.5*cm,   bottomMargin=1.5*cm,
    )

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "pp_title",
        parent=styles["Title"],
        fontSize=18, spaceAfter=6,
        textColor=rl_colors.HexColor("#1E2A38"),
    )
    subtitle_style = ParagraphStyle(
        "pp_subtitle",
        parent=styles["Normal"],
        fontSize=10, spaceAfter=12,
        textColor=rl_colors.HexColor("#666666"),
    )

    story = []

    # Header
    story.append(Paragraph("PatrolPriority — Informe de Patrullaje", title_style))
    date_str = (metadata or {}).get(
        "analysis_date", datetime.now().strftime("%d/%m/%Y %H:%M")
    )
    story.append(Paragraph(f"Generado: {date_str}", subtitle_style))

    # Optional map image
    if map_image_path and os.path.exists(map_image_path):
        img = RLImage(map_image_path, width=18*cm, height=10*cm)
        story.append(img)
        story.append(Spacer(1, 0.4*cm))

    # Ranking table
    table_data = [
        ["#", "Sector", "Prioridad", "Score",
         "Delitos", "Alumbrado", "Transporte", "Población", "Cámaras"]
    ]
    for i, r in enumerate(results, start=1):
        sub = r["sub_scores"]
        table_data.append([
            str(i),
            r["district_name"],
            r["priority"],
            f"{r['score']:.4f}",
            str(r["crime_count"]),
            f"{sub['lighting']:.3f}",
            f"{sub['transport']:.3f}",
            f"{sub['population']:.3f}",
            f"{sub['cameras']:.3f}",
        ])

    col_widths_pdf = [
        1.0*cm, 5.5*cm, 2.5*cm, 2.0*cm,
        2.0*cm, 2.5*cm, 2.5*cm, 2.5*cm, 2.5*cm
    ]

    t = Table(table_data, colWidths=col_widths_pdf, repeatRows=1)

    table_style = [
        ("BACKGROUND",  (0, 0), (-1, 0),  rl_colors.HexColor("#1E2A38")),
        ("TEXTCOLOR",   (0, 0), (-1, 0),  rl_colors.white),
        ("FONTNAME",    (0, 0), (-1, 0),  "Helvetica-Bold"),
        ("FONTSIZE",    (0, 0), (-1, 0),  9),
        ("ALIGN",       (0, 0), (-1, -1), "CENTER"),
        ("VALIGN",      (0, 0), (-1, -1), "MIDDLE"),
        ("FONTSIZE",    (0, 1), (-1, -1), 8),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1),
         [rl_colors.white, rl_colors.HexColor("#F4F6F8")]),
        ("GRID",        (0, 0), (-1, -1), 0.4, rl_colors.HexColor("#CCCCCC")),
        ("TOPPADDING",  (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]

    # Colour priority cells
    for i, r in enumerate(results, start=1):
        rgb = PRIORITY_COLORS.get(r["priority"], {}).get("rgb_rl", (1, 1, 1))
        table_style.extend([
            ("BACKGROUND", (2, i), (2, i), rl_colors.Color(*rgb)),
            ("TEXTCOLOR",  (2, i), (2, i), rl_colors.white),
            ("FONTNAME",   (2, i), (2, i), "Helvetica-Bold"),
        ])

    t.setStyle(TableStyle(table_style))
    story.append(t)

    # Footer note
    story.append(Spacer(1, 0.5*cm))
    story.append(Paragraph(
        "Este informe es de uso interno. Score compuesto basado en: "
        "delitos históricos, cobertura de alumbrado, transporte urbano, "
        "densidad poblacional y cámaras de seguridad.",
        subtitle_style
    ))

    doc.build(story)
    return output_path


# ---------------------------------------------------------------------------
# Availability check (called from UI)
# ---------------------------------------------------------------------------

def get_available_formats() -> list:
    """Returns list of available export format strings."""
    formats = []
    if HAS_OPENPYXL:
        formats.append("Excel (.xlsx)")
    if HAS_REPORTLAB:
        formats.append("PDF (.pdf)")
    return formats
