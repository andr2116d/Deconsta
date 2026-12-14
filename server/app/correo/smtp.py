"""Envío por SMTP con la biblioteca estándar. `seguridad`: «starttls» (puerto 587, lo habitual),
«ssl» (puerto 465) o «ninguna» (solo para Mailpit en desarrollo)."""

import logging
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import make_msgid

from app.correo.modelos import Correo, CorreoNoConfigurado, FalloAlEnviar

logger = logging.getLogger(__name__)
TIEMPO_ESPERA_SEGUNDOS = 20


class EnviadorSmtp:
    def __init__(
        self,
        host: str | None,
        puerto: int,
        usuario: str | None,
        clave: str | None,
        seguridad: str,
        remitente: str,
    ) -> None:
        self._host = host
        self._puerto = puerto
        self._usuario = usuario
        self._clave = clave
        self._seguridad = seguridad
        self._remitente = remitente

    @property
    def configurado(self) -> bool:
        return bool(self._host)

    def enviar(self, correo: Correo) -> None:
        if not self._host:
            raise CorreoNoConfigurado()
        mensaje = EmailMessage()
        mensaje["From"] = self._remitente
        mensaje["To"] = ", ".join(correo.para)
        mensaje["Subject"] = correo.asunto
        mensaje["Message-ID"] = make_msgid(domain=self._remitente.rsplit("@", 1)[-1].strip(">"))
        if correo.responder_a:
            mensaje["Reply-To"] = correo.responder_a
        mensaje.set_content(correo.texto)
        mensaje.add_alternative(correo.html, subtype="html")
        for adjunto in correo.adjuntos:
            principal, secundario = adjunto.tipo.split("/", 1)
            mensaje.add_attachment(
                adjunto.contenido, maintype=principal, subtype=secundario, filename=adjunto.nombre
            )
        try:
            if self._seguridad == "ssl":
                servidor: smtplib.SMTP = smtplib.SMTP_SSL(
                    self._host,
                    self._puerto,
                    timeout=TIEMPO_ESPERA_SEGUNDOS,
                    context=ssl.create_default_context(),
                )
            else:
                servidor = smtplib.SMTP(self._host, self._puerto, timeout=TIEMPO_ESPERA_SEGUNDOS)
            with servidor:
                if self._seguridad == "starttls":
                    servidor.starttls(context=ssl.create_default_context())
                if self._usuario and self._clave:
                    servidor.login(self._usuario, self._clave)
                servidor.send_message(mensaje)
        except (smtplib.SMTPException, OSError) as error:
            # Sin destinatarios ni contenido en el registro: solo el tipo de fallo.
            logger.warning("El SMTP no aceptó el correo: %s", type(error).__name__)
            raise FalloAlEnviar() from error
