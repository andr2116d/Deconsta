"""El reporte mensual en PDF, con la identidad de Deconsta: Manrope, ciruela y los tonos de estado
de la aplicación. A4 vertical, para el control del gerente y para su contador."""

import io
from datetime import date, datetime
from decimal import Decimal
from functools import cache
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from reportlab.lib.colors import Color, HexColor
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import (
    Flowable,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from app.reportes.dominio.modelos import EstadoCuotaReporte, ReporteMes

FUENTES = Path(__file__).parent / "fuentes"
NORMAL, SEMI, FUERTE = "Manrope", "Manrope-SemiBold", "Manrope-ExtraBold"

# Tokens de client/src/assets/main.css.
CIRUELA = HexColor("#6B304F")
ROSA = HexColor("#F1DDE7")
ROSA_SUAVE = HexColor("#FBF4F8")
FONDO = HexColor("#F7F5F7")
TINTA = HexColor("#302330")
SECUNDARIO = HexColor("#736773")
BORDE = HexColor("#E4DCE3")
ERROR = HexColor("#A33B40")
ERROR_FONDO = HexColor("#FCECEE")
TONOS: dict[EstadoCuotaReporte, tuple[str, Color, Color]] = {
    EstadoCuotaReporte.PAGADA: ("Pagada", HexColor("#286849"), HexColor("#E6F2EB")),
    EstadoCuotaReporte.POR_VERIFICAR: ("Por verificar", HexColor("#885D16"), HexColor("#FFF3D8")),
    EstadoCuotaReporte.PENDIENTE: ("Pendiente", CIRUELA, ROSA),
    EstadoCuotaReporte.VENCIDA: ("Vencida", ERROR, ERROR_FONDO),
}

MARGEN = 16 * mm
ANCHO_UTIL = A4[0] - 2 * MARGEN
MESES = (
    "enero febrero marzo abril mayo junio julio agosto setiembre octubre noviembre diciembre"
).split()


@cache
def registrar_fuentes() -> None:
    for nombre, archivo in (
        (NORMAL, "Manrope-Regular.ttf"),
        (SEMI, "Manrope-SemiBold.ttf"),
        (FUERTE, "Manrope-ExtraBold.ttf"),
    ):
        pdfmetrics.registerFont(TTFont(nombre, str(FUENTES / archivo)))


def soles(importe: Decimal) -> str:
    """«S/ 2,900.50», como en la aplicación."""
    return f"S/ {importe:,.2f}"


def nombre_mes(mes: date) -> str:
    return f"{MESES[mes.month - 1]} {mes.year}"


def fecha_corta(dia: date) -> str:
    return f"{dia.day:02d}/{dia.month:02d}/{dia.year}"


def _estilo(nombre: str, **opciones: Any) -> ParagraphStyle:
    base: dict[str, Any] = {"fontName": NORMAL, "fontSize": 8.5, "leading": 11, "textColor": TINTA}
    return ParagraphStyle(nombre, **(base | opciones))


def _escapar(texto: str) -> str:
    return texto.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


class Pastilla(Flowable):
    """El estado de la cuota como en la aplicación: texto en su tono sobre su fondo suave."""

    def __init__(self, estado: EstadoCuotaReporte) -> None:
        super().__init__()
        self.texto, self.tinta, self.fondo = TONOS[estado]
        self.ancho = pdfmetrics.stringWidth(self.texto, SEMI, 7.5) + 12
        self.alto = 13.0

    def wrap(self, *_: float) -> tuple[float, float]:
        return self.ancho, self.alto

    def draw(self) -> None:
        lienzo = self.canv
        lienzo.setFillColor(self.fondo)
        lienzo.roundRect(0, 0, self.ancho, self.alto, self.alto / 2, stroke=0, fill=1)
        lienzo.setFillColor(self.tinta)
        lienzo.setFont(SEMI, 7.5)
        lienzo.drawCentredString(self.ancho / 2, 4, self.texto)


class Cifras(Flowable):
    """Las cuatro cifras del mes en tarjetas y la barra de lo pagado sobre el total."""

    ALTO_TARJETA = 58.0

    def __init__(self, reporte: ReporteMes) -> None:
        super().__init__()
        r = reporte.resumen
        self.tarjetas = [
            ("Total del mes", soles(r.total), f"{r.cuotas} cuota{'s' if r.cuotas != 1 else ''}"),
            ("Pagado", soles(r.pagado), f"{r.cuotas_pagadas} de {r.cuotas} cuotas"),
            ("Por pagar", soles(r.por_pagar), f"{r.cuotas - r.cuotas_pagadas} cuotas"),
            ("Vencido", soles(r.vencido), "sin pagar y con la fecha pasada"),
        ]
        self.avance = float(r.pagado / r.total) if r.total else 0.0
        self.hay_vencido = r.vencido > 0

    def wrap(self, *_: float) -> tuple[float, float]:
        return ANCHO_UTIL, self.ALTO_TARJETA + 30

    def draw(self) -> None:
        lienzo = self.canv
        separacion = 8
        ancho = (ANCHO_UTIL - 3 * separacion) / 4
        base = 30
        for i, (etiqueta, valor, detalle) in enumerate(self.tarjetas):
            x = i * (ancho + separacion)
            destacada = i == 0
            alerta = i == 3 and self.hay_vencido
            relleno = ERROR_FONDO if alerta else ROSA_SUAVE if i == 1 else FONDO
            lienzo.setFillColor(CIRUELA if destacada else relleno)
            lienzo.setStrokeColor(CIRUELA if destacada else ERROR if alerta else BORDE)
            lienzo.setLineWidth(0.6)
            lienzo.roundRect(x, base, ancho, self.ALTO_TARJETA, 9, stroke=1, fill=1)
            claro = HexColor("#FFFFFF") if destacada else None
            lienzo.setFillColor(claro or SECUNDARIO)
            lienzo.setFont(SEMI, 7.5)
            lienzo.drawString(x + 10, base + self.ALTO_TARJETA - 15, etiqueta.upper())
            lienzo.setFillColor(claro or (ERROR if alerta else TINTA))
            lienzo.setFont(FUERTE, 14.5)
            lienzo.drawString(x + 10, base + 22, valor)
            lienzo.setFillColor(ROSA if destacada else SECUNDARIO)
            lienzo.setFont(NORMAL, 7)
            lienzo.drawString(x + 10, base + 10, detalle)
        # Barra de avance: cuánto del total ya se pagó.
        lienzo.setFillColor(FONDO)
        lienzo.roundRect(0, 10, ANCHO_UTIL, 6, 3, stroke=0, fill=1)
        if self.avance:
            lienzo.setFillColor(HexColor("#286849"))
            lienzo.roundRect(0, 10, max(6, ANCHO_UTIL * self.avance), 6, 3, stroke=0, fill=1)
        lienzo.setFillColor(SECUNDARIO)
        lienzo.setFont(SEMI, 7.5)
        lienzo.drawRightString(ANCHO_UTIL, 0, f"{self.avance:.0%} del mes pagado")


def _marca(lienzo: Canvas, x: float, y: float, escala: float = 1.0) -> None:
    """Dos trazos inclinados de distinto largo: una obligación y su comprobación."""
    lienzo.saveState()
    lienzo.translate(x, y)
    lienzo.rotate(25)
    lienzo.setFillColor(CIRUELA)
    ancho = 3.6 * escala
    lienzo.roundRect(0, -15 * escala, ancho, 15 * escala, ancho / 2, stroke=0, fill=1)
    lienzo.setFillAlpha(0.6)
    lienzo.roundRect(
        ancho + 2.2 * escala, -15 * escala, ancho, 9.4 * escala, ancho / 2, stroke=0, fill=1
    )
    lienzo.restoreState()


def _filas(reporte: ReporteMes) -> list[list[Any]]:
    concepto = _estilo("concepto", fontName=SEMI)
    detalle = _estilo("detalle", fontSize=7, leading=9, textColor=SECUNDARIO)
    derecha = _estilo("importe", fontName=SEMI, alignment=TA_RIGHT)
    filas: list[list[Any]] = []
    for c in reporte.cuotas:
        pago = "—"
        if c.pagado_el:
            quien = reporte.nombres.get(c.pagado_por) if c.pagado_por else None
            pago = fecha_corta(c.pagado_el) + (f"<br/>{_escapar(quien)}" if quien else "")
        filas.append(
            [
                Paragraph(fecha_corta(c.vence_el), _estilo("vence")),
                [
                    Paragraph(_escapar(c.concepto), concepto),
                    Paragraph(_escapar(c.categoria or "Otros"), detalle),
                ],
                Paragraph(f"{c.cuota} de {c.cuotas}", _estilo("cuota", textColor=SECUNDARIO)),
                Paragraph(soles(c.importe), derecha),
                Pastilla(c.estado),
                Paragraph(pago, detalle),
            ]
        )
    return filas


def _tabla(reporte: ReporteMes) -> Table:
    titulo = _estilo("cabecera", fontName=SEMI, fontSize=7, textColor=SECUNDARIO)
    cabecera = [
        Paragraph(t.upper(), titulo)
        for t in ("Vence", "Concepto", "Cuota", "Importe", "Estado", "Pagado el / por")
    ]
    cabecera[3] = Paragraph(
        "IMPORTE",
        _estilo("c-importe", fontName=SEMI, fontSize=7, textColor=SECUNDARIO, alignment=TA_RIGHT),
    )
    filas = _filas(reporte)
    total = reporte.resumen.total
    pie = [
        "",
        Paragraph("Total del mes", _estilo("pie", fontName=FUERTE)),
        "",
        Paragraph(soles(total), _estilo("pie-importe", fontName=FUERTE, alignment=TA_RIGHT)),
        "",
        "",
    ]
    anchos = [60, ANCHO_UTIL - 60 - 46 - 74 - 70 - 92, 46, 74, 70, 92]
    tabla = Table([cabecera, *filas, pie], colWidths=anchos, repeatRows=1)
    estilo = [
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("BACKGROUND", (0, 0), (-1, 0), FONDO),
        ("LINEBELOW", (0, 0), (-1, 0), 0.6, BORDE),
        ("LINEABOVE", (0, -1), (-1, -1), 1, CIRUELA),
        ("BACKGROUND", (0, -1), (-1, -1), ROSA_SUAVE),
    ]
    for i in range(1, len(filas) + 1):
        estilo.append(("LINEBELOW", (0, i), (-1, i), 0.4, BORDE))
    tabla.setStyle(TableStyle(estilo))
    return tabla


class _LienzoNumerado(Canvas):
    """Pie con «Página x de y»: el total se conoce al terminar, así que se dibuja al guardar."""

    def __init__(self, *args: Any, mes: str = "", **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._paginas: list[dict[str, Any]] = []
        self._mes = mes

    def showPage(self) -> None:  # noqa: N802 (nombre de reportlab)
        self._paginas.append(dict(self.__dict__))
        self._startPage()

    def save(self) -> None:
        total = len(self._paginas)
        for pagina in self._paginas:
            self.__dict__.update(pagina)
            self._pie(total)
            super().showPage()
        super().save()

    def _pie(self, total: int) -> None:
        self.setStrokeColor(BORDE)
        self.setLineWidth(0.6)
        self.line(MARGEN, 12 * mm, A4[0] - MARGEN, 12 * mm)
        self.setFont(NORMAL, 7)
        self.setFillColor(SECUNDARIO)
        self.drawString(MARGEN, 8 * mm, f"Deconsta · Reporte mensual de {self._mes}")
        self.drawRightString(A4[0] - MARGEN, 8 * mm, f"Página {self._pageNumber} de {total}")


def pdf_del_reporte(reporte: ReporteMes, generado: datetime, zona: ZoneInfo) -> bytes:
    """El PDF del reporte de un mes: cifras, avance y el detalle de cada cuota."""
    registrar_fuentes()
    mes = nombre_mes(reporte.resumen.mes)
    salida = io.BytesIO()
    documento = SimpleDocTemplate(
        salida,
        pagesize=A4,
        # El marco de platypus agrega 6 pt de relleno: así el contenido se alinea con la cabecera.
        leftMargin=MARGEN - 6,
        rightMargin=MARGEN - 6,
        topMargin=44 * mm,
        bottomMargin=20 * mm,
        title=f"Reporte mensual de {mes}",
        author="Deconsta",
        subject=f"Cuotas que vencen en {mes}",
        creator="Deconsta",
    )
    local = generado.astimezone(zona)
    generado_texto = (
        f"Generado el {local.day} de {MESES[local.month - 1]} de {local.year}, {local:%H:%M}"
    )

    def encabezado(lienzo: Canvas, _: Any) -> None:
        alto = A4[1]
        # Franja de marca arriba, como la cabecera de la aplicación.
        lienzo.setFillColor(CIRUELA)
        lienzo.rect(0, alto - 5, A4[0], 5, stroke=0, fill=1)
        _marca(lienzo, MARGEN + 4, alto - 17 * mm, 1.1)
        lienzo.setFillColor(CIRUELA)
        lienzo.setFont(FUERTE, 17)
        lienzo.drawString(MARGEN + 21, alto - 22.5 * mm, "Deconsta")
        lienzo.setFont(SEMI, 7.5)
        lienzo.setFillColor(SECUNDARIO)
        lienzo.drawRightString(A4[0] - MARGEN, alto - 15.5 * mm, "REPORTE MENSUAL")
        lienzo.setFont(FUERTE, 20)
        lienzo.setFillColor(TINTA)
        lienzo.drawRightString(A4[0] - MARGEN, alto - 23 * mm, mes.capitalize())
        lienzo.setFont(NORMAL, 8)
        lienzo.setFillColor(SECUNDARIO)
        lienzo.drawString(MARGEN, alto - 31 * mm, f"Espacio de {reporte.gerente}")
        lienzo.drawRightString(A4[0] - MARGEN, alto - 31 * mm, generado_texto)
        lienzo.setStrokeColor(BORDE)
        lienzo.setLineWidth(0.6)
        lienzo.line(MARGEN, alto - 35 * mm, A4[0] - MARGEN, alto - 35 * mm)

    titulo = _estilo("titulo", fontName=FUERTE, fontSize=12, leading=15, spaceAfter=8)
    nota = _estilo("nota", fontSize=7.5, leading=10, textColor=SECUNDARIO)
    historia: list[Flowable] = [Cifras(reporte), Spacer(1, 16)]
    if reporte.cuotas:
        historia += [
            Paragraph("Cuotas del mes", titulo),
            _tabla(reporte),
            Spacer(1, 10),
            Paragraph(
                "Cada cuota cuenta en el mes en que vence. «Pagada»: su pago está confirmado."
                " «Por verificar»: su pago espera la verificación del gerente. «Vencida»: falta"
                " pagarla y su fecha ya pasó. Importes en soles; no incluyen moras ni comisiones.",
                nota,
            ),
        ]
    else:
        historia.append(
            Paragraph(
                f"No hay cuotas registradas que venzan en {mes}.",
                _estilo("vacio", fontName=SEMI, fontSize=10, textColor=SECUNDARIO),
            )
        )
    documento.build(
        historia,
        onFirstPage=encabezado,
        onLaterPages=encabezado,
        canvasmaker=lambda *a, **k: _LienzoNumerado(*a, mes=mes, **k),
    )
    return salida.getvalue()


def nombre_archivo(mes: date) -> str:
    return f"deconsta-reporte-{mes:%Y-%m}.pdf"
