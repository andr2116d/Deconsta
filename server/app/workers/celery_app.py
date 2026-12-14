from celery import Celery
from celery.schedules import crontab

from app.core.config import settings

celery_app = Celery(
    "deconsta",
    broker=settings.redis_url,
    backend=settings.redis_url,
    include=[
        "app.documentos.infraestructura.tareas",
        "app.pagos.infraestructura.tareas",
        "app.notificaciones.infraestructura.tareas",
    ],
)
celery_app.conf.update(
    task_default_queue="general",
    timezone=settings.timezone,
    enable_utc=True,
    # Un documento a la vez por proceso: el OCR ocupa la CPU y la memoria del worker.
    worker_prefetch_multiplier=1,
    task_reject_on_worker_lost=True,
    result_expires=3600,
    # Los avisos van en su propia cola: un worker liviano los atiende sin esperar al OCR.
    task_routes={"notificaciones.*": {"queue": "avisos"}},
    # Celery beat, en la zona de `timezone`: cada 10 minutos de 7:00 a 21:50.
    beat_schedule={
        "avisar-vencimientos-de-hoy": {
            "task": "notificaciones.avisar_vencimientos_de_hoy",
            "schedule": crontab(minute="*/10", hour="7-21"),
        },
    },
)
