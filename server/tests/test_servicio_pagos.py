"""El servicio de pagos de la Mac y el cliente remoto de la API, juntos: la API encarga cada
operación por HTTP con un token, la sigue hasta que termina y recibe la constancia. Los celulares
son dobles; la red es un TestClient, o una que falla."""

from collections.abc import Callable
from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.yape.dominio.errores import FalloCelular
from app.yape.dominio.modelos import Paso, TitularBilletera
from app.yape.infraestructura.remoto import CelularRemoto
from app.yape.infraestructura.servicio import Celulares, crear_servicio
from tests.test_yape import CelularBcpFalso, CelularFalso, CelularPlinFalso, SipFalso

TOKEN = "token-de-prueba-del-servicio-de-pagos"
URL = "http://100.108.245.0:8765"


def servicio(
    celular: CelularFalso | None = None,
    sip: SipFalso | None = None,
    lanzar: Callable[[Callable[[], None]], None] = lambda tarea: tarea(),
    conectado: bool = True,
) -> tuple[TestClient, Celulares]:
    celulares = Celulares(
        yape=celular or CelularFalso(imagen=b"\x89PNGyape"),
        plin=CelularPlinFalso(),
        bcp=CelularBcpFalso(imagen=b"\xff\xd8bcp"),
        sip=sip or SipFalso(),
    )
    app = crear_servicio(TOKEN, celulares, lambda: conectado, lanzar=lanzar)
    return TestClient(app), celulares


def red(cliente: TestClient) -> Any:
    """La red hasta la Mac: cada pedido del cliente remoto llega al servicio."""

    def pedir(
        metodo: str, url: str, token: str, cuerpo: dict[str, Any] | None, espera: float
    ) -> tuple[int, dict[str, Any]]:
        respuesta = cliente.request(
            metodo,
            url.removeprefix(URL),
            json=cuerpo,
            headers={"Authorization": f"Bearer {token}"},
        )
        return respuesta.status_code, respuesta.json()

    return pedir


def remoto(pedir: Any) -> CelularRemoto:
    return CelularRemoto(URL, TOKEN, pedir=pedir, pausa=lambda _s: None)


def test_sin_token_no_responde() -> None:
    cliente, _ = servicio()

    assert cliente.get("/salud").status_code == 401
    assert cliente.get("/salud", headers={"Authorization": "Bearer otro"}).status_code == 401
    assert cliente.get("/salud", headers={"Authorization": f"Bearer {TOKEN}"}).json() == {
        "conectado": True
    }


def test_yapea_por_el_servicio_y_trae_la_constancia() -> None:
    cliente, celulares = servicio()
    pasos: list[Paso] = []

    constancia = remoto(red(cliente)).yapear("974772906", Decimal("1.00"), "211602", pasos.append)

    assert isinstance(celulares.yape, CelularFalso)
    assert celulares.yape.claves == ["211602"]
    assert constancia.imagen == b"\x89PNGyape"
    assert constancia.importe == Decimal("1.00")
    # La API ve el último paso que reporta el servicio.
    assert pasos == [Paso.CONSTANCIA]


def test_transfiere_por_el_servicio_con_la_constancia_jpg() -> None:
    cliente, celulares = servicio()

    constancia = remoto(red(cliente)).transferir(
        "19312345678055",
        Decimal("1.00"),
        ("Nicolás Romero Castillo",),
        "57003860591040",
        "654321",
        "211602",
        lambda _p: None,
    )

    assert isinstance(celulares.bcp, CelularBcpFalso)
    assert celulares.bcp.origenes == ["57003860591040"]
    assert (constancia.formato, constancia.operacion, constancia.imagen) == (
        "jpg",
        "02354845",
        b"\xff\xd8bcp",
    )


def test_verifica_el_titular_por_el_servicio() -> None:
    titular = TitularBilletera("Johel Andree Vargas Villanueva", ("Yape", "Plin"))
    cliente, _ = servicio(sip=SipFalso({"952298729": titular}))

    assert remoto(red(cliente)).titular_de("952298729", "211602") == titular


def test_verifica_la_tarjeta_por_el_servicio_sin_guardar_sus_datos() -> None:
    from app.proveedores.dominio.modelos import TarjetaVerificada

    cliente, celulares = servicio()
    assert isinstance(celulares.bcp, CelularBcpFalso)
    celular_remoto = remoto(red(cliente))
    datos = ("4111111111114455", 12, 2030, "123", "654321", "211602")

    assert celular_remoto.verificar_tarjeta(*datos) is None
    suya = TarjetaVerificada("9091", "Cuenta Digital Soles", "JOHEL ANDREE VARGAS VILLANUEVA")
    celulares.bcp.tarjeta = suya
    assert celular_remoto.verificar_tarjeta(*datos) == suya
    assert celulares.bcp.verificaciones == [datos, datos]
    # Lo que el servicio recuerda de la operación no lleva la tarjeta ni la clave.
    pedido = {
        "id": "tarjeta-0001",
        "tipo": "tarjeta",
        "datos": dict(
            zip(("numero", "vence_mes", "vence_anio", "cvv", "clave", "pin"), datos, strict=True)
        ),
    }
    encabezados = {"Authorization": f"Bearer {TOKEN}"}
    cliente.post("/operaciones", json=pedido, headers=encabezados)
    recordada = cliente.get("/operaciones/tarjeta-0001", headers=encabezados).text
    for secreto in ("4111111111114455", "654321", "211602", "2030"):
        assert secreto not in recordada
    # El vencimiento va como número.
    malo = {**pedido, "id": "tarjeta-0002", "datos": {**pedido["datos"], "vence_mes": "12"}}
    assert cliente.post("/operaciones", json=malo, headers=encabezados).status_code == 422


def test_verifica_la_cuenta_por_el_servicio() -> None:
    cliente, celulares = servicio()
    assert isinstance(celulares.bcp, CelularBcpFalso)
    celulares.bcp.titular_cuentas["57005570569091"] = "JOHEL ANDREE VARGAS VILLANUEVA"
    celular_remoto = remoto(red(cliente))

    assert celular_remoto.verificar_cuenta("57005570569091", None, "654321", "211602") == (
        "JOHEL ANDREE VARGAS VILLANUEVA"
    )
    assert celular_remoto.verificar_cuenta("19312345678055", "1", "654321", "211602") is None


def test_la_falla_del_celular_llega_igual_a_la_api() -> None:
    fallo = FalloCelular("SALDO_INSUFICIENTE", "Sin saldo: no se envió nada.")
    cliente, _ = servicio(CelularFalso(fallo=fallo, fallar_en=Paso.IMPORTE))

    with pytest.raises(FalloCelular) as error:
        remoto(red(cliente)).yapear("974772906", Decimal("1"), "211602", lambda _p: None)

    assert (error.value.codigo, error.value.mensaje, error.value.en_duda) == (
        "SALDO_INSUFICIENTE",
        "Sin saldo: no se envió nada.",
        False,
    )


def test_repetir_el_pedido_no_paga_dos_veces() -> None:
    cliente, celulares = servicio()
    cuerpo = {
        "id": "operacion-0001",
        "tipo": "yapear",
        "datos": {"numero": "974772906", "importe": "1", "clave": "211602"},
    }
    autorizacion = {"Authorization": f"Bearer {TOKEN}"}

    primera = cliente.post("/operaciones", json=cuerpo, headers=autorizacion)
    segunda = cliente.post("/operaciones", json=cuerpo, headers=autorizacion)

    assert (primera.status_code, segunda.status_code) == (202, 202)
    assert isinstance(celulares.yape, CelularFalso)
    assert celulares.yape.claves == ["211602"]
    # Lo que se recuerda de la operación no lleva la clave.
    assert "211602" not in str(segunda.json())


def test_una_operacion_a_la_vez() -> None:
    pendientes: list[Callable[[], None]] = []
    cliente, _ = servicio(lanzar=pendientes.append)
    autorizacion = {"Authorization": f"Bearer {TOKEN}"}
    datos = {"numero": "974772906", "importe": "1", "clave": "211602"}

    cliente.post(
        "/operaciones",
        json={"id": "operacion-1", "tipo": "yapear", "datos": datos},
        headers=autorizacion,
    )
    otra = cliente.post(
        "/operaciones",
        json={"id": "operacion-2", "tipo": "yapear", "datos": datos},
        headers=autorizacion,
    )

    assert (otra.status_code, otra.json()["detail"]) == (409, "OCUPADO")


def test_datos_invalidos_no_empiezan_nada() -> None:
    cliente, celulares = servicio()

    respuesta = cliente.post(
        "/operaciones",
        json={"id": "operacion-3", "tipo": "yapear", "datos": {"numero": "974772906"}},
        headers={"Authorization": f"Bearer {TOKEN}"},
    )

    assert respuesta.status_code == 422
    assert isinstance(celulares.yape, CelularFalso)
    assert celulares.yape.claves == []


def test_sin_red_el_celular_no_esta_conectado_y_el_pago_no_empieza() -> None:
    def sin_red(*_argumentos: Any) -> tuple[int, dict[str, Any]]:
        raise OSError("sin ruta a la Mac")

    celular = remoto(sin_red)

    assert not celular.conectado()
    with pytest.raises(FalloCelular) as error:
        celular.yapear("974772906", Decimal("1"), "211602", lambda _p: None)
    assert error.value.codigo == "SERVICIO_NO_DISPONIBLE"


def test_si_la_red_se_corta_a_mitad_el_envio_queda_en_duda() -> None:
    pendientes: list[Callable[[], None]] = []
    cliente, _ = servicio(lanzar=pendientes.append)
    llegar = red(cliente)

    def se_corta(
        metodo: str, url: str, token: str, cuerpo: dict[str, Any] | None, espera: float
    ) -> tuple[int, dict[str, Any]]:
        if metodo == "POST":
            return llegar(metodo, url, token, cuerpo, espera)
        raise OSError("la red se cortó")

    with pytest.raises(FalloCelular) as error:
        remoto(se_corta).yapear("974772906", Decimal("1"), "211602", lambda _p: None)

    assert error.value.codigo == "SERVICIO_SIN_RESPUESTA"
    assert error.value.en_duda


def test_en_produccion_pagar_necesita_el_servicio_y_su_token() -> None:
    base: dict[str, Any] = {
        "entorno": "produccion",
        "cookie_segura": True,
        "ia_proveedor": "api",
        "yape_habilitado": True,
        "servicio_pagos_url": None,
        "servicio_pagos_token": None,
    }
    with pytest.raises(ValueError, match="SERVICIO_PAGOS_URL"):
        Settings(**base)
    with pytest.raises(ValueError, match="SERVICIO_PAGOS_TOKEN"):
        Settings(**{**base, "servicio_pagos_url": URL})
    listo = Settings(**{**base, "servicio_pagos_url": URL, "servicio_pagos_token": TOKEN})
    assert listo.yape_habilitado
