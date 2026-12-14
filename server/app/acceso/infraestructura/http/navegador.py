"""Describe en pocas palabras el navegador de un ingreso, para la lista de dispositivos de «Mi
cuenta». Solo se guarda la descripción («Chrome en macOS»), nunca el agente de usuario completo.

El orden importa: Edge y Opera también dicen «Chrome», y Chrome también dice «Safari».
"""

NAVEGADORES = (
    ("Edg/", "Edge"),
    ("OPR/", "Opera"),
    ("SamsungBrowser/", "Samsung Internet"),
    ("Firefox/", "Firefox"),
    ("FxiOS/", "Firefox"),
    ("CriOS/", "Chrome"),
    ("Chrome/", "Chrome"),
    ("Safari/", "Safari"),
)
SISTEMAS = (
    ("iPhone", "iPhone"),
    ("iPad", "iPad"),
    ("Android", "Android"),
    ("Windows", "Windows"),
    ("Mac OS X", "macOS"),
    ("Macintosh", "macOS"),
    ("CrOS", "ChromeOS"),
    ("Linux", "Linux"),
)


def describir_navegador(agente: str | None) -> str | None:
    if not agente:
        return None
    navegador = next((nombre for marca, nombre in NAVEGADORES if marca in agente), None)
    sistema = next((nombre for marca, nombre in SISTEMAS if marca in agente), None)
    if navegador and sistema:
        return f"{navegador} en {sistema}"
    return navegador or sistema
