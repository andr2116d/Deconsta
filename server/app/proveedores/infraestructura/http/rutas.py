"""Rutas de los proveedores y de la tarjeta de pagos, solo para el gerente (403 SIN_PERMISO).

Todo dato va en sobres (`app.core.sobre`): las escrituras reciben `SobreEntrada` y toda respuesta
sale sellada para la clave efímera del navegador (encabezado X-Clave-Sobre).

Proveedores: listar (`archivados=true` incluye los archivados), consultar, registrar, editar,
archivar y reactivar. Tarjeta (`/cuenta/tarjeta`): consultar (sin número completo ni código),
registrar o reemplazar, revelar el número con la contraseña y quitar. Cuenta bancaria del gerente
(`/cuenta/cuenta-bancaria`): consultar, registrar o reemplazar y quitar.

Errores propios: 404 PROVEEDOR_NO_ENCONTRADO y TARJETA_NO_REGISTRADA; 409 PROVEEDOR_DUPLICADO y
LIMITE_PROVEEDORES; 422 DATOS_INVALIDOS y CONTRASENA_INCORRECTA; 400 SOBRE_INVALIDO y
CLAVE_SOBRE_REQUERIDA; 429 DEMASIADAS_SOLICITUDES.
"""

from typing import Any
from uuid import UUID

from fastapi import APIRouter, Response, status

from app.acceso.infraestructura.http.dependencias import ContenedorDep, GerenteDep
from app.acceso.infraestructura.http.rutas import ERRORES
from app.core.sobre_http import ClaveSobreDep, SobreEntrada, SobreSalida
from app.proveedores.infraestructura.http.esquemas import cuenta_pago, detalle, resumen, tarjeta

router = APIRouter(tags=["proveedores"])

PROVEEDOR = "proveedor"
TARJETA = "tarjeta"
REVELACION = "tarjeta-revelacion"
CUENTA_BANCARIA = "cuenta-bancaria"


def _sellar(
    contenedor: Any, contenido: object, clave: str, proposito: str, cuenta: UUID
) -> SobreSalida:
    return SobreSalida.desde(contenedor.sobres.sellar(contenido, clave, proposito, str(cuenta)))


def _abrir(contenedor: Any, entrada: SobreEntrada, proposito: str, cuenta: UUID) -> dict[str, Any]:
    return contenedor.sobres.abrir(entrada.sobre(), proposito, str(cuenta))


@router.get("/proveedores", responses=ERRORES)
def listar(
    sesion: GerenteDep, contenedor: ContenedorDep, clave: ClaveSobreDep, archivados: bool = False
) -> SobreSalida:
    proveedores = contenedor.listar_proveedores.ejecutar(sesion, incluir_archivados=archivados)
    return _sellar(
        contenedor, [resumen(p) for p in proveedores], clave, PROVEEDOR, sesion.usuario.id
    )


@router.get("/proveedores/{proveedor_id}", responses=ERRORES)
def consultar(
    proveedor_id: UUID, sesion: GerenteDep, contenedor: ContenedorDep, clave: ClaveSobreDep
) -> SobreSalida:
    proveedor = contenedor.consultar_proveedor.ejecutar(sesion, proveedor_id)
    return _sellar(contenedor, detalle(proveedor), clave, PROVEEDOR, sesion.usuario.id)


@router.post("/proveedores", status_code=status.HTTP_201_CREATED, responses=ERRORES)
def registrar(
    entrada: SobreEntrada, sesion: GerenteDep, contenedor: ContenedorDep, clave: ClaveSobreDep
) -> SobreSalida:
    datos = _abrir(contenedor, entrada, PROVEEDOR, sesion.usuario.id)
    proveedor = contenedor.registrar_proveedor.ejecutar(sesion, datos)
    return _sellar(contenedor, detalle(proveedor), clave, PROVEEDOR, sesion.usuario.id)


@router.post("/proveedores/{proveedor_id}/edicion", responses=ERRORES)
def editar(
    proveedor_id: UUID,
    entrada: SobreEntrada,
    sesion: GerenteDep,
    contenedor: ContenedorDep,
    clave: ClaveSobreDep,
) -> SobreSalida:
    datos = _abrir(contenedor, entrada, PROVEEDOR, sesion.usuario.id)
    proveedor = contenedor.editar_proveedor.ejecutar(sesion, proveedor_id, datos)
    return _sellar(contenedor, detalle(proveedor), clave, PROVEEDOR, sesion.usuario.id)


@router.post("/proveedores/{proveedor_id}/archivado", responses=ERRORES)
def archivar(
    proveedor_id: UUID, sesion: GerenteDep, contenedor: ContenedorDep, clave: ClaveSobreDep
) -> SobreSalida:
    proveedor = contenedor.archivar_proveedor.ejecutar(sesion, proveedor_id, True)
    return _sellar(contenedor, resumen(proveedor), clave, PROVEEDOR, sesion.usuario.id)


@router.post("/proveedores/{proveedor_id}/reactivacion", responses=ERRORES)
def reactivar(
    proveedor_id: UUID, sesion: GerenteDep, contenedor: ContenedorDep, clave: ClaveSobreDep
) -> SobreSalida:
    proveedor = contenedor.archivar_proveedor.ejecutar(sesion, proveedor_id, False)
    return _sellar(contenedor, resumen(proveedor), clave, PROVEEDOR, sesion.usuario.id)


@router.get("/cuenta/tarjeta", responses=ERRORES)
def consultar_tarjeta(
    sesion: GerenteDep, contenedor: ContenedorDep, clave: ClaveSobreDep
) -> SobreSalida:
    guardada = contenedor.consultar_tarjeta.ejecutar(sesion)
    return _sellar(contenedor, tarjeta(guardada), clave, TARJETA, sesion.usuario.id)


@router.post("/cuenta/tarjeta", responses=ERRORES)
def registrar_tarjeta(
    entrada: SobreEntrada, sesion: GerenteDep, contenedor: ContenedorDep, clave: ClaveSobreDep
) -> SobreSalida:
    datos = _abrir(contenedor, entrada, TARJETA, sesion.usuario.id)
    guardada = contenedor.registrar_tarjeta.ejecutar(sesion, datos)
    return _sellar(contenedor, tarjeta(guardada), clave, TARJETA, sesion.usuario.id)


@router.post("/cuenta/tarjeta/revelacion", responses=ERRORES)
def revelar_tarjeta(
    entrada: SobreEntrada, sesion: GerenteDep, contenedor: ContenedorDep, clave: ClaveSobreDep
) -> SobreSalida:
    datos = _abrir(contenedor, entrada, REVELACION, sesion.usuario.id)
    numero = contenedor.revelar_tarjeta.ejecutar(sesion, str(datos.get("contrasena") or ""))
    return _sellar(contenedor, {"numero": numero}, clave, REVELACION, sesion.usuario.id)


@router.post(
    "/cuenta/tarjeta/eliminacion", status_code=status.HTTP_204_NO_CONTENT, responses=ERRORES
)
def eliminar_tarjeta(sesion: GerenteDep, contenedor: ContenedorDep) -> Response:
    contenedor.eliminar_tarjeta.ejecutar(sesion)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/cuenta/cuenta-bancaria", responses=ERRORES)
def consultar_cuenta_bancaria(
    sesion: GerenteDep, contenedor: ContenedorDep, clave: ClaveSobreDep
) -> SobreSalida:
    guardada = contenedor.consultar_cuenta_pago.ejecutar(sesion)
    return _sellar(contenedor, cuenta_pago(guardada), clave, CUENTA_BANCARIA, sesion.usuario.id)


@router.post("/cuenta/cuenta-bancaria", responses=ERRORES)
def registrar_cuenta_bancaria(
    entrada: SobreEntrada, sesion: GerenteDep, contenedor: ContenedorDep, clave: ClaveSobreDep
) -> SobreSalida:
    datos = _abrir(contenedor, entrada, CUENTA_BANCARIA, sesion.usuario.id)
    guardada = contenedor.registrar_cuenta_pago.ejecutar(sesion, datos)
    return _sellar(contenedor, cuenta_pago(guardada), clave, CUENTA_BANCARIA, sesion.usuario.id)


@router.post(
    "/cuenta/cuenta-bancaria/eliminacion",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=ERRORES,
)
def eliminar_cuenta_bancaria(sesion: GerenteDep, contenedor: ContenedorDep) -> Response:
    contenedor.eliminar_cuenta_pago.ejecutar(sesion)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
