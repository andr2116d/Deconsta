"""El reporte del mes por correo: va a quien lo envía (gerente o asistente) o a las direcciones que
elija, con el PDF adjunto,
a lo más a cinco a la vez y con un límite de envíos; si el SMTP falla, lo dice sin perder nada."""

from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from app.correo.modelos import Correo, FalloAlEnviar
from tests.conftest import Equipo
from tests.test_categorias import sesion
from tests.test_documentos import LEIDO, dobles
from tests.test_historial import otra
from tests.test_pagos import hoy

CORREO = "/api/v1/reportes/mensual/{mes}/correo"


class BuzonDePrueba:
    def __init__(self, falla: bool = False) -> None:
        self.enviados: list[Correo] = []
        self.falla = falla

    def enviar(self, correo: Correo) -> None:
        if self.falla:
            raise FalloAlEnviar()
        self.enviados.append(correo)


@pytest.fixture
def gerente(cliente: TestClient, equipo: Equipo) -> TestClient:
    dobles(cliente).revisor.datos = LEIDO
    return sesion(cliente, equipo.gerente)


def buzon(cliente: TestClient, falla: bool = False) -> BuzonDePrueba:
    nuevo = BuzonDePrueba(falla)
    cliente.app.state.contenedor.enviar_reporte_mes._enviador = nuevo  # type: ignore[attr-defined]
    return nuevo


def ruta() -> str:
    return CORREO.format(mes=hoy().strftime("%Y-%m"))


def test_sin_direcciones_va_al_correo_del_gerente_con_el_pdf(
    cliente: TestClient, gerente: TestClient
) -> None:
    otra(gerente, 71, "2026-03", cuotas=[{"vence_el": hoy().isoformat(), "importe": "120.00"}])
    recibidos = buzon(cliente)

    respuesta = gerente.post(ruta(), json={})

    assert respuesta.status_code == 200, respuesta.json()
    [correo] = recibidos.enviados
    assert respuesta.json() == {"enviado_a": list(correo.para)}
    assert len(correo.para) == 1 and correo.responder_a == correo.para[0]
    assert correo.asunto.startswith("Reporte de ") and correo.asunto.endswith(" en Deconsta")
    assert "S/ 120.00" in correo.texto and "S/ 120.00" in correo.html
    [adjunto] = correo.adjuntos
    assert adjunto.contenido.startswith(b"%PDF") and adjunto.nombre.endswith(".pdf")


def test_va_a_otras_direcciones_con_un_mensaje(cliente: TestClient, gerente: TestClient) -> None:
    recibidos = buzon(cliente)

    respuesta = gerente.post(
        ruta(),
        json={
            "para": [" Contadora@Estudio.pe ", "contadora@estudio.pe", "socio@empresa.pe"],
            "mensaje": "Te paso el <reporte> del mes.",
        },
    )

    assert respuesta.json() == {"enviado_a": ["contadora@estudio.pe", "socio@empresa.pe"]}
    [correo] = recibidos.enviados
    assert "«Te paso el <reporte> del mes.»" in correo.texto
    # El mensaje va escapado en el HTML.
    assert "&lt;reporte&gt;" in correo.html and "<reporte>" not in correo.html


@pytest.mark.parametrize(
    ("para", "campo"),
    [
        (["no-es-un-correo"], "para"),
        ([f"persona{n}@empresa.pe" for n in range(6)], "para"),
    ],
)
def test_rechaza_correos_invalidos_o_demasiados(
    cliente: TestClient, gerente: TestClient, para: list[str], campo: str
) -> None:
    recibidos = buzon(cliente)
    respuesta = gerente.post(ruta(), json={"para": para})
    assert (respuesta.status_code, respuesta.json()["code"]) == (422, "DATOS_INVALIDOS")
    assert campo in respuesta.json()["fields"]
    assert recibidos.enviados == []


def test_si_el_smtp_falla_lo_dice(cliente: TestClient, gerente: TestClient) -> None:
    buzon(cliente, falla=True)
    respuesta = gerente.post(ruta(), json={})
    assert (respuesta.status_code, respuesta.json()["code"]) == (503, "CORREO_NO_DISPONIBLE")


def test_sin_smtp_configurado_no_esta_disponible(gerente: TestClient) -> None:
    # Las pruebas corren sin CORREO_SMTP_HOST: el envío real no está disponible.
    respuesta = gerente.post(ruta(), json={})
    assert (respuesta.status_code, respuesta.json()["code"]) == (503, "CORREO_NO_DISPONIBLE")


def test_limita_los_envios_por_hora(crear_cliente, equipo: Equipo) -> None:  # type: ignore[no-untyped-def]
    cliente = crear_cliente(limite_envio_reportes=2)
    dobles(cliente).revisor.datos = LEIDO
    gerente = sesion(cliente, equipo.gerente)
    buzon(cliente)
    codigos = [gerente.post(ruta(), json={}).status_code for _ in range(3)]
    assert codigos == [200, 200, 429]


def test_la_asistente_lo_envia_a_su_correo_y_otro_mes(
    cliente: TestClient, equipo: Equipo, gerente: TestClient
) -> None:
    recibidos = buzon(cliente)
    asistente = sesion(cliente, equipo.asistente)
    anterior = (hoy().replace(day=1) - timedelta(days=1)).strftime("%Y-%m")

    respuesta = asistente.post(CORREO.format(mes=anterior), json={})

    assert respuesta.status_code == 200, respuesta.json()
    [correo] = recibidos.enviados
    # Sin direcciones, va al correo de quien lo envía: la asistente, no el gerente.
    propio = asistente.get("/api/v1/cuenta").json()["correo"]
    assert correo.para == (propio,)
    # El resto del reporte sigue siendo solo del gerente.
    assert asistente.get(f"/api/v1/reportes/mensual/{anterior}").status_code == 403
