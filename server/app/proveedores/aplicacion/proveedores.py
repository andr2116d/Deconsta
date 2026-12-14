"""Casos de uso de los proveedores del espacio: solo el gerente los registra, edita, archiva y
reactiva. El espacio sale de la sesión; un proveedor de otro espacio responde igual que uno
inexistente. Cada escritura toma la fila del gerente con FOR UPDATE (el tope y el RUC único se
comprueban sin carreras) y queda en la auditoría, sin datos de cuentas."""

from collections.abc import Callable
from uuid import UUID, uuid4

from app.acceso.aplicacion.autenticar import SesionActiva
from app.acceso.aplicacion.limites import exigir_cupo
from app.acceso.dominio.errores import NoAutenticado, SinPermiso
from app.acceso.dominio.modelos import Accion, EventoAuditoria, Rol
from app.acceso.dominio.puertos import LimitadorSolicitudes, Limite, Reloj
from app.acceso.infraestructura.cifrado import CifradorDatos
from app.proveedores.dominio.errores import (
    LimiteProveedores,
    ProveedorDuplicado,
    ProveedorNoEncontrado,
)
from app.proveedores.dominio.modelos import (
    MAXIMO_PROVEEDORES_ACTIVOS,
    DatosProveedor,
    Proveedor,
    huella_ruc,
)
from app.proveedores.dominio.puertos import UnidadProveedores


class _OperacionProveedores:
    def __init__(
        self,
        unidad: Callable[[], UnidadProveedores],
        cifrador: CifradorDatos,
        limitador: LimitadorSolicitudes,
        limite: Limite,
        reloj: Reloj,
    ) -> None:
        self._unidad = unidad
        self._cifrador = cifrador
        self._limitador = limitador
        self._limite = limite
        self._reloj = reloj

    @staticmethod
    def _gerente(sesion: SesionActiva) -> UUID:
        if sesion.usuario.rol is not Rol.GERENTE:
            raise SinPermiso()
        return sesion.usuario.id

    def _escritura(self, sesion: SesionActiva) -> UUID:
        gerente_id = self._gerente(sesion)
        exigir_cupo(self._limitador, (self._limite, str(gerente_id)))
        return gerente_id

    def _huella(self, datos: DatosProveedor) -> bytes:
        return self._cifrador.huella(huella_ruc(datos.ruc))

    @staticmethod
    def _proveedor(uow: UnidadProveedores, gerente_id: UUID, proveedor_id: UUID) -> Proveedor:
        proveedor = uow.proveedores.por_id(gerente_id, proveedor_id)
        if proveedor is None:
            raise ProveedorNoEncontrado()
        return proveedor

    @staticmethod
    def _auditar(
        uow: UnidadProveedores, accion: Accion, sesion: SesionActiva, proveedor: Proveedor
    ) -> None:
        # Solo el id y el nombre: la auditoría no guarda RUC, cuentas ni billeteras.
        uow.auditoria.registrar(
            EventoAuditoria(
                accion,
                actor_id=sesion.usuario.id,
                detalle={"proveedor_id": str(proveedor.id), "nombre": proveedor.nombre},
            )
        )


class ListarProveedores(_OperacionProveedores):
    def ejecutar(self, sesion: SesionActiva, *, incluir_archivados: bool) -> list[Proveedor]:
        gerente_id = self._gerente(sesion)
        with self._unidad() as uow:
            return uow.proveedores.del_espacio(gerente_id, incluir_archivados=incluir_archivados)


class ConsultarProveedor(_OperacionProveedores):
    def ejecutar(self, sesion: SesionActiva, proveedor_id: UUID) -> Proveedor:
        gerente_id = self._gerente(sesion)
        with self._unidad() as uow:
            return self._proveedor(uow, gerente_id, proveedor_id)


class RegistrarProveedor(_OperacionProveedores):
    def ejecutar(self, sesion: SesionActiva, datos: dict[str, object]) -> Proveedor:
        gerente_id = self._escritura(sesion)
        validos = DatosProveedor.validar(datos)
        huella = self._huella(validos)
        with self._unidad() as uow:
            if not uow.proveedores.bloquear_espacio(gerente_id):
                raise NoAutenticado()
            if uow.proveedores.por_ruc(gerente_id, huella) is not None:
                raise ProveedorDuplicado(campos={"ruc": "Ya registraste un proveedor con ese RUC."})
            if uow.proveedores.contar_activos(gerente_id) >= MAXIMO_PROVEEDORES_ACTIVOS:
                raise LimiteProveedores(MAXIMO_PROVEEDORES_ACTIVOS)
            ahora = self._reloj()
            proveedor = Proveedor(uuid4(), gerente_id, validos, ahora, ahora)
            uow.proveedores.agregar(proveedor, sesion.usuario.id, huella)
            self._auditar(uow, Accion.PROVEEDOR_REGISTRADO, sesion, proveedor)
        return proveedor


class EditarProveedor(_OperacionProveedores):
    def ejecutar(
        self, sesion: SesionActiva, proveedor_id: UUID, datos: dict[str, object]
    ) -> Proveedor:
        gerente_id = self._escritura(sesion)
        validos = DatosProveedor.validar(datos)
        huella = self._huella(validos)
        with self._unidad() as uow:
            if not uow.proveedores.bloquear_espacio(gerente_id):
                raise NoAutenticado()
            actual = self._proveedor(uow, gerente_id, proveedor_id)
            otro = uow.proveedores.por_ruc(gerente_id, huella)
            if otro is not None and otro.id != actual.id:
                raise ProveedorDuplicado(campos={"ruc": "Ya registraste un proveedor con ese RUC."})
            editado = Proveedor(
                actual.id, gerente_id, validos, actual.creado_en, self._reloj(), actual.archivado_en
            )
            uow.proveedores.guardar(editado, huella)
            self._auditar(uow, Accion.PROVEEDOR_EDITADO, sesion, editado)
        return editado


class ArchivarProveedor(_OperacionProveedores):
    def ejecutar(self, sesion: SesionActiva, proveedor_id: UUID, archivar: bool) -> Proveedor:
        """Archivado, deja de reconocerse en los documentos; reactivado, vuelve a reconocerse."""
        gerente_id = self._escritura(sesion)
        with self._unidad() as uow:
            if not uow.proveedores.bloquear_espacio(gerente_id):
                raise NoAutenticado()
            actual = self._proveedor(uow, gerente_id, proveedor_id)
            if not archivar and actual.archivado_en is not None:
                if uow.proveedores.contar_activos(gerente_id) >= MAXIMO_PROVEEDORES_ACTIVOS:
                    raise LimiteProveedores(MAXIMO_PROVEEDORES_ACTIVOS)
            ahora = self._reloj()
            nuevo = Proveedor(
                actual.id,
                gerente_id,
                actual.datos,
                actual.creado_en,
                ahora,
                (actual.archivado_en or ahora) if archivar else None,
            )
            if (actual.archivado_en is None) == archivar:
                uow.proveedores.guardar(nuevo, self._huella(actual.datos))
                accion = Accion.PROVEEDOR_ARCHIVADO if archivar else Accion.PROVEEDOR_REACTIVADO
                self._auditar(uow, accion, sesion, nuevo)
        return nuevo
