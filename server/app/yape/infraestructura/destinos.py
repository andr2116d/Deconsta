"""A quién y cuánto se paga una cuota desde el celular: el proveedor que se eligió al registrar la
deuda o, si no, el registrado cuyo RUC es el del emisor de su documento, por su Yape o Plin, o por
su cuenta del BCP en soles, y el importe de la cuota con su mora aprobada o con la mora diaria de
hoy."""

from collections.abc import Callable
from datetime import UTC, datetime
from functools import partial
from uuid import UUID
from zoneinfo import ZoneInfo

from app.acceso.infraestructura.cifrado import CifradorDatos
from app.deudas.dominio.errores import DeudaNoEncontrada
from app.deudas.dominio.modelos import EstadoDeuda
from app.pagos.dominio.errores import CuotaNoPagable, PagoInvalido
from app.pagos.dominio.modelos import EstadoMora
from app.pagos.dominio.puertos import UnidadPagos
from app.proveedores.dominio.modelos import Billetera, Moneda, es_bcp, huella_ruc
from app.proveedores.infraestructura.persistencia import UnidadProveedoresSql
from app.yape.dominio.errores import SinDestinoYape
from app.yape.dominio.modelos import Destino, solo_digitos


class BuscadorDestinosSql:
    def __init__(
        self,
        unidad_pagos: Callable[[], UnidadPagos],
        unidad_proveedores: Callable[[], UnidadProveedoresSql],
        cifrador: CifradorDatos,
        *,
        reloj: Callable[[], datetime] | None = None,
        zona: ZoneInfo | None = None,
    ) -> None:
        self._unidad_pagos = unidad_pagos
        self._unidad_proveedores = unidad_proveedores
        self._cifrador = cifrador
        self._reloj = reloj or (lambda: datetime.now(UTC))
        self._zona = zona or ZoneInfo("America/Lima")

    def destinos(self, gerente_id: UUID, deuda_id: UUID, cuota: int | None) -> list[Destino]:
        with self._unidad_pagos() as uow:
            deuda = uow.deudas.por_id(deuda_id)
            if deuda is None or deuda.gerente_id != gerente_id:
                raise DeudaNoEncontrada()
            if deuda.estado is EstadoDeuda.POR_AUTORIZAR:
                raise CuotaNoPagable("DEUDA_POR_AUTORIZAR")
            if deuda.estado is not EstadoDeuda.REGISTRADA:
                raise CuotaNoPagable("DEUDA_NO_SE_PAGA")
            elegida = deuda.cuota(cuota) if cuota is not None else next(iter(deuda.por_pagar), None)
            if elegida is None:
                if cuota is None:
                    raise CuotaNoPagable("CUOTA_YA_PAGADA")
                mensaje = "Esa cuota no existe en esta deuda."
                raise PagoInvalido(mensaje, campos={"cuota": mensaje})
            if elegida.pago is not None:
                raise CuotaNoPagable("CUOTA_YA_PAGADA")
            mora = uow.moras.de_la_cuota(deuda.id, elegida.numero)
            if mora and mora.estado is EstadoMora.POR_APROBAR:
                raise CuotaNoPagable("MORA_POR_APROBAR")
            hoy = self._reloj().astimezone(self._zona).date()
            extra = (
                mora.importe
                if mora and mora.estado is EstadoMora.APROBADA
                else deuda.mora_al(elegida, hoy).importe
            )
            documento = uow.documentos.por_id(deuda.documento_id) if deuda.documento_id else None
            datos = documento.analisis.datos if documento and documento.analisis else None
            ruc = solo_digitos(datos.emisor_ruc if datos else None)
        if not ruc and deuda.proveedor_id is None:
            raise SinDestinoYape()
        with self._unidad_proveedores() as uow_proveedores:
            proveedor = (
                uow_proveedores.proveedores.por_id(gerente_id, deuda.proveedor_id)
                if deuda.proveedor_id is not None
                else uow_proveedores.proveedores.por_ruc(
                    gerente_id, self._cifrador.huella(huella_ruc(ruc))
                )
            )
        if proveedor is None or proveedor.archivado_en is not None:
            raise SinDestinoYape()
        propios = proveedor.datos
        destino = partial(
            Destino,
            deuda.id,
            elegida.numero,
            deuda.concepto,
            proveedor.nombre,
            importe=elegida.importe + extra,
        )
        opciones = []
        billetera = propios.billetera
        if billetera and billetera.tipo in (Billetera.YAPE, Billetera.PLIN):
            opciones.append(destino(billetera.numero, billetera=billetera.tipo.value))
        cuenta = propios.cuenta
        if cuenta and es_bcp(cuenta.banco) and cuenta.moneda is Moneda.SOLES:
            titulares = tuple(
                n for n in (propios.razon_social, propios.nombre_comercial, propios.contacto) if n
            )
            opciones.append(destino(cuenta.numero, billetera="bcp", titulares=titulares))
        if not opciones:
            raise SinDestinoYape()
        return opciones

    def registro_bloqueado(self, usuario_id: UUID) -> bool:
        with self._unidad_pagos() as uow:
            return uow.bloqueos.vigente(usuario_id) is not None
