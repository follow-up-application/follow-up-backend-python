import json
from pathlib import Path
from reportlab.graphics.barcode import qr
from reportlab.graphics.shapes import Drawing
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle


def _build_qr_drawing(qr_data: str, size_mm: float = 32) -> Drawing:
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


def _build_verification_block(certificado: dict, font_name: str) -> Table:
    """
    Construye el bloque de pie de pagina con el codigo QR y la leyenda oficial de verificacion.
    """
    numero = certificado["numero"]
    hash_sha256 = certificado["hash"]
    qr_payload = json.dumps({"numero": numero, "hash": hash_sha256}, separators=(",", ":"))
    qr_drawing = _build_qr_drawing(qr_payload, size_mm=32)

    estilo_meta = ParagraphStyle(
        "CertMeta",
        fontName=font_name,
        fontSize=8,
        leading=11,
        textColor=colors.HexColor("#1F2937"),
    )
    texto_verificacion = Paragraph(
        f"<b>Verificacion de autenticidad</b><br/>"
        f"<b>Certificado Nro:</b> {numero}<br/>"
        f"<b>Hash SHA-256:</b> {hash_sha256}<br/>"
        f"Escanee el codigo QR o verifique la vigencia de este documento en "
        f"/api/v1/certificados/verificar.",
        estilo_meta,
    )

    bloque = Table([[qr_drawing, texto_verificacion]], colWidths=[36 * mm, 144 * mm], hAlign="LEFT")
    bloque.setStyle(TableStyle([
        ("BOX", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#F8FAFC")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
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
) -> None:
    """
    Genera un documento PDF tabular estandar con diseno institucional,
    margenes profesionales, filas alternadas y bloque QR opcional para certificados.
    """
    font_path = Path(__file__).parent / "templates" / "DejaVuSans.ttf"
    if font_path.exists():
        pdfmetrics.registerFont(TTFont("DejaVu", str(font_path)))
        font_name = "DejaVu"
    else:
        font_name = "Helvetica"

    doc = SimpleDocTemplate(
        str(path),
        pagesize=A4,
        leftMargin=15 * mm,
        rightMargin=15 * mm,
        topMargin=15 * mm,
        bottomMargin=15 * mm,
    )
    estilos = getSampleStyleSheet()
    estilos["Heading2"].fontName = font_name
    estilos["Title"].fontName = font_name
    estilos["Normal"].fontName = font_name

    # Armar la matriz de datos: primera fila = encabezados, siguientes = datos
    data = [list(columnas)] + [["" if v is None else str(v) for v in fila] for fila in filas]

    tabla = Table(data, repeatRows=1, hAlign="LEFT")
    tabla.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#DCE6F1")),
        ("FONTNAME", (0, 0), (-1, -1), font_name),
        ("FONTSIZE", (0, 0), (-1, -1), 8),
        ("GRID", (0, 0), (-1, -1), 0.25, colors.grey),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F5F7FA")]),
    ]))

    elementos = [
        Paragraph(institucion, estilos["Heading2"]),
        Paragraph(titulo, estilos["Title"]),
        Spacer(1, 6 * mm),
        tabla,
    ]

    if certificado:
        elementos.append(Spacer(1, 10 * mm))
        elementos.append(_build_verification_block(certificado, font_name))

    doc.build(elementos)
