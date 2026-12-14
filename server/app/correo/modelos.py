"""Correos que envía Deconsta, como el reporte mensual en PDF. El servidor solo necesita un SMTP:
Mailpit en desarrollo (los atrapa sin enviarlos) y, en producción, el que se configure (por
ejemplo Amazon SES)."""

from dataclasses import dataclass, field
from typing import Protocol


@dataclass(frozen=True)
class Adjunto:
    nombre: str
    contenido: bytes
    tipo: str = "application/pdf"


@dataclass(frozen=True)
class Correo:
    para: tuple[str, ...]
    asunto: str
    texto: str
    html: str
    adjuntos: tuple[Adjunto, ...] = field(default_factory=tuple)
    # A quién responden los destinatarios: quien lo envió desde Deconsta.
    responder_a: str | None = None


class CorreoNoConfigurado(Exception):
    """El servidor no tiene un SMTP configurado."""


class FalloAlEnviar(Exception):
    """El SMTP rechazó el correo o no respondió."""


class EnviadorCorreo(Protocol):
    def enviar(self, correo: Correo) -> None:
        """Entrega el correo al SMTP. Lanza CorreoNoConfigurado o FalloAlEnviar."""
        ...
