"""Avisos en el dispositivo (Web Push): la suscripción del navegador y el aviso de las cuotas que
vencen hoy, para el gerente y sus asistentes vigentes: una vez en la campana y en cada vuelta en el
dispositivo, mientras la cuota siga sin pagarse. Las vencidas se avisan una vez al día."""

from datetime import timedelta
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from pywebpush import WebPushException
from requests import Response

from app.contenedor import ahora_utc
from app.core.config import Settings
from app.core.database import crear_motor
from app.notificaciones.aplicacion.dispositivo import AvisarVencimientos
from app.notificaciones.dominio.modelos import Suscripcion
from app.notificaciones.dominio.puertos import MensajePush
from app.notificaciones.infraestructura import push
from app.notificaciones.infraestructura.persistencia import UnidadNotificacionesSql
from app.notificaciones.infraestructura.push import EnviadorWebPush, generar_claves
from app.workers.celery_app import celery_app
from tests.conftest import Equipo, FabricaCliente, consultar
from tests.dobles import PublicadorEnMemoria
from tests.test_categorias import sesion
from tests.test_contrasena_y_desbloqueo import base_de
from tests.test_documentos import LEIDO, dobles
from tests.test_equipo import ASISTENTES
from tests.test_historial import otra
from tests.test_pagos import hoy

DISPOSITIVO = "/api/v1/notificaciones/dispositivo"
P256DH = "B" + "A" * 86
AUTH = "A" * 22  # Ficticia: la clave de autenticación de un navegador.


def suscripcion(numero: int) -> dict:
    return {
        "endpoint": f"https://push.ejemplo.com/envio/{numero}",
        "keys": {"p256dh": P256DH, "auth": AUTH},
    }


class EnviadorDePrueba:
    def __init__(self, revocados: set[str] | None = None) -> None:
        self.clave_publica: str | None = "clave"
        self.enviados: list[tuple[str, MensajePush]] = []
        self.revocados = revocados or set()

    def enviar(self, suscripcion: Suscripcion, mensaje: MensajePush) -> bool:
        self.enviados.append((suscripcion.endpoint, mensaje))
        return suscripcion.endpoint not in self.revocados


@pytest.fixture
def gerente(cliente: TestClient, equipo: Equipo) -> TestClient:
    dobles(cliente).revisor.datos = LEIDO
    return sesion(cliente, equipo.gerente)


def test_el_navegador_se_suscribe_y_se_da_de_baja(cliente: TestClient, gerente: TestClient) -> None:
    # Sin clave VAPID, el servidor dice que los avisos en el dispositivo no están disponibles.
    assert gerente.get(f"{DISPOSITIVO}/clave").json() == {"clave_publica": None}

    assert gerente.post(DISPOSITIVO, json=suscripcion(1)).status_code == 204
    # Volver a suscribirse actualiza la misma suscripción.
    assert gerente.post(DISPOSITIVO, json=suscripcion(1)).status_code == 204
    filas = consultar(base_de(cliente), "SELECT endpoint FROM suscripcion_push")
    assert filas == [("https://push.ejemplo.com/envio/1",)]

    mala = {**suscripcion(2), "endpoint": "http://push.ejemplo.com/sin-tls"}
    respuesta = gerente.post(DISPOSITIVO, json=mala)
    assert (respuesta.status_code, respuesta.json()["code"]) == (422, "DATOS_INVALIDOS")

    baja = gerente.post(f"{DISPOSITIVO}/baja", json={"endpoint": suscripcion(1)["endpoint"]})
    assert baja.status_code == 204
    assert consultar(base_de(cliente), "SELECT endpoint FROM suscripcion_push") == []


def test_con_clave_vapid_entrega_la_publica(crear_cliente: FabricaCliente, equipo: Equipo) -> None:
    privada, publica = generar_claves()
    cliente = crear_cliente(vapid_clave_privada=privada)
    respuesta = sesion(cliente, equipo.gerente).get(f"{DISPOSITIVO}/clave")
    assert respuesta.json() == {"clave_publica": publica}


def test_avisa_de_lo_que_vence_hoy_al_gerente_y_sus_asistentes_en_cada_vuelta(
    cliente: TestClient, gerente: TestClient, equipo: Equipo
) -> None:
    asistente = sesion(cliente, equipo.asistente)
    otra_asistente = sesion(cliente, equipo.otra_asistente)
    hoy_ = hoy().isoformat()
    deuda = otra(
        gerente,
        61,
        "2026-11",
        concepto="Luz de la casa",
        cuotas=[{"vence_el": hoy_, "importe": "182.40"}],
    )
    otra(
        gerente,
        62,
        "2026-12",
        concepto="Agua de mañana",
        cuotas=[{"vence_el": (hoy() + timedelta(days=1)).isoformat(), "importe": "40.00"}],
    )
    gerente.post(DISPOSITIVO, json=suscripcion(1))
    gerente.post(DISPOSITIVO, json=suscripcion(2))
    asistente.post(DISPOSITIVO, json=suscripcion(3))
    # Una asistente que el gerente bloqueó no recibe avisos.
    otra_asistente.post(DISPOSITIVO, json=suscripcion(4))
    gerente.post(f"{ASISTENTES}/{equipo.otra_asistente.id}/bloqueo", json={"motivo": "Vacaciones"})

    url = base_de(cliente)
    motor = crear_motor(url)
    enviador = EnviadorDePrueba(revocados={suscripcion(2)["endpoint"]})
    publicador = PublicadorEnMemoria()
    avisar = AvisarVencimientos(
        lambda: UnidadNotificacionesSql(motor),
        publicador,
        enviador,
        ahora_utc,
        ZoneInfo("America/Lima"),
    )
    try:
        assert avisar.ejecutar() == 2
        assert sorted(e for e, _ in enviador.enviados) == [
            suscripcion(n)["endpoint"] for n in (1, 2, 3)
        ]
        # La segunda vuelta vuelve a avisar en el dispositivo, sin el navegador olvidado.
        assert avisar.ejecutar() == 2
    finally:
        motor.dispose()

    assert sorted(e for e, _ in enviador.enviados[3:]) == [
        suscripcion(n)["endpoint"] for n in (1, 3)
    ]
    _, mensaje = enviador.enviados[0]
    assert (mensaje.titulo, mensaje.url) == ("Vence hoy: Luz de la casa", "/pagos-por-completar")
    assert "S/ 182.40" in mensaje.cuerpo
    # La campana recibe el aviso solo la primera vez.
    assert sorted(n.destinatario_id for n in publicador.avisos) == sorted(
        [equipo.gerente.id, equipo.asistente.id]
    )
    assert {n.destinatario_id for n in publicador.avisos} == {
        equipo.gerente.id,
        equipo.asistente.id,
    }
    # El navegador que revocó la suscripción se olvida.
    endpoints = {f for (f,) in consultar(url, "SELECT endpoint FROM suscripcion_push")}
    assert suscripcion(2)["endpoint"] not in endpoints
    [aviso] = [
        n
        for n in asistente.get("/api/v1/notificaciones").json()["notificaciones"]
        if n["tipo"] == "CUOTA_VENCE_HOY"
    ]
    assert (aviso["deuda_id"], aviso["leida"]) == (deuda["id"], False)


def _rechazo(estado: int) -> WebPushException:
    respuesta = Response()
    respuesta.status_code = estado
    return WebPushException("rechazado", response=respuesta)


@pytest.mark.parametrize(("estado", "vigente"), [(410, False), (404, False), (500, True)])
def test_el_enviador_olvida_solo_las_suscripciones_revocadas(
    monkeypatch: pytest.MonkeyPatch, estado: int, vigente: bool
) -> None:
    def webpush(*_: object, **__: object) -> None:
        raise _rechazo(estado)

    monkeypatch.setattr(push, "webpush", webpush)
    privada, _ = generar_claves()
    enviador = EnviadorWebPush(privada, "https://deconsta.andr2116d.online")
    destino = Suscripcion(uuid4(), "https://push.ejemplo.com/1", P256DH, AUTH)
    assert enviador.enviar(destino, MensajePush("t", "c", "/", "e")) is vigente


def test_sin_clave_no_envia_nada(monkeypatch: pytest.MonkeyPatch) -> None:
    llamadas: list[object] = []
    monkeypatch.setattr(push, "webpush", lambda *a, **k: llamadas.append(a))
    enviador = EnviadorWebPush(None, "https://deconsta.andr2116d.online")
    destino = Suscripcion(uuid4(), "https://push.ejemplo.com/1", P256DH, AUTH)
    assert enviador.clave_publica is None
    assert enviador.enviar(destino, MensajePush("t", "c", "/", "e")) is True
    assert llamadas == []


def test_el_aviso_se_programa_en_su_cola_cada_10_minutos() -> None:
    programa = celery_app.conf.beat_schedule["avisar-vencimientos-de-hoy"]
    assert programa["task"] == "notificaciones.avisar_vencimientos_de_hoy"
    assert celery_app.conf.task_routes["notificaciones.*"] == {"queue": "avisos"}
    assert programa["schedule"].minute == {0, 10, 20, 30, 40, 50}
    assert programa["schedule"].hour == set(range(7, 22))


@pytest.mark.parametrize(
    ("contacto", "valido"),
    [
        ("https://deconsta.andr2116d.online", True),
        ("mailto:avisos@ejemplo.pe", True),
        # Con ruta, la firma VAPID falla al enviar y no sale ningún aviso: se rechaza al arrancar.
        ("https://github.com/andr2116d/Deconsta", False),
        ("avisos@ejemplo.pe", False),
    ],
)
def test_el_contacto_vapid_debe_poder_firmarse(contacto: str, valido: bool) -> None:
    if valido:
        assert Settings(vapid_contacto=contacto).vapid_contacto == contacto
        privada, _ = generar_claves()
        enviador = EnviadorWebPush(privada, contacto)
        assert enviador._vapid is not None
        enviador._vapid.sign({"sub": contacto, "aud": "https://push.ejemplo.com"})
    else:
        with pytest.raises(ValidationError, match="mailto:correo o https://dominio"):
            Settings(vapid_contacto=contacto)


def test_el_dispositivo_cuya_sesion_se_cerro_deja_de_recibir_avisos(
    cliente: TestClient, gerente: TestClient, equipo: Equipo
) -> None:
    otra(
        gerente,
        63,
        "2026-10",
        concepto="Internet de la casa",
        cuotas=[{"vence_el": hoy().isoformat(), "importe": "99.90"}],
    )
    otro_dispositivo = sesion(cliente, equipo.gerente)
    gerente.post(DISPOSITIVO, json=suscripcion(1))
    otro_dispositivo.post(DISPOSITIVO, json=suscripcion(2))
    # Desde este dispositivo se cierra la sesión del otro (por ejemplo, una laptop perdida).
    [_, de_otro] = gerente.get("/api/v1/auth/sesiones").json()
    assert gerente.post(f"/api/v1/auth/sesiones/{de_otro['id']}/cierre").status_code == 204

    motor = crear_motor(base_de(cliente))
    enviador = EnviadorDePrueba()
    avisar = AvisarVencimientos(
        lambda: UnidadNotificacionesSql(motor),
        PublicadorEnMemoria(),
        enviador,
        ahora_utc,
        ZoneInfo("America/Lima"),
    )
    try:
        avisar.ejecutar()
    finally:
        motor.dispose()
    assert [e for e, _ in enviador.enviados] == [suscripcion(1)["endpoint"]]


def test_cada_vuelta_suma_un_aviso_nuevo_en_el_dispositivo(
    cliente: TestClient, gerente: TestClient
) -> None:
    otra(
        gerente,
        64,
        "2026-09",
        concepto="Gas de la casa",
        cuotas=[{"vence_el": hoy().isoformat(), "importe": "45.00"}],
    )
    gerente.post(DISPOSITIVO, json=suscripcion(1))
    inicio = ahora_utc()
    vueltas = iter([inicio, inicio + timedelta(minutes=10)])
    motor = crear_motor(base_de(cliente))
    enviador = EnviadorDePrueba()
    avisar = AvisarVencimientos(
        lambda: UnidadNotificacionesSql(motor),
        PublicadorEnMemoria(),
        enviador,
        lambda: next(vueltas),
        ZoneInfo("America/Lima"),
    )
    try:
        avisar.ejecutar()
        avisar.ejecutar()
    finally:
        motor.dispose()
    # Con la misma etiqueta, el aviso nuevo reemplazaría al que la persona no descartó.
    [primera, segunda] = [m.etiqueta for _, m in enviador.enviados]
    assert primera != segunda
    assert primera.startswith("vence-hoy-") and segunda.startswith("vence-hoy-")


def test_avisa_una_vez_al_dia_de_lo_vencido_hasta_que_se_pague(
    cliente: TestClient, gerente: TestClient, equipo: Equipo
) -> None:
    asistente = sesion(cliente, equipo.asistente)
    hace_tres = (hoy() - timedelta(days=3)).isoformat()
    deuda = otra(
        gerente,
        65,
        "2026-08",
        concepto="Arbitrios del trimestre",
        cuotas=[{"vence_el": hace_tres, "importe": "120.00"}],
    )
    ayer = otra(
        gerente,
        66,
        "2026-07",
        concepto="Cable de la casa",
        cuotas=[{"vence_el": (hoy() - timedelta(days=1)).isoformat(), "importe": "60.00"}],
    )
    gerente.post(DISPOSITIVO, json=suscripcion(1))
    asistente.post(DISPOSITIVO, json=suscripcion(2))
    inicio = ahora_utc()
    vueltas = iter([inicio, inicio + timedelta(minutes=10), inicio + timedelta(days=1)])
    motor = crear_motor(base_de(cliente))
    enviador = EnviadorDePrueba()
    avisar = AvisarVencimientos(
        lambda: UnidadNotificacionesSql(motor),
        PublicadorEnMemoria(),
        enviador,
        lambda: next(vueltas),
        ZoneInfo("America/Lima"),
    )
    try:
        # Dos cuotas vencidas, para el gerente y sus dos asistentes.
        assert avisar.ejecutar() == 6
        # La segunda vuelta del mismo día no repite lo vencido.
        assert avisar.ejecutar() == 0
        primer_dia = list(enviador.enviados)
        # Al día siguiente vuelve a avisar, ahora con un día más.
        assert avisar.ejecutar() == 6
    finally:
        motor.dispose()

    titulos = sorted({m.titulo for _, m in primer_dia})
    assert titulos == [
        "Vencida hace 3 días: Arbitrios del trimestre",
        "Venció ayer: Cable de la casa",
    ]
    [mensaje] = [m for e, m in primer_dia if e.endswith("/1") and "Arbitrios" in m.titulo]
    assert "venció hace 3 días" in mensaje.cuerpo and "S/ 120.00" in mensaje.cuerpo
    assert mensaje.url == "/pagos-por-completar"
    # Dura hasta el fin del día: un dispositivo apagado lo recibe al encenderse.
    assert 60 <= mensaje.vigencia_segundos <= 24 * 3600
    assert {m.titulo for _, m in enviador.enviados[len(primer_dia) :]} == {
        "Vencida hace 2 días: Cable de la casa",
        "Vencida hace 4 días: Arbitrios del trimestre",
    }
    avisos = [
        n
        for n in asistente.get("/api/v1/notificaciones").json()["notificaciones"]
        if n["tipo"] == "CUOTA_VENCIDA"
    ]
    assert {a["deuda_id"] for a in avisos} == {deuda["id"], ayer["id"]}
