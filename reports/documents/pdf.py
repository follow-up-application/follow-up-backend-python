import json
from collections import Counter
from datetime import datetime
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.graphics.barcode import qr
from reportlab.graphics.shapes import Drawing
from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas
from reportlab.platypus import Image, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from reports.documents import theme

_FILTER_LABELS = {
    "desde": "Desde",
    "hasta": "Hasta",
    "cicloLectivoId": "Ciclo Lectivo",
    "ciclo_id": "Ciclo Lectivo",
    "periodoId": "Periodo",
    "periodo_id": "Periodo",
    "cursoDivisionTurnoId": "Curso / Division",
    "curso_id": "Curso / Division",
    "materiaId": "Materia",
    "materia_id": "Materia",
    "alumnoId": "Alumno",
    "alumno_id": "Alumno",
    "estado": "Estado",
    "accion": "Accion",
    "actorId": "Actor",
}


def _register_fonts() -> tuple[str, str]:
    """
    Registra DejaVuSans si esta disponible en templates/, o hace fallback seguro a Helvetica.
    Retorna (font_normal, font_bold).
    """
    templates_dir = Path(__file__).parent / "templates"
    regular_path = templates_dir / "DejaVuSans.ttf"
    bold_path = templates_dir / "DejaVuSans-Bold.ttf"

    if regular_path.exists():
        pdfmetrics.registerFont(TTFont("DejaVu", str(regular_path)))
        if bold_path.exists():
            pdfmetrics.registerFont(TTFont("DejaVu-Bold", str(bold_path)))
            font_bold = "DejaVu-Bold"
        else:
            font_bold = "DejaVu"
        pdfmetrics.registerFontFamily("DejaVu", normal="DejaVu", bold=font_bold)
        return "DejaVu", font_bold

    return "Helvetica", "Helvetica-Bold"


def _make_numbered_canvas(footer_left: str, font_name: str):
    """
    Fabrica una subclase de Canvas que estampa pie de pagina limpio con 'Pagina X de Y'.
    """
    class _NumberedCanvas(canvas.Canvas):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self._saved_page_states = []

        def showPage(self):
            self._saved_page_states.append(dict(self.__dict__))
            self._startPage()

        def save(self):
            total_pages = len(self._saved_page_states)
            for state in self._saved_page_states:
                self.__dict__.update(state)
                self._draw_footer(total_pages)
                super().showPage()
            super().save()

        def _draw_footer(self, total_pages: int):
            page_width, _ = self._pagesize
            margin_x = 15 * mm
            line_y = 13.5 * mm
            text_y = 9 * mm

            self.saveState()
            self.setStrokeColor(theme.BORDER)
            self.setLineWidth(0.5)
            self.line(margin_x, line_y, page_width - margin_x, line_y)

            self.setFont(font_name, 7.5)
            self.setFillColor(theme.OUTLINE)
            self.drawString(margin_x, text_y, footer_left)

            self.setFillColor(theme.SECONDARY)
            self.drawRightString(
                page_width - margin_x,
                text_y,
                f"Pagina {self._pageNumber} de {total_pages}",
            )
            self.restoreState()

    return _NumberedCanvas


def _build_qr_drawing(qr_data: str, size_mm: float = 30) -> Drawing:
    """
    Genera un codigo QR vectorial nativo de ReportLab escalado al tamano indicado en mm.
    """
    qr_widget = qr.QrCodeWidget(qr_data)
    bounds = qr_widget.getBounds()
    width = bounds[2] - bounds[0]
    height = bounds[3] - bounds[1]
    size = size_mm * mm
    drawing = Drawing(size, size, transform=[size / width, 0, 0, size / height, 0, 0])
    drawing.add(qr_widget)
    return drawing


def _build_header(
    content_width: float,
    *,
    institucion: str,
    institucion_meta: dict | None,
    es_certificado: bool,
    certificado: dict | None,
    fecha_emision: str,
    font_name: str,
    font_bold: str,
) -> Table:
    """
    Membrete Estilo A (Clasico): fondo blanco, logo oficial a la izquierda,
    datos institucionales al centro, etiqueta/fecha a la derecha y linea violeta debajo.
    """
    meta = institucion_meta or {}
    nombre_inst = str(meta.get("nombre") or institucion or "Institucion Educativa")
    cue = str(meta.get("cue") or "").strip()
    direccion = str(meta.get("direccion") or "").strip()
    telefono = str(meta.get("telefono") or "").strip()
    email = str(meta.get("email") or "").strip()

    linea_ubicacion = " - ".join([p for p in [f"CUE: {cue}" if cue else "", direccion] if p])
    linea_contacto = " - ".join([p for p in [f"Tel: {telefono}" if telefono else "", email] if p])

    estilo_inst = ParagraphStyle(
        "InstTitle",
        fontName=font_bold,
        fontSize=11.5,
        leading=14,
        textColor=theme.NEUTRAL,
    )
    estilo_sub = ParagraphStyle(
        "InstSub",
        fontName=font_name,
        fontSize=8,
        leading=10.5,
        textColor=theme.SECONDARY,
    )
    estilo_contact = ParagraphStyle(
        "InstContact",
        fontName=font_name,
        fontSize=7.5,
        leading=10,
        textColor=theme.OUTLINE,
    )

    info_parts = [Paragraph(escape(nombre_inst), estilo_inst)]
    if linea_ubicacion:
        info_parts.append(Paragraph(escape(linea_ubicacion), estilo_sub))
    if linea_contacto:
        info_parts.append(Paragraph(escape(linea_contacto), estilo_contact))

    logo_path = Path(__file__).parent / "templates" / "logo.png"
    if logo_path.exists():
        logo_cell = Image(str(logo_path), width=15 * mm, height=15 * mm, kind="proportional")
    else:
        logo_cell = ""

    badge_text = "CONSTANCIA OFICIAL" if es_certificado else "REPORTE OFICIAL"
    estilo_badge = ParagraphStyle(
        "HeaderBadge",
        fontName=font_bold,
        fontSize=7.5,
        leading=10,
        alignment=TA_CENTER,
        textColor=theme.PRIMARY_DARK,
    )
    badge_tbl = Table([[Paragraph(badge_text, estilo_badge)]], colWidths=[34 * mm], hAlign="RIGHT")
    badge_tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), theme.PRIMARY_LIGHT),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
    ]))

    estilo_right = ParagraphStyle(
        "HeaderRight",
        fontName=font_name,
        fontSize=8,
        leading=10.5,
        alignment=TA_RIGHT,
        textColor=theme.SECONDARY,
    )
    right_parts = [
        badge_tbl,
        Spacer(1, 1.5 * mm),
        Paragraph(f"Emitido: <b>{escape(fecha_emision)}</b>", estilo_right),
    ]
    if es_certificado and certificado and certificado.get("numero"):
        right_parts.append(Paragraph(escape(str(certificado["numero"])), estilo_right))

    logo_w = 18 * mm if logo_path.exists() else 0
    right_w = 40 * mm
    center_w = content_width - logo_w - right_w

    if logo_path.exists():
        row = [[logo_cell, info_parts, right_parts]]
        widths = [logo_w, center_w, right_w]
    else:
        row = [[info_parts, right_parts]]
        widths = [center_w, right_w]

    header_tbl = Table(row, colWidths=widths, hAlign="LEFT")
    header_tbl.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 0),
        ("TOPPADDING", (0, 0), (-1, -1), 0),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
        ("LINEBELOW", (0, 0), (-1, -1), 1.6, theme.PRIMARY),
    ]))
    return header_tbl


def _build_filters_box(filtros: dict | None, content_width: float, font_name: str, font_bold: str) -> Table | None:
    """
    Construye una caja compacta con los filtros aplicados al reporte operativo.
    """
    if not filtros:
        return None

    items = []
    for key, value in filtros.items():
        if value is None or value == "" or key in ("limite",):
            continue
        label = _FILTER_LABELS.get(key, key)
        val_str = str(value)
        if len(val_str) == 36 and val_str.count("-") == 4:
            val_str = val_str[:8] + "..."
        items.append((label, val_str))

    if not items:
        return None

    estilo_lbl = ParagraphStyle("FilterLbl", fontName=font_bold, fontSize=7, leading=9, textColor=theme.OUTLINE)
    estilo_val = ParagraphStyle("FilterVal", fontName=font_bold, fontSize=8.5, leading=11, textColor=theme.NEUTRAL)

    cols_per_row = min(4, len(items))
    col_w = content_width / cols_per_row
    rows = []
    for i in range(0, len(items), cols_per_row):
        chunk = items[i:i + cols_per_row]
        row_cells = [
            [Paragraph(escape(lbl.upper()), estilo_lbl), Paragraph(escape(val), estilo_val)]
            for lbl, val in chunk
        ]
        while len(row_cells) < cols_per_row:
            row_cells.append("")
        rows.append(row_cells)

    box = Table(rows, colWidths=[col_w] * cols_per_row, hAlign="LEFT")
    box.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), theme.SURFACE),
        ("BOX", (0, 0), (-1, -1), 0.6, theme.BORDER),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 7),
        ("RIGHTPADDING", (0, 0), (-1, -1), 7),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]))
    return box


def _build_data_table(
    columnas: list[str],
    filas: list[list],
    content_width: float,
    font_name: str,
    font_bold: str,
) -> Table:
    """
    Construye la tabla de datos con estilo FollowUp (encabezado #e8ddff/#4f378b,
    filas cebra #f4f3f7 y colores semanticos para estados academicos).
    """
    estilo_th = ParagraphStyle(
        "TableHeader",
        fontName=font_bold,
        fontSize=8,
        leading=10,
        textColor=theme.PRIMARY_DARK,
    )
    estilo_td = ParagraphStyle(
        "TableCell",
        fontName=font_name,
        fontSize=8,
        leading=10.5,
        textColor=theme.NEUTRAL,
    )

    num_cols = max(1, len(columnas))
    col_widths = [content_width / num_cols] * num_cols

    header_row = [Paragraph(escape(str(col)), estilo_th) for col in columnas]
    table_data = [header_row]

    if filas:
        for fila in filas:
            row_cells = []
            for valor in fila:
                texto = "" if valor is None else str(valor)
                color_hex = theme.status_color_hex(texto)
                if color_hex:
                    cell_html = f'<font color="{color_hex}"><b>{escape(texto)}</b></font>'
                else:
                    cell_html = escape(texto) if texto else "-"
                row_cells.append(Paragraph(cell_html, estilo_td))
            table_data.append(row_cells)
    else:
        estilo_empty = ParagraphStyle(
            "EmptyRow",
            fontName=font_name,
            fontSize=8.5,
            leading=11,
            alignment=TA_CENTER,
            textColor=theme.OUTLINE,
        )
        empty_row = [Paragraph("No se encontraron registros para los filtros seleccionados.", estilo_empty)]
        empty_row.extend([""] * (num_cols - 1))
        table_data.append(empty_row)

    tabla = Table(table_data, colWidths=col_widths, repeatRows=1, hAlign="LEFT")
    styles = [
        ("BACKGROUND", (0, 0), (-1, 0), theme.PRIMARY_LIGHT),
        ("BOX", (0, 0), (-1, -1), 0.6, theme.BORDER),
        ("INNERGRID", (0, 0), (-1, -1), 0.4, theme.BORDER),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]
    if filas:
        styles.append(("ROWBACKGROUNDS", (0, 1), (-1, -1), [theme.WHITE, theme.SURFACE]))
    else:
        styles.append(("SPAN", (0, 1), (-1, 1)))
        styles.append(("BACKGROUND", (0, 1), (-1, 1), theme.WHITE))

    tabla.setStyle(TableStyle(styles))
    return tabla


def _build_summary_bar(columnas: list[str], filas: list[list], content_width: float, font_name: str, font_bold: str) -> Table:
    """
    Construye una barra resumen al pie de la tabla de reportes con total de registros y conteo de estados.
    """
    estilo_left = ParagraphStyle("SumL", fontName=font_bold, fontSize=8.5, leading=11, textColor=theme.NEUTRAL)
    estilo_right = ParagraphStyle("SumR", fontName=font_name, fontSize=8, leading=11, alignment=TA_RIGHT, textColor=theme.SECONDARY)

    resumen_estados = ""
    estado_idx = next((i for i, col in enumerate(columnas) if str(col).strip().lower() in ("estado", "condicion")), None)
    if estado_idx is not None and filas:
        conteo = Counter(str(f[estado_idx]).strip() for f in filas if len(f) > estado_idx and f[estado_idx])
        partes = []
        for est, cant in conteo.most_common(4):
            color_hex = theme.status_color_hex(est) or theme.HEX_SECONDARY
            partes.append(f'<font color="{color_hex}"><b>{escape(est)}: {cant}</b></font>')
        resumen_estados = "   |   ".join(partes)

    bar = Table(
        [[Paragraph(f"Total de registros: {len(filas)}", estilo_left), Paragraph(resumen_estados, estilo_right)]],
        colWidths=[content_width * 0.35, content_width * 0.65],
        hAlign="LEFT",
    )
    bar.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), theme.SURFACE),
        ("BOX", (0, 0), (-1, -1), 0.6, theme.BORDER),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
        ("RIGHTPADDING", (0, 0), (-1, -1), 8),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]))
    return bar


def _build_signature_block(content_width: float, font_name: str, font_bold: str) -> Table:
    """
    Espacio formal de firma y sello institucional alineado a la derecha para certificados.
    """
    estilo_sig_title = ParagraphStyle("SigT", fontName=font_bold, fontSize=8.5, leading=11, alignment=TA_CENTER, textColor=theme.NEUTRAL)
    estilo_sig_sub = ParagraphStyle("SigS", fontName=font_name, fontSize=7.5, leading=10, alignment=TA_CENTER, textColor=theme.OUTLINE)

    sig_w = 56 * mm
    spacer_w = content_width - sig_w

    sig_box = Table(
        [[
            "",
            [
                Paragraph("Secretaria Academica", estilo_sig_title),
                Paragraph("Firma y Sello Institucional", estilo_sig_sub),
            ],
        ]],
        colWidths=[spacer_w, sig_w],
        hAlign="LEFT",
    )
    sig_box.setStyle(TableStyle([
        ("LINEABOVE", (1, 0), (1, 0), 0.7, theme.OUTLINE),
        ("TOPPADDING", (1, 0), (1, 0), 4),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 0),
    ]))
    return sig_box


def _build_verification_block(certificado: dict, content_width: float, font_name: str, font_bold: str) -> Table:
    """
    Construye el bloque oficial de autenticidad con codigo QR vectorial y hash SHA-256.
    """
    numero = str(certificado["numero"])
    hash_sha256 = str(certificado["hash"])
    qr_payload = json.dumps({"numero": numero, "hash": hash_sha256}, separators=(",", ":"))
    qr_drawing = _build_qr_drawing(qr_payload, size_mm=28)

    qr_frame = Table([[qr_drawing]], colWidths=[31 * mm], hAlign="CENTER")
    qr_frame.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), theme.WHITE),
        ("BOX", (0, 0), (-1, -1), 0.5, theme.BORDER),
        ("ALIGN", (0, 0), (-1, -1), "CENTER"),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ("LEFTPADDING", (0, 0), (-1, -1), 3),
        ("RIGHTPADDING", (0, 0), (-1, -1), 3),
    ]))

    estilo_meta = ParagraphStyle(
        "CertMeta",
        fontName=font_name,
        fontSize=8,
        leading=11.5,
        textColor=theme.NEUTRAL,
    )
    texto_verificacion = Paragraph(
        f'<font color="{theme.HEX_PRIMARY_DARK}"><b>VERIFICACION DE AUTENTICIDAD DIGITAL</b></font><br/>'
        f"<b>Certificado Nro:</b> {escape(numero)}<br/>"
        f'<b>Hash SHA-256:</b> <font color="{theme.HEX_SECONDARY}">{escape(hash_sha256)}</font><br/>'
        f'<font color="{theme.HEX_OUTLINE}">Escanee el codigo QR o valide su vigencia en '
        f"/api/v1/certificados/verificar.</font>",
        estilo_meta,
    )

    qr_col_w = 35 * mm
    bloque = Table([[qr_frame, texto_verificacion]], colWidths=[qr_col_w, content_width - qr_col_w], hAlign="LEFT")
    bloque.setStyle(TableStyle([
        ("BOX", (0, 0), (-1, -1), 0.6, theme.BORDER),
        ("BACKGROUND", (0, 0), (-1, -1), theme.SURFACE),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 7),
        ("RIGHTPADDING", (0, 0), (-1, -1), 8),
        ("TOPPADDING", (0, 0), (-1, -1), 7),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
    ]))
    return bloque


def build_pdf(
    path: Path,
    *,
    titulo: str,
    columnas: list[str],
    filas: list[list],
    institucion: str = "Institucion Educativa",
    certificado: dict | None = None,
    filtros: dict | None = None,
    institucion_meta: dict | None = None,
) -> None:
    """
    Genera un documento PDF formal con identidad visual FollowUp (Estilo A sobre hoja blanca):
    - Reportes operativos: orientacion A4 horizontal si tienen >= 6 columnas, caja de filtros y totales.
    - Certificados oficiales: A4 vertical, parrafo formal, firma/sello y bloque QR verificable.
    """
    font_name, font_bold = _register_fonts()
    es_certificado = certificado is not None
    ahora = datetime.now()
    fecha_emision = ahora.strftime("%d/%m/%Y")
    fecha_hora = ahora.strftime("%d/%m/%Y %H:%M")

    pagesize = A4 if (es_certificado or len(columnas) < 6) else landscape(A4)
    page_width, _ = pagesize
    margin_x = 15 * mm
    content_width = page_width - (2 * margin_x)

    doc = SimpleDocTemplate(
        str(path),
        pagesize=pagesize,
        leftMargin=margin_x,
        rightMargin=margin_x,
        topMargin=14 * mm,
        bottomMargin=20 * mm,
        title=titulo,
    )

    nombre_inst = str((institucion_meta or {}).get("nombre") or institucion or "Institucion Educativa")

    elementos = [
        _build_header(
            content_width,
            institucion=nombre_inst,
            institucion_meta=institucion_meta,
            es_certificado=es_certificado,
            certificado=certificado,
            fecha_emision=fecha_emision,
            font_name=font_name,
            font_bold=font_bold,
        ),
        Spacer(1, 5 * mm),
    ]

    if es_certificado:
        estilo_cert_title = ParagraphStyle(
            "CertTitle",
            fontName=font_bold,
            fontSize=15,
            leading=19,
            alignment=TA_CENTER,
            textColor=theme.TITLE_DARK,
        )
        estilo_cert_sub = ParagraphStyle(
            "CertSub",
            fontName=font_name,
            fontSize=8.5,
            leading=11,
            alignment=TA_CENTER,
            textColor=theme.SECONDARY,
        )
        estilo_body = ParagraphStyle(
            "CertBody",
            fontName=font_name,
            fontSize=9.5,
            leading=14.5,
            alignment=TA_JUSTIFY,
            textColor=theme.NEUTRAL,
        )
        estilo_cierre = ParagraphStyle(
            "CertClose",
            fontName=font_name,
            fontSize=8.5,
            leading=13,
            alignment=TA_LEFT,
            textColor=theme.SECONDARY,
        )

        accent_rule = Table([[""]], colWidths=[30 * mm], rowHeights=[1.5], hAlign="CENTER")
        accent_rule.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), theme.PRIMARY)]))

        numero_cert = str(certificado.get("numero", ""))
        alumno_label = str(certificado.get("alumno") or "").strip()
        intro_alumno = f" correspondiente a <b>{escape(alumno_label)}</b>" if alumno_label else ""

        elementos.extend([
            Paragraph(escape(titulo.upper()), estilo_cert_title),
            Spacer(1, 1.5 * mm),
            accent_rule,
            Spacer(1, 2 * mm),
            Paragraph(f"Certificado Nro <b>{escape(numero_cert)}</b> - Emitido el {fecha_emision}", estilo_cert_sub),
            Spacer(1, 6 * mm),
            Paragraph(
                f"Por medio de la presente, las autoridades de <b>{escape(nombre_inst)}</b> dejan "
                f"constancia de la situacion academica{intro_alumno} registrada al dia de la fecha, "
                f"conforme al siguiente detalle:",
                estilo_body,
            ),
            Spacer(1, 5 * mm),
            _build_data_table(columnas, filas, content_width, font_name, font_bold),
            Spacer(1, 5 * mm),
            Paragraph(
                f"Se extiende la presente constancia a pedido del interesado para ser presentada "
                f"ante las autoridades que la requieran, el {fecha_emision}.",
                estilo_cierre,
            ),
            Spacer(1, 12 * mm),
            _build_signature_block(content_width, font_name, font_bold),
            Spacer(1, 8 * mm),
            _build_verification_block(certificado, content_width, font_name, font_bold),
        ])
        footer_left = f"{titulo}  |  {numero_cert}  |  {fecha_hora}"
    else:
        estilo_rep_title = ParagraphStyle(
            "RepTitle",
            fontName=font_bold,
            fontSize=14,
            leading=18,
            textColor=theme.TITLE_DARK,
        )
        estilo_rep_sub = ParagraphStyle(
            "RepSub",
            fontName=font_name,
            fontSize=8.5,
            leading=11,
            textColor=theme.SECONDARY,
        )

        elementos.append(Paragraph(escape(titulo), estilo_rep_title))
        elementos.append(Paragraph("Detalle de registros academicos segun los criterios solicitados.", estilo_rep_sub))
        elementos.append(Spacer(1, 4 * mm))

        filters_box = _build_filters_box(filtros, content_width, font_name, font_bold)
        if filters_box is not None:
            elementos.append(filters_box)
            elementos.append(Spacer(1, 4 * mm))

        elementos.append(_build_data_table(columnas, filas, content_width, font_name, font_bold))
        elementos.append(Spacer(1, 3.5 * mm))
        elementos.append(_build_summary_bar(columnas, filas, content_width, font_name, font_bold))
        footer_left = f"{titulo}  |  {fecha_hora}"

    doc.build(elementos, canvasmaker=_make_numbered_canvas(footer_left, font_name))
