"""Tarea programada de la cola avisos: los avisos de las cuotas que vencen hoy y de las vencidas.

Celery beat la lanza cada 10 minutos de 7:00 a 21:50 en la zona del espacio (TIMEZONE). Cada
vuelta vuelve a avisar en el dispositivo de cada cuota que vence hoy y sigue sin pagarse; en la
campana el aviso queda una sola vez, con una clave por cuota y día. Las cuotas vencidas sin pagar
se avisan una vez al día, en la primera vuelta.
"""

import logging
from functools import cache
from zoneinfo import ZoneInfo

from redis import Redis

from app.contenedor import ahora_utc, enviador_push
from app.core.config import settings
from app.core.database import crear_motor
from app.notificaciones.aplicacion.dispositivo import AvisarVencimientos
from app.notificaciones.infraestructura.avisos_redis import PublicadorRedis
from app.notificaciones.infraestructura.persistencia import UnidadNotificacionesSql
from app.workers.celery_app import celery_app

logger = logging.getLogger(__name__)

TAREA_AVISAR_VENCIMIENTOS = "notificaciones.avisar_vencimientos_de_hoy"
COLA_AVISOS = "avisos"


@cache
def _avisar() -> AvisarVencimientos:
    motor = crear_motor(settings.database_url)
    redis = Redis.from_url(settings.redis_url, socket_timeout=2, socket_connect_timeout=2)
    return AvisarVencimientos(
        lambda: UnidadNotificacionesSql(motor),
        PublicadorRedis(redis),
        enviador_push(settings),
        ahora_utc,
        ZoneInfo(settings.timezone),
    )


@celery_app.task(name=TAREA_AVISAR_VENCIMIENTOS, soft_time_limit=240, time_limit=300)
def avisar_vencimientos_de_hoy() -> int:
    avisos = _avisar().ejecutar()
    if avisos:
        logger.info("Se avisó de %s cuotas que vencen hoy o están vencidas", avisos)
    return avisos
