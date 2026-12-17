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

from app.reportes.dominio.modelos import (
    CuotaReporte,
    EstadoCuotaReporte,
    ReporteMes,
    frase_mora,
)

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
VERDE = HexColor("#286849")
AMBAR = HexColor("#885D16")
TONOS: dict[EstadoCuotaReporte, tuple[str, Color, Color]] = {
    EstadoCuotaReporte.PAGADA: ("Pagada", VERDE, HexColor("#E6F2EB")),
    EstadoCuotaReporte.POR_VERIFICAR: ("Por verificar", AMBAR, HexColor("#FFF3D8")),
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


def _dias(desde: date, hasta: date) -> int:
    return (hasta - desde).days


def situacion(cuota: CuotaReporte, hoy: date) -> str:
    """«Vencida hace 3 días», «Vence hoy», «Vence en 9 días»."""
    dias = _dias(hoy, cuota.vence_el)
    if dias == 0:
        return "Vence hoy"
    if dias == -1:
        return "Venció ayer"
    if dias < 0:
        return f"Vencida hace {-dias} días"
    return "Vence mañana" if dias == 1 else f"Vence en {dias} días"


def _suma(cuotas: list[CuotaReporte]) -> Decimal:
    return sum((c.importe for c in cuotas), Decimal("0"))


def _suma_con_mora(cuotas: list[CuotaReporte]) -> Decimal:
    """Lo pagado con su mora, o lo que se debe hoy con la mora que corre."""
    return sum((c.total for c in cuotas), Decimal("0"))


def _tasa(tasa: Decimal) -> str:
    return f"{tasa.normalize():f} %"


def _chico(texto: str, color: Color = SECUNDARIO) -> str:
    return f"<br/><font size=7 color='{color.hexval()}'>{texto}</font>"


def _mora_por_pagar(c: CuotaReporte) -> str:
    """La mora de una cuota sin pagar: la que corre hoy, con sus días y su tasa."""
    if not c.mora_diaria:
        return "No cobra" + (_chico(f"{c.dias_atraso} días tarde") if c.dias_atraso else "")
    if not c.mora_hoy:
        return "—" + _chico(f"{_tasa(c.mora_diaria)} diario")
    return soles(c.mora_hoy) + _chico(f"{c.dias_atraso} días × {_tasa(c.mora_diaria)}")


def _mora_pagada(c: CuotaReporte) -> str:
    """La mora que se pagó con la cuota y la que quedó pendiente."""
    if c.mora:
        texto = soles(c.mora)
        if c.mora_pendiente:
            texto += _chico(f"+ {soles(c.mora_pendiente)} pendiente", ERROR)
        return texto
    if c.mora_pendiente:
        return f"<font color='{ERROR.hexval()}'>{soles(c.mora_pendiente)}</font>" + _chico(
            "pendiente", ERROR
        )
    return "Sin mora" if c.dias_atraso and c.mora_diaria else "—"


def _porcentaje(parte: Decimal, total: Decimal) -> int:
    return round(parte / total * 100) if total else 0


class BarraMes(Flowable):
    """El dinero del mes en una barra: lo pagado, lo que espera verificación, lo vencido y lo que
    aún no vence. Debajo de cada parte, su nombre, su importe y cuántas cuotas son."""

    ALTO = 62.0

    def __init__(self, reporte: ReporteMes) -> None:
        super().__init__()
        cuotas = reporte.cuotas
        grupos = (
            ("Pagado", VERDE, [c for c in cuotas if c.estado is EstadoCuotaReporte.PAGADA]),
            (
                "Por verificar",
                AMBAR,
                [c for c in cuotas if c.estado is EstadoCuotaReporte.POR_VERIFICAR],
            ),
            ("Vencido", ERROR, [c for c in cuotas if c.estado is EstadoCuotaReporte.VENCIDA]),
            ("Aún no vence", ROSA, [c for c in cuotas if c.estado is EstadoCuotaReporte.PENDIENTE]),
        )
        self.total = reporte.resumen.total
        self.partes = [(nombre, color, _suma(lista), len(lista)) for nombre, color, lista in grupos]

    def wrap(self, *_: float) -> tuple[float, float]:
        return ANCHO_UTIL, self.ALTO

    def draw(self) -> None:
        lienzo = self.canv
        alto_barra = 14
        y = self.ALTO - alto_barra
        lienzo.setFillColor(FONDO)
        lienzo.roundRect(0, y, ANCHO_UTIL, alto_barra, 4, stroke=0, fill=1)
        x = 0.0
        visibles = [p for p in self.partes if p[2] > 0]
        for i, (_, color, importe, _) in enumerate(visibles):
            ancho = ANCHO_UTIL * float(importe / self.total) if self.total else 0
            lienzo.setFillColor(color)
            # Solo los extremos llevan esquinas redondeadas.
            radio = 4 if i in (0, len(visibles) - 1) else 0
            lienzo.roundRect(x, y, ancho, alto_barra, radio, stroke=0, fill=1)
            if 0 < i:
                lienzo.rect(x, y, min(4, ancho), alto_barra, stroke=0, fill=1)
            if i < len(visibles) - 1:
                lienzo.rect(x + max(ancho - 4, 0), y, min(4, ancho), alto_barra, stroke=0, fill=1)
            x += ancho
        columna = ANCHO_UTIL / 4
        for i, (nombre, color, importe, cantidad) in enumerate(self.partes):
            cx = i * columna
            lienzo.setFillColor(color)
            lienzo.circle(cx + 4, y - 14, 3.5, stroke=0, fill=1)
            lienzo.setFillColor(SECUNDARIO)
            lienzo.setFont(SEMI, 8)
            lienzo.drawString(cx + 12, y - 17, nombre)
            lienzo.setFillColor(ERROR if nombre == "Vencido" and importe else TINTA)
            lienzo.setFont(FUERTE, 13)
            lienzo.drawString(cx, y - 34, soles(importe))
            lienzo.setFillColor(SECUNDARIO)
            lienzo.setFont(NORMAL, 7.5)
            lienzo.drawString(cx, y - 45, f"{cantidad} cuota{'s' if cantidad != 1 else ''}")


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


def _encabezado_seccion(titulo: str, total: Decimal, color: Color = TINTA) -> Table:
    tabla = Table(
        [
            [
                Paragraph(
                    _escapar(titulo),
                    _estilo("seccion", fontName=FUERTE, fontSize=11.5, leading=14, textColor=color),
                ),
                Paragraph(
                    soles(total),
                    _estilo(
                        "seccion-total",
                        fontName=FUERTE,
                        fontSize=11.5,
                        leading=14,
                        alignment=TA_RIGHT,
                        textColor=color,
                    ),
                ),
            ]
        ],
        colWidths=[ANCHO_UTIL - 120, 120],
    )
    tabla.setStyle(
        TableStyle(
            [
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                ("LINEBELOW", (0, 0), (-1, 0), 1, color),
            ]
        )
    )
    # El título nunca queda solo al pie de una página: viaja con el comienzo de su tabla.
    tabla.keepWithNext = True
    return tabla


def _concepto(c: CuotaReporte) -> list[Paragraph]:
    detalle = c.categoria or "Sin categoría"
    if c.cuotas > 1:
        detalle += f", cuota {c.cuota} de {c.cuotas}"
    return [
        Paragraph(_escapar(c.concepto), _estilo("concepto", fontName=SEMI)),
        Paragraph(
            _escapar(detalle), _estilo("detalle", fontSize=7, leading=9, textColor=SECUNDARIO)
        ),
    ]


def _tabla(filas: list[list[Any]], anchos: list[float]) -> Table:
    tabla = Table(filas, colWidths=anchos, repeatRows=1)
    estilo: list[tuple[Any, ...]] = [
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 8),
        ("RIGHTPADDING", (-1, 0), (-1, -1), 0),
    ]
    for i in range(1, len(filas)):
        estilo.append(("LINEBELOW", (0, i), (-1, i), 0.4, BORDE))
    tabla.setStyle(TableStyle(estilo))
    return tabla


def _cabecera(*titulos: str, derecha: tuple[int, ...] = ()) -> list[Paragraph]:
    return [
        Paragraph(
            t,
            _estilo(
                f"cab-{i}",
                fontName=SEMI,
                fontSize=7.5,
                textColor=SECUNDARIO,
                alignment=TA_RIGHT if i in derecha else 0,
            ),
        )
        for i, t in enumerate(titulos)
    ]


def _por_pagar(cuotas: list[CuotaReporte], hoy: date) -> Table:
    """Lo que falta pagar: cuándo vencía o vence, qué es, en qué situación está, la cuota sin
    mora, la mora que corre hoy y lo que se debe hoy."""
    derecha = _estilo("importe", fontName=FUERTE, alignment=TA_RIGHT)
    cifra = _estilo("cifra", alignment=TA_RIGHT)
    filas: list[list[Any]] = [
        _cabecera(
            "Vence", "Concepto", "Situación", "Original", "Mora", "Total hoy", derecha=(3, 4, 5)
        )
    ]
    for c in cuotas:
        vencida = c.vence_el < hoy
        filas.append(
            [
                Paragraph(fecha_corta(c.vence_el), _estilo("vence")),
                _concepto(c),
                Paragraph(
                    situacion(c, hoy),
                    _estilo("situacion", fontName=SEMI, textColor=ERROR if vencida else TINTA),
                ),
                Paragraph(soles(c.importe), cifra),
                Paragraph(_mora_por_pagar(c), cifra),
                Paragraph(soles(c.total), derecha),
            ]
        )
    return _tabla(filas, [60, ANCHO_UTIL - 60 - 80 - 60 - 74 - 64, 80, 60, 74, 64])


def _pagadas(reporte: ReporteMes) -> Table:
    """Lo que se pagó: cuándo y quién, y si el gerente ya lo verificó."""
    derecha = _estilo("importe", fontName=FUERTE, alignment=TA_RIGHT)
    cifra = _estilo("cifra", alignment=TA_RIGHT)
    filas: list[list[Any]] = [
        _cabecera(
            "Vence",
            "Concepto",
            "Pagado el",
            "Estado",
            "Original",
            "Mora",
            "Pagado",
            derecha=(4, 5, 6),
        )
    ]
    for c in reporte.cuotas:
        if not c.estado.pagada:
            continue
        quien = reporte.nombres.get(c.pagado_por) if c.pagado_por else None
        pago = fecha_corta(c.pagado_el) if c.pagado_el else "—"
        if quien:
            pago += f"<br/><font size=7 color='{SECUNDARIO.hexval()}'>por {_escapar(quien)}</font>"
        if c.dias_atraso:
            pago += _chico(f"{c.dias_atraso} {'día' if c.dias_atraso == 1 else 'días'} tarde")
        filas.append(
            [
                Paragraph(fecha_corta(c.vence_el), _estilo("vence")),
                _concepto(c),
                Paragraph(pago, _estilo("pago")),
                Pastilla(c.estado),
                Paragraph(soles(c.importe), cifra),
                Paragraph(_mora_pagada(c), cifra),
                Paragraph(soles(c.total), derecha),
            ]
        )
    return _tabla(filas, [60, ANCHO_UTIL - 60 - 72 - 60 - 56 - 64 - 62, 72, 60, 56, 64, 62])


class BarraCategoria(Flowable):
    """Cuánto pesa una categoría en el mes y qué parte de ella está pagada."""

    def __init__(self, total: Decimal, pagado: Decimal, mayor: Decimal, ancho: float) -> None:
        super().__init__()
        self.total, self.pagado, self.mayor, self.ancho = total, pagado, mayor, ancho

    def wrap(self, *_: float) -> tuple[float, float]:
        return self.ancho, 8

    def draw(self) -> None:
        lienzo = self.canv
        largo = self.ancho * float(self.total / self.mayor) if self.mayor else 0
        lienzo.setFillColor(ROSA)
        lienzo.roundRect(0, 0, max(largo, 3), 8, 3, stroke=0, fill=1)
        if self.pagado:
            lienzo.setFillColor(VERDE)
            pagado = largo * float(self.pagado / self.total)
            lienzo.roundRect(0, 0, max(pagado, 3), 8, 3, stroke=0, fill=1)


def _desglose(
    columna: str,
    grupos: list[tuple[str, Decimal, Decimal]],
    moras: list[tuple[Decimal, Decimal]] | None = None,
) -> Table:
    """Una fila por grupo (nombre, total y pagado), ya en orden, con su barra de avance. Con
    `moras` (pagada y por pagar de cada grupo), una columna más con la mora."""
    mayor = max((total for _, total, _ in grupos), default=Decimal("0"))
    ancho_nombre = 150
    ancho_mora = 70 if moras else 0
    ancho_barra = ANCHO_UTIL - ancho_nombre - 60 - ancho_mora - 80
    derecha = _estilo("importe", fontName=FUERTE, alignment=TA_RIGHT)
    cifra = _estilo("cifra", alignment=TA_RIGHT)
    titulos = [columna, "Avance", "Pagado", *(["Mora"] if moras else []), "Total sin mora"]
    filas: list[list[Any]] = [_cabecera(*titulos, derecha=tuple(range(2, len(titulos))))]
    for i, (nombre, total, pagado) in enumerate(grupos):
        fila: list[Any] = [
            Paragraph(_escapar(nombre), _estilo("grupo", fontName=SEMI)),
            BarraCategoria(total, pagado, mayor, ancho_barra - 8),
            Paragraph(
                f"{_porcentaje(pagado, total)}%",
                _estilo("pct", alignment=TA_RIGHT, textColor=SECUNDARIO),
            ),
        ]
        if moras:
            pagada, por_pagar = moras[i]
            texto = soles(pagada + por_pagar) if pagada or por_pagar else "—"
            if por_pagar:
                texto += _chico(f"{soles(por_pagar)} por pagar", ERROR)
            fila.append(Paragraph(texto, cifra))
        fila.append(Paragraph(soles(total), derecha))
        filas.append(fila)
    anchos = [ancho_nombre, ancho_barra, 60, *([ancho_mora] if moras else []), 80]
    return _tabla(filas, anchos)


def _categorias(reporte: ReporteMes) -> Table:
    grupos: dict[str, list[CuotaReporte]] = {}
    for c in reporte.cuotas:
        grupos.setdefault(c.categoria or "Sin categoría", []).append(c)
    orden = sorted(grupos.items(), key=lambda g: _suma(g[1]), reverse=True)
    return _desglose(
        "Categoría",
        [
            (nombre, _suma(lista), _suma([c for c in lista if c.estado.pagada]))
            for nombre, lista in orden
        ],
    )


def _entidades(reporte: ReporteMes) -> Table:
    return _desglose(
        "Entidad",
        [
            (e.entidad.nombre if e.entidad else "Otras entidades", e.total, e.pagado)
            for e in reporte.entidades
        ],
        [(e.mora, e.mora_pendiente + e.mora_hoy) for e in reporte.entidades],
    )


def _frase(reporte: ReporteMes) -> Paragraph:
    """El mes en una frase: cuánto vencía, cuánto se pagó, cuánto falta y qué está vencido."""
    r = reporte.resumen
    mes = MESES[r.mes.month - 1]

    def fuerte(texto: str) -> str:
        # Sin espacio partible: «S/» y la cifra van siempre en la misma línea.
        return f"<font name='{FUERTE}'>{texto.replace(' ', '&nbsp;')}</font>"

    if not r.cuotas:
        texto = f"En {mes} no vence ninguna cuota."
    else:
        texto = (
            f"En {mes} vencen {fuerte(soles(r.total))} en {r.cuotas} cuota"
            f"{'s' if r.cuotas != 1 else ''}. Se pagó {fuerte(soles(r.pagado))}, el"
            f" {_porcentaje(r.pagado, r.total)}%"
        )
        por_verificar = _suma(
            [c for c in reporte.cuotas if c.estado is EstadoCuotaReporte.POR_VERIFICAR]
        )
        texto += (
            f"; de eso, {fuerte(soles(por_verificar))} espera la verificación del gerente."
            if por_verificar
            else "."
        )
        if r.por_pagar:
            texto += f" Falta pagar {fuerte(soles(r.por_pagar))}"
            texto += (
                f", de lo que <font name='{FUERTE}' color='{ERROR.hexval()}'>"
                f"{soles(r.vencido).replace(' ', '&nbsp;')}</font> ya está vencido."
                if r.vencido
                else "."
            )
        else:
            texto += " No falta pagar nada."
    if reporte.atrasadas:
        texto += (
            f" Además siguen sin pagarse {fuerte(soles(_suma(reporte.atrasadas)))} de meses"
            " anteriores."
        )
    texto += frase_mora(r, fuerte)
    return Paragraph(texto, _estilo("frase", fontSize=13, leading=19))


def _comparacion(reporte: ReporteMes) -> Paragraph | None:
    anterior = reporte.anterior
    if not anterior or not anterior.total:
        return None
    mes = MESES[anterior.mes.month - 1]
    actual = reporte.resumen.total
    cambio = _porcentaje(actual - anterior.total, anterior.total)
    variacion = (
        f"{cambio}% más que"
        if cambio > 0
        else f"{-cambio}% menos que"
        if cambio < 0
        else "igual que"
    )
    return Paragraph(
        f"Comparado con {mes}: este mes vence {variacion} el anterior"
        f" ({soles(anterior.total)}). En {mes} se pagó el"
        f" {_porcentaje(anterior.pagado, anterior.total)}% de lo que vencía.",
        _estilo("comparacion", fontSize=8.5, leading=12, textColor=SECUNDARIO),
    )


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

    nota = _estilo("nota", fontSize=7.5, leading=10, textColor=SECUNDARIO)
    hoy = reporte.hoy
    historia: list[Flowable] = [_frase(reporte), Spacer(1, 14), BarraMes(reporte)]
    comparacion = _comparacion(reporte)
    if comparacion:
        historia += [Spacer(1, 8), comparacion]
    falta = [c for c in reporte.cuotas if not c.estado.pagada]
    falta.sort(key=lambda c: (c.vence_el >= hoy, c.vence_el))
    if falta:
        historia += [
            Spacer(1, 18),
            _encabezado_seccion("Qué falta pagar hoy", _suma_con_mora(falta)),
            _por_pagar(falta, hoy),
        ]
    if reporte.atrasadas:
        historia += [
            Spacer(1, 18),
            _encabezado_seccion(
                "Sigue sin pagarse de meses anteriores", _suma_con_mora(reporte.atrasadas), ERROR
            ),
            _por_pagar(reporte.atrasadas, hoy),
        ]
    pagadas = [c for c in reporte.cuotas if c.estado.pagada]
    if pagadas:
        historia += [
            Spacer(1, 18),
            _encabezado_seccion("Qué se pagó", _suma_con_mora(pagadas), VERDE),
            _pagadas(reporte),
        ]
    # Cada desglose solo dice algo cuando hay más de un grupo, o una entidad conocida.
    entidades = reporte.entidades
    if len(entidades) > 1 or (entidades and entidades[0].entidad):
        historia += [
            Spacer(1, 18),
            _encabezado_seccion("A quién se paga", reporte.resumen.total),
            _entidades(reporte),
        ]
    if len({c.categoria for c in reporte.cuotas}) > 1:
        historia += [
            Spacer(1, 18),
            _encabezado_seccion("Por categoría", reporte.resumen.total),
            _categorias(reporte),
        ]
    historia += [
        Spacer(1, 14),
        Paragraph(
            "Cada cuota cuenta en el mes en que vence. «Pagada»: su pago está confirmado."
            " «Por verificar»: su pago espera la verificación del gerente. «Vencida»: falta"
            " pagarla y su fecha ya pasó. «Original»: la cuota sin mora. «Mora»: la que se pagó"
            " con la cuota y la que quedó pendiente o, sin pagar, la que corre hoy. «Total hoy» y"
            " «Pagado» la incluyen. Importes en soles, sin comisiones.",
            nota,
        ),
    ]
    documento.build(
        historia,
        onFirstPage=encabezado,
        onLaterPages=encabezado,
        canvasmaker=lambda *a, **k: _LienzoNumerado(*a, mes=mes, **k),
    )
    return salida.getvalue()


def nombre_archivo(mes: date) -> str:
    return f"deconsta-reporte-{mes:%Y-%m}.pdf"
