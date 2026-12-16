"""La tarjeta del gerente se verifica en su banca por internet antes de guardarse, y verificada
sirve para transferir desde su cuenta asociada aunque no haya registrado una cuenta bancaria."""

from datetime import date

import pytest

from app.proveedores.dominio.errores import (
    CuentaAjena,
    DatosTarjetaInvalidos,
    TarjetaAjena,
    VerificacionTarjetaFallida,
)
from app.proveedores.dominio.modelos import (
    CuentaBancaria,
    DatosTarjeta,
    Moneda,
    TarjetaVerificada,
    TipoCuenta,
    banco_del_gerente,
)
from app.yape.dominio.errores import FalloCelular, YapeoEnCurso, YapeSinConfigurar
from app.yape.dominio.puertos import OrigenTarjeta
from tests.test_yape import (
    CLAVE,
    CUENTA_PROVEEDOR,
    DEUDA,
    GERENTE_ID,
    CelularBcpFalso,
    CuentasFalsas,
    Destinos,
    NombresFalsos,
    armar,
    cuenta_bcp,
    sesion,
)

TARJETA = DatosTarjeta.validar(
    {
        "numero": "4111111111111111",
        "titular": "Johel Vargas",
        "vence_mes": 12,
        "vence_anio": 2030,
        "cvv": "123",
    },
    date(2026, 12, 15),
)
SUYA = TarjetaVerificada("9091", "Cuenta Digital Soles", "JOHEL ANDREE VARGAS VILLANUEVA")
GUARDADA = TarjetaVerificada("9091", "Cuenta Digital Soles")


def test_la_tarjeta_suya_se_verifica_con_la_clave_y_el_pin_del_gerente() -> None:
    bcp = CelularBcpFalso(tarjeta=SUYA)
    casos = armar(celular_bcp=bcp, cuentas=CuentasFalsas())
    casos.billeteras.guardadas[GERENTE_ID]["yape"] = ("974772906", CLAVE)

    # El titular se compara y no se guarda.
    assert casos.yapeos.verificar_tarjeta(GERENTE_ID, TARJETA, "654321") == GUARDADA
    assert bcp.verificaciones == [("4111111111111111", 12, 2030, "123", "654321", CLAVE)]


def test_una_tarjeta_ajena_no_se_acepta() -> None:
    casos = armar(celular_bcp=CelularBcpFalso(tarjeta=None), cuentas=CuentasFalsas())

    with pytest.raises(TarjetaAjena) as error:
        casos.yapeos.verificar_tarjeta(GERENTE_ID, TARJETA, "654321")
    assert error.value.campos == {"numero": "Esta tarjeta no está a tu nombre."}


def test_si_la_banca_es_de_otra_persona_la_tarjeta_no_es_suya() -> None:
    otra = TarjetaVerificada("9091", "Cuenta Digital Soles", "NICOLAS ROMERO CASTILLO")
    casos = armar(celular_bcp=CelularBcpFalso(tarjeta=otra), cuentas=CuentasFalsas())

    with pytest.raises(TarjetaAjena) as error:
        casos.yapeos.verificar_tarjeta(GERENTE_ID, TARJETA, "654321")
    # No se dice a nombre de quién está.
    assert "NICOLAS" not in str(error.value.campos) + error.value.mensaje


def test_sin_nombre_en_mis_datos_no_se_verifica() -> None:
    bcp = CelularBcpFalso(tarjeta=SUYA)
    casos = armar(celular_bcp=bcp, cuentas=CuentasFalsas())
    casos.yapeos._nombres = NombresFalsos(None)

    with pytest.raises(VerificacionTarjetaFallida) as error:
        casos.yapeos.verificar_tarjeta(GERENTE_ID, TARJETA, "654321")
    assert "Mis datos" in error.value.mensaje
    assert bcp.verificaciones == []


def test_sin_clave_usa_la_guardada_con_la_tarjeta_o_con_la_cuenta_del_bcp() -> None:
    bcp = CelularBcpFalso(tarjeta=SUYA)
    con_tarjeta = armar(celular_bcp=bcp, cuentas=CuentasFalsas(clave_tarjeta_="111111"))
    con_tarjeta.yapeos.verificar_tarjeta(GERENTE_ID, TARJETA, None)
    con_cuenta = armar(celular_bcp=bcp, cuentas=CuentasFalsas(cuenta_bcp(), "222222"))
    con_cuenta.yapeos.verificar_tarjeta(GERENTE_ID, TARJETA, None)

    assert [v[4] for v in bcp.verificaciones] == ["111111", "222222"]
    sin_clave = armar(celular_bcp=bcp, cuentas=CuentasFalsas())
    with pytest.raises(DatosTarjetaInvalidos) as error:
        sin_clave.yapeos.verificar_tarjeta(GERENTE_ID, TARJETA, None)
    assert set(error.value.campos) == {"clave"}


def test_los_errores_hablan_del_servicio_y_nunca_del_banco_ni_del_celular() -> None:
    rechazo = FalloCelular("CLAVE_RECHAZADA", "El BCP no aceptó la clave de internet.")
    casos = armar(celular_bcp=CelularBcpFalso(fallo_tarjeta=rechazo), cuentas=CuentasFalsas())
    with pytest.raises(DatosTarjetaInvalidos) as clave:
        casos.yapeos.verificar_tarjeta(GERENTE_ID, TARJETA, "654321")

    caido = FalloCelular("BCP_NO_ABRIO", "El BCP no se abrió.")
    casos = armar(celular_bcp=CelularBcpFalso(fallo_tarjeta=caido), cuentas=CuentasFalsas())
    with pytest.raises(VerificacionTarjetaFallida) as servicio:
        casos.yapeos.verificar_tarjeta(GERENTE_ID, TARJETA, "654321")

    for mensaje in (clave.value.campos["clave"], servicio.value.mensaje):
        assert "servicio" in mensaje
        assert "BCP" not in mensaje and "celular" not in mensaje.casefold()


def test_no_se_verifica_mientras_se_paga() -> None:
    casos = armar(
        destinos=Destinos(billetera=None, cuenta_bcp=True),
        celular_bcp=CelularBcpFalso(tarjeta=SUYA),
        cuentas=CuentasFalsas(cuenta_bcp(), "654321"),
    )
    casos.yapeos.iniciar(sesion(), DEUDA, 1)

    with pytest.raises(YapeoEnCurso):
        casos.yapeos.verificar_tarjeta(GERENTE_ID, TARJETA, "654321")


def test_sin_servicio_de_pagos_no_se_verifica() -> None:
    casos = armar(celular_bcp=None, cuentas=CuentasFalsas())

    assert casos.yapeos.verificar_tarjeta(GERENTE_ID, TARJETA, "654321") is None


def test_con_la_tarjeta_verificada_se_transfiere_desde_su_cuenta_sin_registrar_cuenta() -> None:
    bcp = CelularBcpFalso()
    casos = armar(
        destinos=Destinos(billetera=None, cuenta_bcp=True),
        celular_bcp=bcp,
        cuentas=CuentasFalsas(origen_tarjeta_=OrigenTarjeta("9091", "654321")),
    )

    assert casos.yapeos.configurado(sesion(), "bcp")
    casos.yapeos.iniciar(sesion(), DEUDA, 1)
    casos.pendientes.pop()()

    assert bcp.origenes == ["9091"]
    assert bcp.transferencias[0][0] == CUENTA_PROVEEDOR
    assert bcp.transferencias[0][2] == "654321"


def test_la_cuenta_registrada_va_antes_que_la_de_la_tarjeta() -> None:
    bcp = CelularBcpFalso()
    casos = armar(
        destinos=Destinos(billetera=None, cuenta_bcp=True),
        celular_bcp=bcp,
        cuentas=CuentasFalsas(
            cuenta_bcp(), "222222", origen_tarjeta_=OrigenTarjeta("9091", "111111")
        ),
    )

    casos.yapeos.iniciar(sesion(), DEUDA, 1)
    casos.pendientes.pop()()

    assert bcp.transferencias[0][2] == "222222"


def test_sin_cuenta_ni_tarjeta_verificada_no_se_transfiere() -> None:
    casos = armar(
        destinos=Destinos(billetera=None, cuenta_bcp=True),
        celular_bcp=CelularBcpFalso(),
        cuentas=CuentasFalsas(),
    )

    assert not casos.yapeos.configurado(sesion(), "bcp")
    with pytest.raises(YapeSinConfigurar):
        casos.yapeos.iniciar(sesion(), DEUDA, 1)


def test_la_cuenta_del_gerente_es_del_bcp_o_del_bbva() -> None:
    for banco in ("BCP", "Banco de Crédito del Perú", "BBVA", "bbva continental"):
        assert banco_del_gerente(banco)
    for banco in ("Interbank", "Scotiabank", "BanBif"):
        assert not banco_del_gerente(banco)


def test_la_cuenta_asociada_en_dolares_no_sirve_para_transferir_en_soles() -> None:
    assert SUYA.cuenta_en_soles
    assert not TarjetaVerificada("1234", "Cuenta Dólares").cuenta_en_soles
    assert not TarjetaVerificada(None, None).cuenta_en_soles


CUENTA_BCP = CuentaBancaria("BCP", TipoCuenta.AHORROS, Moneda.SOLES, "57005570569091")


def test_la_cuenta_del_bcp_se_verifica_por_su_numero_y_su_titular() -> None:
    bcp = CelularBcpFalso(titular_cuentas={"57005570569091": "JOHEL ANDREE VARGAS VILLANUEVA"})
    casos = armar(celular_bcp=bcp, cuentas=CuentasFalsas())
    casos.billeteras.guardadas[GERENTE_ID]["yape"] = ("974772906", CLAVE)

    assert casos.yapeos.verificar_cuenta(GERENTE_ID, CUENTA_BCP, "654321") is True
    assert bcp.verificaciones_cuenta == [("57005570569091", None, "654321", CLAVE)]


def test_una_cuenta_ajena_o_de_otra_banca_no_se_acepta() -> None:
    for titulares in ({}, {"57005570569091": "NICOLAS ROMERO CASTILLO"}):
        casos = armar(
            celular_bcp=CelularBcpFalso(titular_cuentas=titulares), cuentas=CuentasFalsas()
        )
        with pytest.raises(CuentaAjena) as error:
            casos.yapeos.verificar_cuenta(GERENTE_ID, CUENTA_BCP, "654321")
        assert "NICOLAS" not in error.value.mensaje + str(error.value.campos)


def test_una_cuenta_del_bbva_o_sin_servicio_queda_sin_verificar() -> None:
    bcp = CelularBcpFalso()
    bbva = CuentaBancaria("BBVA", TipoCuenta.AHORROS, Moneda.SOLES, "001101230200123456")
    assert (
        armar(celular_bcp=bcp, cuentas=CuentasFalsas()).yapeos.verificar_cuenta(
            GERENTE_ID, bbva, "654321"
        )
        is False
    )
    assert bcp.verificaciones_cuenta == []
    assert armar(celular_bcp=None).yapeos.verificar_cuenta(GERENTE_ID, CUENTA_BCP, "1") is False
