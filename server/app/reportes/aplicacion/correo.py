"""Enviar el reporte de un mes por correo, con su PDF adjunto: a quien lo envía (el gerente o una
asistente, desde su jornada) y, si lo pide, a otras personas (su contador, por ejemplo). Va a lo
más a MAXIMO_DESTINATARIOS direcciones y con un límite de envíos por hora, para que nadie lo use
como envío masivo."""

from collections.abc import Callable
from decimal import Decimal
from html import escape

from email_validator import EmailNotValidError, validate_email

from app.acceso.aplicacion.autenticar import SesionActiva
from app.acceso.aplicacion.limites import exigir_cupo
from app.acceso.dominio.puertos import LimitadorSolicitudes, Limite
from app.correo.modelos import Adjunto, Correo, CorreoNoConfigurado, EnviadorCorreo, FalloAlEnviar
from app.reportes.aplicacion.reportes import ConsultarReporteMes
from app.reportes.dominio.errores import CorreoNoDisponible, DestinatariosInvalidos
from app.reportes.dominio.modelos import EstadoCuotaReporte, ReporteMes, frase_mora
from app.reportes.dominio.puertos import UnidadReportes

MAXIMO_DESTINATARIOS = 5
LARGO_MENSAJE = 500
MESES = (
    "enero febrero marzo abril mayo junio julio agosto setiembre octubre noviembre diciembre"
).split()


def soles(importe: Decimal) -> str:
    return f"S/ {importe:,.2f}"


def frase(reporte: ReporteMes) -> str:
    """El mes en una frase, la misma que abre el PDF."""
    r = reporte.resumen
    mes = MESES[r.mes.month - 1]
    if not r.cuotas:
        texto = f"En {mes} no vence ninguna cuota."
    else:
        porcentaje = round(r.pagado / r.total * 100) if r.total else 0
        texto = (
            f"En {mes} vencen {soles(r.total)} en {r.cuotas} cuota{'s' if r.cuotas != 1 else ''}."
            f" Se pagó {soles(r.pagado)}, el {porcentaje}%"
        )
        por_verificar = sum(
            (c.importe for c in reporte.cuotas if c.estado is EstadoCuotaReporte.POR_VERIFICAR),
            Decimal("0"),
        )
        texto += (
            f"; de eso, {soles(por_verificar)} espera la verificación del gerente."
            if por_verificar
            else "."
        )
        if r.por_pagar:
            texto += f" Falta pagar {soles(r.por_pagar)}"
            texto += f", de lo que {soles(r.vencido)} ya está vencido." if r.vencido else "."
        else:
            texto += " No falta pagar nada."
    if reporte.atrasadas:
        atrasado = sum((c.importe for c in reporte.atrasadas), Decimal("0"))
        texto += f" Además siguen sin pagarse {soles(atrasado)} de meses anteriores."
    return texto + frase_mora(r)


def _html(titulo: str, resumen: str, nota: str | None, quien: str) -> str:
    nota_html = (
        '<p style="margin:0 0 16px;padding:12px 14px;background:#F7F5F7;border-radius:10px;'
        f'color:#302330">«{escape(nota)}»<br><span style="color:#736773;font-size:12px">'
        f"{escape(quien)}</span></p>"
        if nota
        else ""
    )
    return f"""<!doctype html>
<html lang="es"><body style="margin:0;padding:24px;background:#F7F5F7;font-family:Manrope,
Segoe UI,Helvetica,Arial,sans-serif;color:#302330">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="max-width:560px;
margin:0 auto;background:#FFFFFF;border:1px solid #E4DCE3;border-radius:16px">
<tr><td style="height:5px;background:#6B304F;border-radius:16px 16px 0 0"></td></tr>
<tr><td style="padding:24px 28px">
<p style="margin:0 0 4px;color:#6B304F;font-weight:800;font-size:18px">Deconsta</p>
<h1 style="margin:0 0 16px;font-size:22px;line-height:1.25">{escape(titulo)}</h1>
<p style="margin:0 0 16px;font-size:15px;line-height:1.6">{escape(resumen)}</p>
{nota_html}
<p style="margin:0;color:#736773;font-size:13px;line-height:1.6">El detalle de cada cuota va en
el PDF adjunto.</p>
</td></tr></table>
<p style="max-width:560px;margin:12px auto 0;color:#736773;font-size:11px;text-align:center">
Te llega porque {escape(quien)} te lo envió desde Deconsta.</p>
</body></html>"""


class EnviarReporteMes:
    def __init__(
        self,
        consultar: ConsultarReporteMes,
        unidad: Callable[[], UnidadReportes],
        enviador: EnviadorCorreo,
        limitador: LimitadorSolicitudes,
        limite: Limite,
        pdf: Callable[[ReporteMes], bytes],
        nombre_archivo: Callable[[ReporteMes], str],
    ) -> None:
        self._consultar = consultar
        self._unidad = unidad
        self._enviador = enviador
        self._limitador = limitador
        self._limite = limite
        self._pdf = pdf
        self._nombre_archivo = nombre_archivo

    def ejecutar(
        self, sesion: SesionActiva, texto_mes: str, para: list[str], nota: str | None
    ) -> list[str]:
        """Envía el reporte del espacio y devuelve a quiénes. Sin direcciones, va al correo de
        quien lo envía."""
        with self._unidad() as uow:
            ficha = uow.cuentas.ficha(sesion.usuario.id)
        propio = ficha.datos.correo if ficha else None
        quien = f"{ficha.datos.nombres} {ficha.datos.apellidos}" if ficha else "Tu gerente"
        destinatarios = self._destinatarios(para or ([propio] if propio else []))
        nota = (nota or "").strip() or None
        if nota and len(nota) > LARGO_MENSAJE:
            raise DestinatariosInvalidos(
                campos={"mensaje": f"Usa como máximo {LARGO_MENSAJE} caracteres."}
            )
        reporte = self._consultar.ejecutar(sesion, texto_mes)
        exigir_cupo(self._limitador, (self._limite, str(sesion.usuario.id)))
        mes = f"{MESES[reporte.resumen.mes.month - 1]} de {reporte.resumen.mes.year}"
        titulo = f"Reporte de {mes}"
        resumen = frase(reporte)
        texto = f"{titulo}\n\n{resumen}\n\n"
        if nota:
            texto += f"«{nota}»\n{quien}\n\n"
        texto += "El detalle de cada cuota va en el PDF adjunto.\n"
        correo = Correo(
            para=tuple(destinatarios),
            asunto=f"{titulo} en Deconsta",
            texto=texto,
            html=_html(titulo, resumen, nota, quien),
            adjuntos=(Adjunto(self._nombre_archivo(reporte), self._pdf(reporte)),),
            responder_a=propio,
        )
        try:
            self._enviador.enviar(correo)
        except (CorreoNoConfigurado, FalloAlEnviar) as error:
            raise CorreoNoDisponible() from error
        return destinatarios

    @staticmethod
    def _destinatarios(para: list[str]) -> list[str]:
        if not para:
            raise DestinatariosInvalidos(
                campos={"para": "Agrega al menos un correo; tu cuenta no tiene uno registrado."}
            )
        unicos: list[str] = []
        for direccion in para:
            try:
                normal = validate_email(direccion.strip(), check_deliverability=False)
            except EmailNotValidError as error:
                raise DestinatariosInvalidos(
                    campos={"para": f"«{direccion.strip()}» no es un correo válido."}
                ) from error
            correo = normal.normalized.lower()
            if correo not in unicos:
                unicos.append(correo)
        if len(unicos) > MAXIMO_DESTINATARIOS:
            raise DestinatariosInvalidos(
                campos={"para": f"Envíalo a lo más a {MAXIMO_DESTINATARIOS} correos a la vez."}
            )
        return unicos
