# core/reporte_pdf.py
# Genera un PDF descargable con el reporte de comparacion.
# Formato: encabezado compacto | badge semaforo | tabla comparativa | pie condicional.
# Entrada: dict estructurado devuelto por comparador.py (no markdown).

import io
from datetime import date
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import cm
from reportlab.lib import colors
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, HRFlowable
)

# ── Colores por veredicto ──────────────────────────────────────────────────
_VEREDICTO_COLORES = {
    "COMPATIBLE":        {"texto": "#1a6e1a", "fondo": "#e8f5e9", "borde": "#1a6e1a"},
    "INCOMPATIBLE":      {"texto": "#8b0000", "fondo": "#fdecea", "borde": "#8b0000"},
    "REQUIERE_REVISION": {"texto": "#7a4f00", "fondo": "#fff8e1", "borde": "#b8860b"},
}

# ── Iconos y colores por estado de fila ───────────────────────────────────
_ESTADO_ICONO = {
    "ok":       ("✓", "#1a6e1a"),
    "alerta":   ("⚠", "#b8860b"),
    "error":    ("✗", "#8b0000"),
    "sin_dato": ("—", "#808080"),
}


def _estilos():
    base = getSampleStyleSheet()
    return {
        "titulo": ParagraphStyle(
            "titulo", parent=base["Heading1"],
            fontSize=15, textColor=colors.HexColor("#1a3a5c"), spaceAfter=3,
        ),
        "meta": ParagraphStyle(
            "meta", parent=base["Normal"],
            fontSize=8, textColor=colors.grey, spaceAfter=0,
        ),
        "celda": ParagraphStyle(
            "celda", parent=base["Normal"], fontSize=8.5, leading=11,
        ),
        "celda_centro": ParagraphStyle(
            "celda_centro", parent=base["Normal"], fontSize=8.5, leading=11, alignment=1,
        ),
        "badge_texto": ParagraphStyle(
            "badge_texto", parent=base["Normal"], fontSize=11, leading=15,
        ),
        "pie": ParagraphStyle(
            "pie", parent=base["Normal"],
            fontSize=8, textColor=colors.grey, leading=11,
        ),
        "subtitulo": ParagraphStyle(
            "subtitulo", parent=base["Heading2"], fontSize=10,
            textColor=colors.HexColor("#2e6da4"), spaceBefore=8, spaceAfter=4,
        ),
    }


def _badge_veredicto(veredicto: str, resumen: str, estilos: dict) -> Table:
    """Badge de color con veredicto en negrita + resumen en una línea."""
    c = _VEREDICTO_COLORES.get(veredicto, _VEREDICTO_COLORES["REQUIERE_REVISION"])
    estilo = ParagraphStyle(
        "badge_inner", parent=estilos["badge_texto"],
        textColor=colors.HexColor(c["texto"]),
    )
    contenido = Paragraph(
        f"<b>{veredicto.replace('_', ' ')}</b><br/>{resumen}", estilo
    )
    t = Table([[contenido]], colWidths=[17 * cm])
    t.setStyle(TableStyle([
        ("BACKGROUND",    (0, 0), (-1, -1), colors.HexColor(c["fondo"])),
        ("BOX",           (0, 0), (-1, -1), 0.75, colors.HexColor(c["borde"])),
        ("LEFTPADDING",   (0, 0), (-1, -1), 10),
        ("RIGHTPADDING",  (0, 0), (-1, -1), 10),
        ("TOPPADDING",    (0, 0), (-1, -1), 8),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
    ]))
    return t


def _tabla_comparativa(filas: list, estilos: dict):
    """
    Arma la tabla: Parámetro | Solicitado | Candidato | Diferencia | Estado.
    Las filas de núcleo de seguridad llevan fondo levemente distinto.
    """
    if not filas:
        return Paragraph("Sin parámetros comparables disponibles.", estilos["celda"])

    encabezado = ["Parámetro", "Solicitado", "Candidato", "Diferencia", ""]
    datos = [encabezado]
    estilos_fila = []
    idx = 1  # fila 0 es el encabezado

    for f in filas:
        icono, color_hex = _ESTADO_ICONO.get(f.get("estado", "sin_dato"), ("—", "#808080"))

        parametro = f.get("parametro") or "—"
        nota = f.get("nota")
        if nota:
            parametro = f"{parametro}<br/><font size=7 color='#666666'>{nota}</font>"

        datos.append([
            Paragraph(parametro,                              estilos["celda"]),
            Paragraph(str(f.get("solicitado") or "—"),       estilos["celda"]),
            Paragraph(str(f.get("candidato")  or "—"),       estilos["celda"]),
            Paragraph(str(f.get("diferencia") or "—"),       estilos["celda_centro"]),
            Paragraph(
                f"<font color='{color_hex}'><b>{icono}</b></font>",
                estilos["celda_centro"]
            ),
        ])

        # Fondo diferenciado para filas de núcleo de seguridad
        if f.get("nucleo_seguridad"):
            estilos_fila.append(
                ("BACKGROUND", (0, idx), (-1, idx), colors.HexColor("#fff3e0"))
            )
        idx += 1

    t = Table(
        datos,
        colWidths=[5*cm, 3.8*cm, 3.8*cm, 2.4*cm, 2*cm],
        repeatRows=1,
    )
    estilo_base = [
        ("BACKGROUND",   (0, 0), (-1, 0), colors.HexColor("#2e6da4")),
        ("TEXTCOLOR",    (0, 0), (-1, 0), colors.white),
        ("FONTNAME",     (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE",     (0, 0), (-1, 0), 9),
        ("GRID",         (0, 0), (-1, -1), 0.25, colors.HexColor("#cccccc")),
        ("VALIGN",       (0, 0), (-1, -1), "MIDDLE"),
        ("ALIGN",        (3, 0), (4, -1), "CENTER"),
        ("TOPPADDING",   (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING",(0, 0), (-1, -1), 5),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1),
         [colors.white, colors.HexColor("#f7f9fb")]),
    ]
    t.setStyle(TableStyle(estilo_base + estilos_fila))
    return t


def generar_reporte_pdf(
    consulta: str,
    modelo_candidato: str,
    score_similitud: float,
    reporte_md,          # nombre heredado; ahora acepta dict O str (legacy)
) -> bytes:
    """
    Genera el PDF en memoria y devuelve bytes listos para descargar.

    reporte_md puede ser:
      - dict estructurado (nuevo formato, salida de comparar_con_claude)
      - str markdown (formato viejo, compatibilidad con historial existente)
    """
    # Compatibilidad con reportes viejos guardados como string
    if isinstance(reporte_md, str):
        reporte = {
            "veredicto": "REQUIERE_REVISION",
            "resumen": "Reporte en formato anterior.",
            "tabla": [],
            "no_verificado": [],
            "raw": reporte_md,
        }
    else:
        reporte = reporte_md or {}

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer, pagesize=A4,
        leftMargin=2*cm, rightMargin=2*cm,
        topMargin=2*cm, bottomMargin=2*cm,
    )
    estilos = _estilos()
    el = []

    # ── Encabezado ───────────────────────────────────────────────────────────
    el.append(Paragraph("Reporte de Sustitución", estilos["titulo"]))
    el.append(Paragraph(
        f"Analista de Catálogos Industriales · {date.today().strftime('%d/%m/%Y')}",
        estilos["meta"]
    ))
    el.append(HRFlowable(width="100%", thickness=1, color=colors.HexColor("#2e6da4")))
    el.append(Spacer(1, 6))

    # ── Fila de datos compacta (solicitado / candidato / similitud) ───────────
    info = Table(
        [[
            "Solicitado",    consulta,
            "Candidato",     modelo_candidato,
            "Similitud",     f"{score_similitud:.1%}",
        ]],
        colWidths=[2.2*cm, 5.3*cm, 2.2*cm, 4*cm, 1.8*cm, 1.5*cm],
    )
    info.setStyle(TableStyle([
        ("FONTSIZE",     (0, 0), (-1, -1), 8),
        ("FONTNAME",     (0, 0), (-1, -1), "Helvetica-Bold"),
        ("FONTNAME",     (1, 0), (1, 0),   "Helvetica"),
        ("FONTNAME",     (3, 0), (3, 0),   "Helvetica"),
        ("FONTNAME",     (5, 0), (5, 0),   "Helvetica"),
        ("BACKGROUND",   (0, 0), (-1, -1), colors.HexColor("#f0f4f8")),
        ("GRID",         (0, 0), (-1, -1), 0.25, colors.HexColor("#cccccc")),
        ("VALIGN",       (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING",   (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING",(0, 0), (-1, -1), 5),
    ]))
    el.append(info)
    el.append(Spacer(1, 10))

    # ── Badge de veredicto ────────────────────────────────────────────────────
    el.append(_badge_veredicto(
        reporte.get("veredicto", "REQUIERE_REVISION"),
        reporte.get("resumen", ""),
        estilos,
    ))
    el.append(Spacer(1, 10))

    # ── Tabla comparativa ─────────────────────────────────────────────────────
    el.append(Paragraph("Comparación técnica", estilos["subtitulo"]))
    el.append(_tabla_comparativa(reporte.get("tabla", []), estilos))

    # ── Pie condicional: no verificado ────────────────────────────────────────
    no_ver = reporte.get("no_verificado", [])
    if no_ver:
        el.append(Spacer(1, 8))
        el.append(Paragraph(
            "<b>No verificado:</b> " + " · ".join(no_ver),
            estilos["pie"]
        ))

    # ── Fallback: texto crudo si vino del formato viejo ───────────────────────
    if reporte.get("raw"):
        el.append(Spacer(1, 10))
        el.append(Paragraph("Detalle (formato anterior)", estilos["subtitulo"]))
        for linea in str(reporte["raw"]).split("\n"):
            linea = linea.strip()
            if linea:
                el.append(Paragraph(linea, estilos["celda"]))

    # ── Disclaimer ────────────────────────────────────────────────────────────
    el.append(Spacer(1, 14))
    el.append(HRFlowable(width="100%", thickness=0.5, color=colors.HexColor("#cccccc")))
    el.append(Paragraph(
        "La decisión económica y final de sustitución es responsabilidad del ingeniero a cargo.",
        estilos["pie"]
    ))

    doc.build(el)
    return buffer.getvalue()