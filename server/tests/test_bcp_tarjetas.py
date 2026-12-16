"""La verificación de la tarjeta del gerente en un BCP simulado, con los árboles leídos en el
celular el 2026-12-15: «Ver todos» → «Mis productos» con las secciones de tarjetas cerradas; el
detalle de la tarjeta de débito con su cuenta asociada y «Ver datos de tarjeta», que pide el Token
Digital («VALIDAR») y muestra número, vencimiento y CVV."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field

import pytest

from app.proveedores.dominio.modelos import TarjetaVerificada
from app.yape.dominio.errores import FalloCelular
from app.yape.infraestructura.bcp import CelularBcp
from tests.test_bcp import CLAVE, ID, PIN, BcpFalso, N, Tiempo

NUMERO = "4111111111114455"
CUENTA = "57005570569091"
OTRA = "4111111111119999"


@dataclass
class Tarjeta:
    numero: str
    vence: str = "12/30"
    cvv: str = "123"
    nombre: str = "Visa clásica"


@dataclass
class BcpConTarjetas(BcpFalso):
    debito: list[Tarjeta] = field(default_factory=lambda: [Tarjeta(NUMERO)])
    # Las cuentas del titular: número y CCI. La sección «Cuentas» está abierta de entrada.
    cuentas: list[tuple[str, str]] = field(
        default_factory=lambda: [(CUENTA, "00257010557056909108")]
    )
    cuenta_elegida: int = 0
    abiertas: set[str] = field(default_factory=set)
    elegida: int = 0
    movistar: bool = False
    calificacion: bool = False
    titular: str = "JOHEL ANDREE VARGAS VILLANUEVA"
    nombre_visible: bool = False
    # Segundos en que el Token no se puede volver a usar (como en el celular: «En 45 segundos
    # estará disponible»). El reloj es el de la prueba.
    recarga_token: float = 0
    reloj: Callable[[], float] = lambda: 0.0
    ultimo_token: float | None = None
    antes_de_esperar: str = ""
    esperas: list[int] = field(default_factory=list)

    def nodos(self) -> list[N]:
        p = self.pantalla
        if p == "inicio":
            return [
                *super().nodos(),
                N("Tus productos"),
                N(
                    "",
                    "Ver todos",
                    clase="Button",
                    limites=(800, 700, 1000, 760),
                    al_tocar=self.ir("productos"),
                ),
            ]
        if p == "productos":
            nodos = [
                N("Mis productos", "Mis productos"),
                N("Cuentas", recurso=f"{ID}tvName", limites=(50, 200, 1000, 240)),
                *(
                    nodo
                    for i, (numero, _cci) in enumerate(self.cuentas)
                    for nodo in (
                        N("Cuenta Digital Soles", recurso=f"{ID}tvTempName"),
                        N(
                            f"**** {numero[-4:]}",
                            recurso=f"{ID}tvTempMaskedId",
                            limites=(50, 250 + i * 40, 600, 285 + i * 40),
                            al_tocar=self._elegir_cuenta(i),
                        ),
                    )
                ),
                N(
                    "Tarjetas de débito",
                    recurso=f"{ID}tvName",
                    limites=(50, 400, 1000, 460),
                    al_tocar=self._abrir("debito"),
                ),
            ]
            if "debito" in self.abiertas:
                for i, t in enumerate(self.debito):
                    y = 480 + i * 100
                    nodos += [
                        N(t.nombre, recurso=f"{ID}tvTempName", limites=(50, y, 600, y + 40)),
                        N(
                            f"**** {t.numero[-4:]}",
                            recurso=f"{ID}tvTempMaskedId",
                            limites=(50, y + 45, 600, y + 90),
                            al_tocar=self._elegir(i),
                        ),
                    ]
            y = 1000
            nodos.append(
                N(
                    "Tarjetas de crédito",
                    recurso=f"{ID}tvName",
                    limites=(50, y, 1000, y + 60),
                    al_tocar=self._abrir("credito"),
                )
            )
            if "credito" in self.abiertas:
                nodos += [
                    N("No cuentas con este producto", recurso=f"{ID}textViewEmptyCardsTitle"),
                    N("Ir a Tarjeta de Crédito", recurso=f"{ID}textViewEmptyCardsLink"),
                ]
            nodos.append(N("Créditos", recurso=f"{ID}tvName", limites=(50, 1500, 1000, 1560)))
            return [*nodos, *self._barra()]
        if p == "configuracion":
            return [
                N("Configuración"),
                N("Andreé", recurso=f"{ID}tvAliasName"),
                N(
                    "Edita tus datos",
                    recurso=f"{ID}tvEditData",
                    limites=(50, 300, 600, 360),
                    al_tocar=self.ir("perfil"),
                ),
                N("Bloquear Tarjeta", recurso=f"{ID}preferencesShortcutTextView"),
                *self._barra(),
            ]
        if p == "perfil":
            palabras = self.titular.split()
            enmascarado = " ".join(w[:2] + "*******" for w in palabras)
            return [
                N("Edita tus datos", "Edita tus datos"),
                N("Andreé", recurso=f"{ID}txtAlias"),
                N(
                    self.titular if self.nombre_visible else enmascarado,
                    recurso=f"{ID}txtNameComplete",
                ),
                N("Tus datos personales", recurso=f"{ID}profileSubTitle"),
                N("Editar", recurso=f"{ID}preferenceProfileEditEmailTextView"),
                N(
                    "Ocultar Datos" if self.nombre_visible else "Ver datos",
                    recurso=f"{ID}preferencesProfileShowDataTextView",
                    limites=(50, 900, 400, 960),
                    al_tocar=self._pedir_token("token_perfil"),
                ),
            ]
        if p == "token_perfil":
            return [
                N("Token Digital", recurso="android:id/alertTitle"),
                N("Esta operación se confirmará con tu Token Digital."),
                N(
                    "VALIDAR",
                    recurso="android:id/button1",
                    clase="Button",
                    limites=(600, 1300, 900, 1400),
                    al_tocar=self._validar("perfil_visible"),
                ),
            ]
        if p == "detalle_cuenta":
            numero, cci = self.cuentas[self.cuenta_elegida]
            return [
                N("Cuentas", "Cuentas"),
                N("Cuenta Digital Soles", recurso=f"{ID}productDetailNameOrAliasAppCompatTextView"),
                N(numero, recurso=f"{ID}productDetailNumberMaskAppCompatTextView"),
                N(f"CCI: {cci}", recurso=f"{ID}productCCINumberTextView"),
                N("Disponible", recurso=f"{ID}productDetailAccountTextView"),
                N("", "Inicio", recurso=f"{ID}product_menu_home_button"),
                N(
                    "",
                    "Configuración",
                    recurso=f"{ID}product_menu_configuration_button",
                    limites=(750, 2200, 1000, 2300),
                    al_tocar=self.ir("configuracion"),
                ),
            ]
        if p == "detalle":
            t = self.debito[self.elegida]
            return [
                N(
                    "Tarjeta de Débito",
                    recurso=f"{ID}fragmentDebitCardToolbarTitleAppCompatTextView",
                ),
                N(t.nombre, recurso=f"{ID}fragmentDebitCardNameAppCompatTextView"),
                N(
                    f"**** {t.numero[-4:]}",
                    recurso=f"{ID}fragmentDebitCardAccountNumberAppCompatTextView",
                ),
                N(
                    "Ver datos de tarjeta",
                    recurso=f"{ID}fragmentDebitCardDisplayDataAppCompatTextView",
                    limites=(50, 700, 600, 760),
                    al_tocar=self._pedir_token("token_tarjeta"),
                ),
                N("", "Cambiar &#10;Clave PIN", recurso=f"{ID}containerConstraintLayout"),
                N("", "Configurar", recurso=f"{ID}containerConstraintLayout"),
                N("Cuentas asociadas"),
                N(
                    "Cuenta Digital Soles",
                    recurso=f"{ID}itemAccountAssociatedContentNameAppCompatTextView",
                ),
                N("**** 9091", recurso=f"{ID}itemAccountAssociatedContentMaskAppCompatTextView"),
                N("S/ 33.27", recurso=f"{ID}itemAccountAssociatedContentAmountAppCompatTextView"),
            ]
        if p == "token_tarjeta":
            nodos = [
                N("Token Digital", recurso="android:id/alertTitle"),
                N(
                    "Esta operación se confirmará con tu Token Digital.",
                    recurso="android:id/message",
                ),
                N(
                    "CANCELAR",
                    recurso="android:id/button2",
                    clase="Button",
                    limites=(300, 1300, 500, 1400),
                    al_tocar=self.ir("detalle"),
                ),
                N(
                    "VALIDAR",
                    recurso="android:id/button1",
                    clase="Button",
                    limites=(600, 1300, 900, 1400),
                    al_tocar=self._validar("datos"),
                ),
            ]
            if self.movistar:
                nodos += [
                    N("movistar", recurso="android:id/alertTitle", paquete="com.android.stk"),
                    N(
                        "¡Solo por tiempo limitado! Pulsa ACEPTAR para COMPRAR.",
                        recurso="android:id/message",
                        paquete="com.android.stk",
                    ),
                    N(
                        "Cancelar",
                        recurso="android:id/button2",
                        clase="Button",
                        limites=(100, 1800, 400, 1900),
                        al_tocar=self._sin_movistar,
                        paquete="com.android.stk",
                    ),
                    N(
                        "Aceptar",
                        recurso="android:id/button1",
                        clase="Button",
                        limites=(600, 1800, 900, 1900),
                        al_tocar=self._comprar,
                        paquete="com.android.stk",
                    ),
                ]
            return nodos
        if p == "datos":
            t = self.debito[self.elegida]
            n = t.numero
            return [
                N(
                    "Datos de Tarjeta",
                    recurso=f"{ID}fragmentDebitCardDetailToolbarTitleAppCompatTextView",
                ),
                N(t.nombre, recurso=f"{ID}layoutDebitCardDetailCVVPhysicalTopConstraintLayout"),
                N(
                    f"{n[:4]} {n[4:8]} {n[8:12]} {n[12:]}",
                    recurso=f"{ID}layoutDebitCardAccountNumberAppCompatTextView",
                ),
                N("VENCE&#10;FIN DE", recurso=f"{ID}lblCardExpirationDate"),
                N(t.vence, recurso=f"{ID}tvCardExpirationDate"),
                N("CÓDIGO&#10;CVV", recurso=f"{ID}lblCardCVV"),
                N(t.cvv, recurso=f"{ID}tvCardCVV"),
                N("Copiar número de tarjeta", recurso=f"{ID}textView"),
            ]
        if p == "espera_token":
            restante = self._restante()
            return [
                N(
                    "Espera un poco más para utilizar tu Token Digital",
                    recurso="android:id/alertTitle",
                ),
                N(f"En {restante} segundos estará disponible", recurso="android:id/message"),
                N(
                    "ACEPTAR",
                    recurso="android:id/button1",
                    clase="Button",
                    limites=(600, 1300, 900, 1400),
                    al_tocar=self.ir(self.antes_de_esperar),
                ),
            ]
        return super().nodos()

    def _restante(self) -> int:
        if self.ultimo_token is None:
            return 0
        return max(0, int(self.recarga_token - (self.reloj() - self.ultimo_token) + 0.999))

    def _pedir_token(self, dialogo: str):  # type: ignore[no-untyped-def]
        def pedir() -> None:
            if self._restante() > 0:
                self.esperas.append(self._restante())
                self.antes_de_esperar = self.pantalla
                self.pantalla = "espera_token"
            else:
                self.pantalla = dialogo

        return pedir

    def _validar(self, despues: str):  # type: ignore[no-untyped-def]
        def validar() -> None:
            self.ultimo_token = self.reloj()
            if despues == "perfil_visible":
                self._mostrar_nombre()
            else:
                self.pantalla = despues

        return validar

    def _abrir(self, seccion: str):  # type: ignore[no-untyped-def]
        def abrir() -> None:
            self.abiertas ^= {seccion}

        return abrir

    def _elegir_cuenta(self, indice: int):  # type: ignore[no-untyped-def]
        def elegir() -> None:
            self.cuenta_elegida = indice
            self.pantalla = "detalle_cuenta"

        return elegir

    def _elegir(self, indice: int):  # type: ignore[no-untyped-def]
        def elegir() -> None:
            self.elegida = indice
            self.pantalla = "detalle"

        return elegir

    def _barra(self) -> list[N]:
        return [
            N("", "Inicio", recurso=f"{ID}home_main", limites=(0, 2200, 250, 2300)),
            N(
                "",
                "Configuración",
                recurso=f"{ID}home_configuration",
                limites=(750, 2200, 1000, 2300),
                al_tocar=self.ir("configuracion"),
            ),
        ]

    def _mostrar_nombre(self) -> None:
        self.nombre_visible = True
        self.pantalla = "perfil"

    def _sin_movistar(self) -> None:
        self.movistar = False

    def _comprar(self) -> None:
        raise AssertionError("Se aceptó la compra del operador")

    def __call__(self, comando: Sequence[str], espera: float) -> bytes:
        a = list(comando[1:])
        if a[:4] == ["shell", "input", "keyevent", "KEYCODE_BACK"]:
            self.pantalla = {
                "datos": "detalle",
                "detalle": "productos",
                "detalle_cuenta": "productos",
            }.get(self.pantalla, self.pantalla)
            return b""
        return super().__call__(comando, espera)


def verificar(
    bcp: BcpConTarjetas, numero: str = NUMERO, vence: tuple[int, int] = (12, 2030), cvv: str = "123"
) -> TarjetaVerificada | None:
    tiempo = Tiempo()
    bcp.reloj = tiempo.reloj
    celular = CelularBcp(ejecutor=bcp, pausa=tiempo.pausa, reloj=tiempo.reloj)
    return celular.verificar_tarjeta(numero, vence[0], vence[1], cvv, CLAVE, PIN)


def test_verifica_la_tarjeta_y_trae_su_cuenta_asociada() -> None:
    bcp = BcpConTarjetas()

    assert verificar(bcp) == TarjetaVerificada(
        "9091", "Cuenta Digital Soles", "JOHEL ANDREE VARGAS VILLANUEVA"
    )
    assert bcp.abiertas == {"debito", "credito"}
    # Un Token para los datos de la tarjeta y otro para el nombre del titular.
    assert bcp.tocados.count("VALIDAR") == 2
    # Nada de lo que cambia la tarjeta ni ofertas; y el BCP queda cerrado.
    assert not {"Configurar", "Ir a Tarjeta de Crédito", "Copiar número de tarjeta"} & set(
        bcp.tocados
    )
    assert bcp.cerrado


def test_si_ninguna_termina_igual_no_entra_a_ninguna() -> None:
    bcp = BcpConTarjetas()

    assert verificar(bcp, numero=OTRA) is None
    assert "Ver datos de tarjeta" not in bcp.tocados
    assert "Edita tus datos" not in bcp.tocados
    assert bcp.cerrado


@pytest.mark.parametrize(
    ("vence", "cvv"), [((12, 2030), "999"), ((11, 2030), "123"), ((12, 2031), "123")]
)
def test_si_termina_igual_pero_los_datos_no_coinciden_no_es_suya(
    vence: tuple[int, int], cvv: str
) -> None:
    bcp = BcpConTarjetas()

    assert verificar(bcp, vence=vence, cvv=cvv) is None
    # Sin la tarjeta no hace falta el titular.
    assert "Edita tus datos" not in bcp.tocados
    assert bcp.cerrado


def test_con_dos_tarjetas_que_terminan_igual_revisa_una_por_una() -> None:
    bcp = BcpConTarjetas(debito=[Tarjeta("5111111111114455"), Tarjeta(NUMERO)])

    verificada = verificar(bcp)
    assert verificada is not None and verificada.cuenta_ultimos == "9091"
    assert bcp.tocados.count("VALIDAR") == 3
    assert bcp.elegida == 1


def test_si_el_token_se_acaba_de_usar_espera_lo_que_dice_el_bcp_y_vuelve_a_pedirlo() -> None:
    # Como en el celular: tras ver la tarjeta, el Token tarda en estar disponible para el nombre.
    bcp = BcpConTarjetas(recarga_token=150)

    verificada = verificar(bcp)

    assert verificada is not None
    assert verificada.titular == "JOHEL ANDREE VARGAS VILLANUEVA"
    assert len(bcp.esperas) == 1 and 0 < bcp.esperas[0] <= 150
    assert bcp.tocados.count("ACEPTAR") == 1
    assert bcp.tocados.count("VALIDAR") == 2


def test_si_el_token_nunca_se_libera_se_detiene() -> None:
    bcp = BcpConTarjetas(recarga_token=10_000)
    bcp.ultimo_token = 0.0

    with pytest.raises(FalloCelular) as error:
        verificar(bcp)
    assert error.value.codigo == "TOKEN_NO_DISPONIBLE"
    assert bcp.cerrado


def test_cancela_la_oferta_del_operador_sin_comprar() -> None:
    bcp = BcpConTarjetas(movistar=True)

    assert verificar(bcp) is not None
    assert "Cancelar" in bcp.tocados


def test_sin_pin_del_gerente_desbloquea_con_el_pin_del_celular() -> None:
    bcp = BcpConTarjetas()
    tiempo = Tiempo()
    celular = CelularBcp(ejecutor=bcp, pausa=tiempo.pausa, reloj=tiempo.reloj, pin_respaldo=PIN)
    usados: list[str] = []
    preparar = celular._preparar
    celular._preparar = lambda pin, paquete: (usados.append(pin), preparar(pin, paquete))[1]  # type: ignore[method-assign]

    assert celular.verificar_tarjeta(NUMERO, 12, 2030, "123", CLAVE, "") is not None
    assert usados == [PIN]


def test_si_la_clave_no_entra_no_la_reintenta_y_cierra_el_bcp() -> None:
    bcp = BcpConTarjetas(clave_correcta=False)

    with pytest.raises(FalloCelular) as error:
        verificar(bcp)
    assert error.value.codigo == "CLAVE_RECHAZADA"
    assert bcp.intentos_clave == 1
    assert bcp.cerrado


def verificar_cuenta(
    bcp: BcpConTarjetas, numero: str = CUENTA, cci: str | None = None
) -> str | None:
    tiempo = Tiempo()
    bcp.reloj = tiempo.reloj
    celular = CelularBcp(ejecutor=bcp, pausa=tiempo.pausa, reloj=tiempo.reloj)
    return celular.verificar_cuenta(numero, cci, CLAVE, PIN)


def test_la_cuenta_se_reconoce_por_su_numero_completo_y_trae_al_titular() -> None:
    bcp = BcpConTarjetas()

    assert verificar_cuenta(bcp, "570-05570569-0-91", "00257010557056909108") == (
        "JOHEL ANDREE VARGAS VILLANUEVA"
    )
    # El número y el CCI se ven sin Token; el Token solo para el nombre.
    assert bcp.tocados.count("VALIDAR") == 1
    assert bcp.cerrado


def test_una_cuenta_que_no_esta_no_lee_el_titular() -> None:
    otra_terminacion = BcpConTarjetas()
    assert verificar_cuenta(otra_terminacion, "19312345678055") is None
    assert "Edita tus datos" not in otra_terminacion.tocados

    # Termina igual, pero el número completo es otro.
    mismo_final = BcpConTarjetas()
    assert verificar_cuenta(mismo_final, "19100000009091") is None
    assert "Edita tus datos" not in mismo_final.tocados
    # Mismo número, CCI distinto.
    otro_cci = BcpConTarjetas()
    assert verificar_cuenta(otro_cci, CUENTA, "00200000000000000000") is None


def test_una_cuenta_que_termina_como_la_tarjeta_no_se_confunde_con_ella() -> None:
    bcp = BcpConTarjetas(cuentas=[("57005570564455", "00257010557056445508")])

    verificada = verificar(bcp)

    assert verificada is not None and verificada.cuenta_ultimos == "9091"
    # Solo se tocó la tarjeta «**** 4455», no la cuenta que termina igual.
    assert bcp.tocados.count("**** 4455") == 1
