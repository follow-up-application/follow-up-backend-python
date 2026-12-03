"""
Paleta visual oficial de FollowUp (Estilo A - Clasico con linea violeta),
adaptada para documentos institucionales sobre hoja A4 blanca imprimible.
"""

from reportlab.lib import colors

# Colores hexadecimales base (tomados del design system del frontend)
HEX_PRIMARY = "#6750a4"
HEX_PRIMARY_DARK = "#4f378b"
HEX_TITLE_DARK = "#1e1233"
HEX_PRIMARY_LIGHT = "#e8ddff"
HEX_SECONDARY = "#625b71"
HEX_NEUTRAL = "#1c1b1f"
HEX_SURFACE = "#f4f3f7"
HEX_BORDER = "#cac4d0"
HEX_OUTLINE = "#79747e"
HEX_WHITE = "#ffffff"

# Colores semanticos para estados academicos
HEX_SUCCESS = "#137333"
HEX_WARNING = "#b26a00"
HEX_ERROR = "#b3261e"

# Instancias ReportLab listas para usar
PRIMARY = colors.HexColor(HEX_PRIMARY)
PRIMARY_DARK = colors.HexColor(HEX_PRIMARY_DARK)
TITLE_DARK = colors.HexColor(HEX_TITLE_DARK)
PRIMARY_LIGHT = colors.HexColor(HEX_PRIMARY_LIGHT)
SECONDARY = colors.HexColor(HEX_SECONDARY)
NEUTRAL = colors.HexColor(HEX_NEUTRAL)
SURFACE = colors.HexColor(HEX_SURFACE)
BORDER = colors.HexColor(HEX_BORDER)
OUTLINE = colors.HexColor(HEX_OUTLINE)
WHITE = colors.HexColor(HEX_WHITE)

SUCCESS = colors.HexColor(HEX_SUCCESS)
WARNING = colors.HexColor(HEX_WARNING)
ERROR = colors.HexColor(HEX_ERROR)

_STATUS_COLORS = {
    "presente": HEX_SUCCESS,
    "promocionado": HEX_SUCCESS,
    "confirmada": HEX_SUCCESS,
    "activa": HEX_SUCCESS,
    "vigente": HEX_SUCCESS,
    "regular": HEX_PRIMARY_DARK,
    "justificada": HEX_WARNING,
    "pendiente": HEX_WARNING,
    "ausente": HEX_ERROR,
    "libre": HEX_ERROR,
    "anulado": HEX_ERROR,
    "baja": HEX_ERROR,
}


def status_color_hex(valor: object) -> str | None:
    """
    Devuelve el color hexadecimal semantico si el texto corresponde a un estado academico conocido.
    """
    if valor is None:
        return None
    clave = str(valor).strip().lower()
    return _STATUS_COLORS.get(clave)
