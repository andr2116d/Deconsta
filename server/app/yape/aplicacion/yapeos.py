"""Casos de uso de Pagar con Yape, Plin o transferencia BCP.

El gerente registra sus billeteras digitales (Yape, Plin, cada una con su clave) y nada más: no
yapea. Quien paga es la asistente, con el celular y la cuenta de Yape del gerente. Un yapeo tarda lo
que tarda Yape (medio minuto o más), así que corre en un hilo aparte y el navegador consulta por
dónde va. Los yapeos viven en la memoria de la API: esto solo corre en la PC del gerente, con un
solo proceso.

Al terminar, la constancia se sube como el voucher de la cuota con el mismo caso de uso que usa el
navegador y se analiza como cualquier otro. Luego la asistente registra el pago del yapeo: queda
confirmado, porque el yapeo lo hizo Deconsta mismo.
"""

import logging
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from decimal import Decimal
from uuid import UUID, uuid4

from app.acceso.aplicacion.autenticar import SesionActiva
from app.acceso.dominio.errores import SinPermiso
from app.acceso.dominio.modelos import Rol
from app.acceso.dominio.puertos import Reloj
from app.categorias.aplicacion.categorias import espacio_de
from app.pagos.aplicacion.pagos import (
    ConsultarComprobante,
    PagoConDetalle,
    RegistrarPago,
    SubirComprobante,
)
from app.pagos.dominio.modelos import EstadoComprobante, Proposito
from app.proveedores.dominio.errores import (
    CuentaAjena,
    DatosCuentaInvalidos,
    DatosTarjetaInvalidos,
    TarjetaAjena,
    VerificacionCuentaFallida,
    VerificacionTarjetaFallida,
)
from app.proveedores.dominio.modelos import (
    Billetera,
    CuentaBancaria,
    DatosTarjeta,
    Moneda,
    TarjetaVerificada,
    es_bcp,
    validar_billetera,
)
from app.yape.dominio.errores import (
    MOTIVOS_VISIBLES,
    BilleteraNoRegistrada,
    CuentaPropia,
    CuotaYaYapeada,
    DatosBilleteraInvalidos,
    FalloCelular,
    RegistroPagosBloqueado,
    VerificacionFallida,
    YapeNoDisponible,
    YapeoEnCurso,
    YapeoNoEncontrado,
    YapeoSinPago,
    YapeSinConfigurar,
)
from app.yape.dominio.modelos import (
    BilleteraGuardada,
    Constancia,
    Destino,
    Envio,
    Paso,
    Yapeo,
    clave_valida,
    titular_coincide,
)
from app.yape.dominio.puertos import (
    Billeteras,
    BuscadorDestinos,
    CelularBcp,
    CelularPlin,
    CelularYape,
    CuentasBanco,
    NombresGerente,
    VerificadorBilleteras,
)

logger = logging.getLogger(__name__)

Lanzador = Callable[[Callable[[], None]], None]
# Hace el pago en el celular, avisando cada paso, y devuelve la constancia.
Pagador = Callable[[Callable[[Paso], None]], Constancia]


def en_hilo(tarea: Callable[[], None]) -> None:
    threading.Thread(target=tarea, name="yapeo", daemon=True).start()


# Si el proveedor tiene cuenta y billetera: hasta este importe se paga por su billetera; lo que
# pasa de aquí, por transferencia.
LIMITE_BILLETERA = Decimal("10")


# Lo que ve quien paga cuando el pago se detiene por un motivo del pago: genérico, sin el medio.
SIN_ENVIO = "El pago no se pudo completar. No se envió dinero: inténtalo otra vez en un momento."
DESTINO_INVALIDO = (
    "No se pudo pagar a los datos de pago del proveedor. No se envió dinero: revisa sus datos."
)
MENSAJES_VISIBLES = {
    "SALDO_INSUFICIENTE": "No hay saldo suficiente para este pago. No se envió dinero.",
    "LIMITE_EXCEDIDO": "El pago supera el límite permitido. No se envió dinero.",
    "SUPERA_LIMITE_YAPE": "El pago supera el límite permitido. No se envió dinero.",
    "CLAVE_RECHAZADA": (
        "No se aceptó la clave configurada. No se envió dinero: pídele a tu gerente que la revise."
    ),
    "TITULAR_NO_COINCIDE": DESTINO_INVALIDO,
    "CUENTA_DESTINO_INVALIDA": DESTINO_INVALIDO,
    "NUMERO_NO_ENCONTRADO": DESTINO_INVALIDO,
    "NUMERO_NO_ESCRITO": (
        "No se pudo escribir el número del proveedor. No se envió dinero: inténtalo otra vez."
    ),
    "NUMERO_SIN_YAPE": DESTINO_INVALIDO,
    "SIN_ENTIDAD_DESTINO": DESTINO_INVALIDO,
    "ORIGEN_NO_COINCIDE": "No se pudo usar la cuenta de origen. No se envió dinero.",
    "PLIN_CON_COMISION": "El pago tenía una comisión y se detuvo. No se envió dinero.",
}


class Yapeos:
    """Todos los casos de uso comparten el registro de yapeos y el candado del celular."""

    def __init__(
        self,
        celular: CelularYape | None,
        destinos: BuscadorDestinos,
        billeteras: Billeteras,
        subir_comprobante: SubirComprobante,
        consultar_comprobante: ConsultarComprobante,
        registrar_pago: RegistrarPago,
        reloj: Reloj,
        *,
        celular_plin: CelularPlin | None = None,
        celular_bcp: CelularBcp | None = None,
        cuentas: CuentasBanco | None = None,
        verificador: VerificadorBilleteras | None = None,
        nombres: NombresGerente | None = None,
        lanzar: Lanzador = en_hilo,
        modo_prueba: Callable[[UUID], bool] | None = None,
    ) -> None:
        # En modo prueba (app.reglas.aplicacion.modo_prueba) no se comprueba que los medios del
        # gerente sean suyos ni a nombre de quién está la cuenta del proveedor.
        self._modo_prueba = modo_prueba or (lambda _gerente_id: False)
        # Con el celular de pagos, cada billetera nueva se verifica en Sip antes de guardarse.
        self._verificador = verificador
        self._nombres = nombres
        self._verificando = False
        self._celular = celular
        # Plin, desde el banco del gerente (BBVA), en el mismo celular.
        self._celular_plin = celular_plin
        # Transferencias a cuentas del BCP, desde la cuenta del BCP del gerente.
        self._celular_bcp = celular_bcp
        self._cuentas = cuentas
        self._destinos = destinos
        self._billeteras = billeteras
        self._subir = subir_comprobante
        self._consultar_comprobante = consultar_comprobante
        self._registrar_pago = registrar_pago
        self._reloj = reloj
        self._lanzar = lanzar
        self._candado = threading.Lock()
        self._yapeos: dict[UUID, Yapeo] = {}
        # El pago que dejó cada yapeo, registrado al terminar.
        self._registrados: dict[UUID, PagoConDetalle] = {}

    # Las billeteras, solo el gerente

    def _gerente(self, sesion: SesionActiva) -> UUID:
        if sesion.usuario.rol is not Rol.GERENTE:
            raise SinPermiso()
        return sesion.usuario.id

    def billeteras(self, sesion: SesionActiva) -> list[BilleteraGuardada]:
        return self._billeteras.listar(self._gerente(sesion))

    def guardar_billetera(
        self, sesion: SesionActiva, datos: dict[str, object]
    ) -> list[BilleteraGuardada]:
        """Una billetera por tipo: registrarla otra vez la reemplaza. Cada una necesita su clave
        la primera vez; después, sin clave, se conserva la guardada."""
        gerente_id = self._gerente(sesion)
        errores: dict[str, str] = {}
        billetera = validar_billetera(datos, errores)
        clave = str(datos.get("clave") or "").strip() or None
        if billetera:
            nombre = "Yape" if billetera.tipo is Billetera.YAPE else "Plin"
            if clave is not None and not clave_valida(clave, billetera.tipo.value):
                errores["clave"] = (
                    "La clave de Yape son 6 dígitos."
                    if billetera.tipo is Billetera.YAPE
                    else "La clave de Plin tiene de 4 a 20 caracteres, sin espacios."
                )
            elif clave is None and self._billeteras.clave(gerente_id, billetera.tipo.value) is None:
                errores["clave"] = f"Escribe la clave con la que entras a {nombre}."
        if errores or billetera is None:
            raise DatosBilleteraInvalidos(campos=errores)
        anterior = next(
            (b for b in self._billeteras.listar(gerente_id) if b.tipo == billetera.tipo.value),
            None,
        )
        if anterior is None or anterior.numero != billetera.numero:
            self._verificar(gerente_id, billetera.tipo.value, billetera.numero, clave)
        self._billeteras.guardar(
            gerente_id, billetera.tipo.value, billetera.numero, clave, self._reloj()
        )
        return self._billeteras.listar(gerente_id)

    def _verificar(self, gerente_id: UUID, tipo: str, numero: str, clave: str | None) -> None:
        """Que el celular tenga esa billetera y esté a nombre del gerente (nombres y apellidos de
        Mis datos), según Sip. Sin el celular de pagos (Pagar con Yape apagado) no se verifica:
        tampoco se puede pagar con ella. El celular hace una cosa a la vez."""
        if self._verificador is None or self._nombres is None or self._modo_prueba(gerente_id):
            return
        nombre = self._nombres.nombre_completo(gerente_id)
        if not nombre:
            raise VerificacionFallida("Completa tus nombres y apellidos en Mis datos.")
        # El PIN del celular es la clave de Yape del gerente.
        pin = (clave if tipo == "yape" else None) or self._billeteras.clave(gerente_id, "yape")
        with self._celular_libre():
            try:
                resultado = self._verificador.titular_de(numero, pin or "")
            except FalloCelular as error:
                logger.warning("Verificación de billetera detenida: %s", error.codigo)
                raise VerificacionFallida() from error
        medio = "Yape" if tipo == "yape" else "Plin"
        if resultado.nombre is None:
            raise DatosBilleteraInvalidos(
                campos={"numero": "Ese número no tiene ninguna billetera digital. Verifícalo."}
            )
        if not any(d.casefold() == tipo for d in resultado.destinos):
            raise DatosBilleteraInvalidos(
                campos={"numero": f"Ese número no tiene {medio}. Verifícalo."}
            )
        if not titular_coincide(resultado.nombre, (nombre,)):
            raise DatosBilleteraInvalidos(
                campos={
                    "numero": f"Ese número no está registrado a un {medio} a tu nombre. "
                    "Verifica el número."
                }
            )

    @contextmanager
    def _celular_libre(self) -> Iterator[None]:
        """El celular hace una cosa a la vez: una verificación no empieza durante un pago ni
        durante otra verificación."""
        with self._candado:
            if self._verificando or any(not y.terminado for y in self._yapeos.values()):
                raise YapeoEnCurso(
                    "Estamos procesando un pago. Espera a que termine e inténtalo otra vez."
                )
            self._verificando = True
        try:
            yield
        finally:
            self._verificando = False

    def verificar_tarjeta(
        self, gerente_id: UUID, tarjeta: DatosTarjeta, clave: str | None
    ) -> TarjetaVerificada | None:
        """Que la tarjeta esté entre las del gerente en su banca por internet (hoy, el BCP), con
        el mismo número, vencimiento y código, y que el titular de esa banca sea el gerente (sus
        nombres y apellidos de Mis datos). Sin el celular de pagos no se verifica. Lo que ve
        el gerente nunca nombra al banco ni al celular: solo «el servicio»."""
        celular_bcp = self._celular_bcp
        if celular_bcp is None or self._modo_prueba(gerente_id):
            return None
        cuenta = self._cuentas.cuenta(gerente_id) if self._cuentas else None
        clave = (
            clave
            or (self._cuentas.clave_tarjeta(gerente_id) if self._cuentas else None)
            or (
                self._cuentas.clave(gerente_id)
                if self._cuentas and cuenta is not None and es_bcp(cuenta.banco)
                else None
            )
        )
        if clave is None:
            raise DatosTarjetaInvalidos(
                campos={"clave": "Escribe la clave con la que entras a tu banca por internet."}
            )
        nombre = self._nombres.nombre_completo(gerente_id) if self._nombres else None
        if not nombre:
            raise VerificacionTarjetaFallida("Completa tus nombres y apellidos en Mis datos.")
        pin = self._billeteras.clave(gerente_id, "yape") or ""
        with self._celular_libre():
            try:
                verificada = celular_bcp.verificar_tarjeta(
                    tarjeta.numero, tarjeta.vence_mes, tarjeta.vence_anio, tarjeta.cvv, clave, pin
                )
            except FalloCelular as error:
                logger.warning("Verificación de tarjeta detenida: %s", error.codigo)
                if error.codigo == "CLAVE_RECHAZADA":
                    raise DatosTarjetaInvalidos(
                        campos={
                            "clave": "El servicio no aceptó tu clave de internet. Revísala; no la "
                            "volvimos a intentar para que no se bloquee."
                        }
                    ) from error
                raise VerificacionTarjetaFallida() from error
        # La tarjeta está en esa banca, y la banca debe ser del gerente: su titular, el de Mis
        # datos. No se dice a nombre de quién está.
        if verificada is None or not titular_coincide(verificada.titular or "", (nombre,)):
            raise TarjetaAjena()
        return TarjetaVerificada(verificada.cuenta_ultimos, verificada.cuenta_nombre)

    def verificar_cuenta(self, gerente_id: UUID, cuenta: CuentaBancaria, clave: str | None) -> bool:
        """Que la cuenta del BCP esté entre las del gerente en su banca, por su número (y su CCI)
        y que el titular de esa banca sea el gerente. Solo el BCP; sin el celular de pagos, False
        (queda sin verificar). Como con la tarjeta, nunca se nombra al banco ni al celular."""
        celular_bcp = self._celular_bcp
        if celular_bcp is None or not es_bcp(cuenta.banco) or self._modo_prueba(gerente_id):
            return False
        guardada = self._cuentas.cuenta(gerente_id) if self._cuentas else None
        clave = (
            clave
            or (
                self._cuentas.clave(gerente_id)
                if self._cuentas and guardada is not None and es_bcp(guardada.banco)
                else None
            )
            or (self._cuentas.clave_tarjeta(gerente_id) if self._cuentas else None)
        )
        if clave is None:
            raise DatosCuentaInvalidos(
                campos={"clave": "Escribe la clave con la que entras a tu banca por internet."}
            )
        nombre = self._nombres.nombre_completo(gerente_id) if self._nombres else None
        if not nombre:
            raise VerificacionCuentaFallida("Completa tus nombres y apellidos en Mis datos.")
        pin = self._billeteras.clave(gerente_id, "yape") or ""
        with self._celular_libre():
            try:
                titular = celular_bcp.verificar_cuenta(cuenta.numero, cuenta.cci, clave, pin)
            except FalloCelular as error:
                logger.warning("Verificación de cuenta detenida: %s", error.codigo)
                if error.codigo == "CLAVE_RECHAZADA":
                    raise DatosCuentaInvalidos(
                        campos={
                            "clave": "El servicio no aceptó tu clave de internet. Revísala; no la "
                            "volvimos a intentar para que no se bloquee."
                        }
                    ) from error
                raise VerificacionCuentaFallida() from error
        if titular is None or not titular_coincide(titular, (nombre,)):
            raise CuentaAjena()
        return True

    def quitar_billetera(self, sesion: SesionActiva, tipo: str) -> None:
        if not self._billeteras.quitar(self._gerente(sesion), tipo):
            raise BilleteraNoRegistrada()

    # El yapeo, solo la asistente

    @property
    def habilitado(self) -> bool:
        return self._celular is not None

    def _asistente(self, sesion: SesionActiva) -> CelularYape:
        if self._celular is None:
            raise YapeNoDisponible()
        if sesion.usuario.rol is not Rol.ASISTENTE:
            raise SinPermiso()
        return self._celular

    def conectado(self, sesion: SesionActiva) -> bool:
        return self._asistente(sesion).conectado()

    def configurado(self, sesion: SesionActiva, billetera: str = "yape") -> bool:
        """Si el gerente registró ese medio con su clave (y en esta PC se puede pagar con él)."""
        self._asistente(sesion)
        return self._configurado(espacio_de(sesion), billetera)

    def _solo_tarjeta(self, gerente_id: UUID) -> bool:
        """En modo prueba basta la tarjeta del gerente, aunque no esté verificada: el servicio de
        pagos entra a la banca y a Yape con la clave que tiene configurada."""
        return (
            self._modo_prueba(gerente_id)
            and self._cuentas is not None
            and self._cuentas.tarjeta_registrada(gerente_id)
        )

    def _configurado(self, gerente_id: UUID, medio: str) -> bool:
        if medio == "bcp":
            if self._celular_bcp is None or self._cuentas is None:
                return False
            return self._origen_bcp(gerente_id) is not None
        if medio == "plin" and self._celular_plin is None:
            return False
        if medio == "yape" and self._solo_tarjeta(gerente_id):
            return True
        return self._billeteras.clave(gerente_id, medio) is not None

    def _elegir(self, gerente_id: UUID, deuda_id: UUID, cuota: int | None) -> Destino:
        """El primer medio del proveedor que el gerente configuró; si no configuró ninguno, el
        primero, para decir qué falta. Si el proveedor tiene cuenta y billetera, lo que pasa de
        LIMITE_BILLETERA va por transferencia y lo demás por su billetera."""
        opciones = self._destinos.destinos(gerente_id, deuda_id, cuota)
        if opciones and opciones[0].importe > LIMITE_BILLETERA:
            opciones = sorted(opciones, key=lambda d: d.billetera != "bcp")
        configurados = (d for d in opciones if self._configurado(gerente_id, d.billetera))
        return next(configurados, opciones[0])

    def destino(self, sesion: SesionActiva, deuda_id: UUID, cuota: int | None) -> Destino:
        self._asistente(sesion)
        return self._elegir(espacio_de(sesion), deuda_id, cuota)

    def iniciar(self, sesion: SesionActiva, deuda_id: UUID, cuota: int) -> Yapeo:
        celular = self._asistente(sesion)
        gerente_id = espacio_de(sesion)
        destino = self._elegir(gerente_id, deuda_id, cuota)
        pagar = self._pago(celular, gerente_id, destino)
        if self._destinos.registro_bloqueado(sesion.usuario.id):
            raise RegistroPagosBloqueado()
        with self._candado:
            if self._verificando or any(not y.terminado for y in self._yapeos.values()):
                raise YapeoEnCurso()
            if any(
                (y.gerente_id, y.destino.deuda_id, y.destino.cuota)
                == (gerente_id, deuda_id, destino.cuota)
                and y.envio is not Envio.NO
                for y in self._yapeos.values()
            ):
                raise CuotaYaYapeada()
            yapeo = Yapeo(
                id=uuid4(),
                gerente_id=gerente_id,
                usuario_id=sesion.usuario.id,
                destino=destino,
                iniciado_en=self._reloj(),
            )
            self._yapeos[yapeo.id] = yapeo
        self._lanzar(lambda: self._correr(pagar, sesion, yapeo))
        return yapeo

    def _pago(self, celular: CelularYape, gerente_id: UUID, destino: Destino) -> Pagador:
        """Con qué se paga, según la billetera del proveedor: Yape con la app de Yape; Plin desde
        el banco del gerente, eligiendo Plin como entidad de destino. El PIN del celular es la
        clave de Yape del gerente."""
        clave_yape = self._billeteras.clave(gerente_id, "yape")
        if destino.billetera == "bcp":
            return self._transferencia(gerente_id, destino, clave_yape or "")
        if destino.billetera == "plin":
            clave_plin = self._billeteras.clave(gerente_id, "plin")
            celular_plin = self._celular_plin
            if clave_plin is None or celular_plin is None:
                raise YapeSinConfigurar()
            pin = clave_yape or ""
            return lambda avance: celular_plin.plinear(
                destino.numero, destino.importe, "Plin", clave_plin, pin, avance
            )
        if clave_yape is None and not self._solo_tarjeta(gerente_id):
            raise YapeSinConfigurar()
        # Vacía, en modo prueba: el servicio de pagos usa la clave que tiene configurada.
        clave = clave_yape or ""
        return lambda avance: celular.yapear(destino.numero, destino.importe, clave, avance)

    @staticmethod
    def _mensaje(error: FalloCelular | None, yapeo: Yapeo) -> str:
        """Lo que ve quien paga: el motivo del banco si es del pago (saldo, titular…); si no, lo
        que pasó con el dinero, sin detalles de cómo se hace el pago."""
        if error is not None and error.codigo in MOTIVOS_VISIBLES:
            # El motivo, pero sin nombrar el banco, la app ni datos del destino.
            return MENSAJES_VISIBLES.get(error.codigo, SIN_ENVIO)
        if yapeo.envio is Envio.SI:
            return (
                "El pago se realizó, pero no pudimos obtener su constancia. Pídesela a tu gerente "
                "y súbela como voucher."
            )
        if yapeo.envio is Envio.EN_DUDA:
            return (
                "No pudimos confirmar si el pago se realizó. Pídele a tu gerente que revise sus "
                "movimientos antes de volver a pagar esta cuota."
            )
        return (
            "El servicio de pagos no pudo completar el pago. No se envió dinero: inténtalo otra "
            "vez en un momento."
        )

    def _origen_bcp(self, gerente_id: UUID) -> tuple[str, str] | None:
        """De dónde sale una transferencia BCP y con qué clave: la cuenta del BCP en soles que
        registró el gerente o, si no registró ninguna, la asociada a su tarjeta verificada. Cada
        medio sirve por sí solo."""
        if self._cuentas is None:
            return None
        cuenta = self._cuentas.cuenta(gerente_id)
        clave = self._cuentas.clave(gerente_id)
        if (
            cuenta is not None
            and clave is not None
            and es_bcp(cuenta.banco)
            and cuenta.moneda is Moneda.SOLES
        ):
            return cuenta.numero, clave
        tarjeta = self._cuentas.origen_tarjeta(gerente_id)
        if tarjeta:
            return tarjeta.cuenta_ultimos, tarjeta.clave
        if self._solo_tarjeta(gerente_id):
            # Sin origen: sale de la cuenta que proponga el BCP; sin clave: la del servicio.
            return "", self._cuentas.clave_tarjeta(gerente_id) or ""
        return None

    def _transferencia(self, gerente_id: UUID, destino: Destino, pin: str) -> Pagador:
        """A terceros BCP: de la cuenta del gerente en soles a la del proveedor."""
        celular_bcp = self._celular_bcp
        elegido = self._origen_bcp(gerente_id)
        if celular_bcp is None or elegido is None:
            raise YapeSinConfigurar()
        origen, clave = elegido
        if origen and origen == destino.numero:
            raise CuentaPropia()
        # En modo prueba se transfiere sin comprobar a nombre de quién está la cuenta.
        titulares = () if self._modo_prueba(gerente_id) else destino.titulares
        return lambda avance: celular_bcp.transferir(
            destino.numero, destino.importe, titulares, origen, clave, pin, avance
        )

    def consultar(self, sesion: SesionActiva, yapeo_id: UUID) -> Yapeo:
        """Lo ve quien lo empezó."""
        self._asistente(sesion)
        yapeo = self._yapeos.get(yapeo_id)
        if yapeo is None or yapeo.usuario_id != sesion.usuario.id:
            raise YapeoNoEncontrado()
        return yapeo

    def captura(self, sesion: SesionActiva, yapeo_id: UUID) -> bytes:
        yapeo = self.consultar(sesion, yapeo_id)
        if yapeo.captura is None:
            raise YapeoNoEncontrado("Este yapeo no tiene una constancia por descargar.")
        return yapeo.captura

    def registrar_pago(self, sesion: SesionActiva, yapeo_id: UUID) -> PagoConDetalle:
        """El pago de la cuota con la constancia del yapeo, confirmado. Si la revisión no aceptó la
        captura (o aún no la leyó), se registra igual y lo dice: el dinero salió y Deconsta vio la
        constancia. Si ya se registró al terminar el yapeo, devuelve ese mismo pago."""
        yapeo = self.consultar(sesion, yapeo_id)
        if (registrado := self._registrados.get(yapeo.id)) is not None:
            return registrado
        return self._registrar(sesion, yapeo)

    def _registrar(self, sesion: SesionActiva, yapeo: Yapeo) -> PagoConDetalle:
        if yapeo.envio is not Envio.SI or yapeo.comprobante_id is None:
            raise YapeoSinPago()
        comprobante = self._consultar_comprobante.ejecutar(sesion, yapeo.comprobante_id)
        leido = (
            comprobante.comprobante.estado is EstadoComprobante.LISTO
            and comprobante.comprobante.datos is not None
        )
        pago = self._registrar_pago.ejecutar(
            sesion,
            yapeo.destino.deuda_id,
            yapeo.destino.cuota,
            [yapeo.comprobante_id],
            omitir_verificacion=not leido,
            por_yapeo=True,
            medio=yapeo.destino.medio,
        )
        yapeo.pago_id = pago.pago.id
        self._registrados[yapeo.id] = pago
        return pago

    def _correr(self, pagar: Pagador, sesion: SesionActiva, yapeo: Yapeo) -> None:
        destino = yapeo.destino

        def avance(paso: Paso) -> None:
            yapeo.paso = paso
            if paso is Paso.ENVIANDO:
                # Desde aquí, si algo falla sin constancia, el dinero pudo salir.
                yapeo.envio = Envio.EN_DUDA

        try:
            constancia = pagar(avance)
        except FalloCelular as error:
            if yapeo.paso is Paso.CONSTANCIA:
                # La app ya mostró el pago hecho: lo que falló fue traer la constancia.
                yapeo.envio = Envio.SI
            elif not error.en_duda:
                yapeo.envio = Envio.NO
            yapeo.fallar(error.codigo, self._mensaje(error, yapeo), self._reloj())
            logger.warning("Yapeo %s detenido: %s (%s)", yapeo.id, error.codigo, error.mensaje)
            return
        except Exception:
            logger.exception("Yapeo %s: error inesperado", yapeo.id)
            yapeo.fallar("ERROR_INTERNO", self._mensaje(None, yapeo), self._reloj())
            return

        yapeo.envio = Envio.SI
        yapeo.destinatario = constancia.destinatario
        yapeo.operacion = constancia.operacion
        yapeo.captura_formato = constancia.formato
        if constancia.importe is not None and constancia.importe != destino.importe:
            yapeo.avisos.append(
                f"La constancia muestra S/ {constancia.importe} y la cuota es S/ {destino.importe}."
            )
        yapeo.paso = Paso.SUBIENDO
        try:
            comprobante = self._subir.ejecutar(
                sesion,
                destino.deuda_id,
                destino.cuota,
                constancia.imagen,
                f"{destino.billetera}-{self._reloj():%Y%m%d-%H%M%S}.{constancia.formato}",
                Proposito.PAGO,
            )
        except Exception as error:
            logger.warning(
                "Yapeo %s: la constancia no se subió (%s)", yapeo.id, type(error), exc_info=True
            )
            yapeo.captura = constancia.imagen
            yapeo.avisos.append(
                "El pago se hizo, pero su constancia no se pudo subir como voucher. Descárgala y "
                "súbela desde Pagos por completar."
            )
        else:
            yapeo.comprobante_id = comprobante.id
            # El pago se registra aquí mismo: el dinero ya salió y la cuota no debe poder pagarse
            # otra vez aunque quien pagó cierre la pantalla.
            try:
                self._registrar(sesion, yapeo)
            except Exception:
                logger.warning("Yapeo %s: el pago no se registró solo", yapeo.id, exc_info=True)
        yapeo.paso = Paso.LISTO
        yapeo.terminado_en = self._reloj()
