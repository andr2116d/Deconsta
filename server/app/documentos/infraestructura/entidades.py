"""Quién cobra cada deuda, para mostrarlo en listas y reportes. Si al registrarla se eligió un
proveedor, es él. Si no, se descifra solo el análisis del documento de cada deuda y, si su emisor
tiene el RUC de un proveedor registrado (aunque esté archivado: lo ya pagado se le pagó a él), se
usa el nombre de ese proveedor. Una deuda sin documento ni proveedor no tiene entidad."""

from collections.abc import Iterable
from dataclasses import replace
from typing import Protocol
from uuid import UUID

from sqlalchemy import Connection

from app.acceso.infraestructura.cifrado import CifradorDatos
from app.documentos.dominio.entidad import Entidad
from app.documentos.infraestructura.persistencia import analisis_de_json, contexto
from app.proveedores.dominio.modelos import huella_ruc
from app.proveedores.infraestructura.persistencia import RepositorioProveedoresSql


class FilaConDocumento(Protocol):
    """Una fila que trae la deuda, el análisis cifrado de su documento (si lo tiene) y el
    proveedor elegido al registrarla (si se eligió)."""

    deuda_id: UUID
    documento_id: UUID | None
    analisis_cifrado: bytes | None
    proveedor_id: UUID | None


def entidades_de(
    conexion: Connection,
    cifrador: CifradorDatos,
    gerente_id: UUID,
    filas: Iterable[FilaConDocumento],
) -> dict[UUID, Entidad]:
    """La entidad de cada deuda de `filas` que la tiene; las demás no aparecen."""
    leidas: dict[UUID, Entidad] = {}
    elegidos: dict[UUID, UUID] = {}
    for fila in filas:
        if fila.proveedor_id is not None:
            elegidos.setdefault(fila.deuda_id, fila.proveedor_id)
            continue
        if fila.deuda_id in leidas or not fila.analisis_cifrado or not fila.documento_id:
            continue
        analisis = analisis_de_json(
            cifrador.descifrar(fila.analisis_cifrado, contexto("analisis", fila.documento_id))
        )
        datos = analisis.datos
        entidad = Entidad.leida(datos.emisor, datos.emisor_ruc) if datos else None
        if entidad:
            leidas[fila.deuda_id] = entidad
    proveedores = RepositorioProveedoresSql(conexion, cifrador)
    nombres: dict[str, str | None] = {}
    for ruc in {e.ruc for e in leidas.values() if e.ruc}:
        proveedor = proveedores.por_ruc(gerente_id, cifrador.huella(huella_ruc(ruc)))
        nombres[ruc] = proveedor.nombre if proveedor else None
    entidades = {
        deuda_id: replace(entidad, nombre=nombre, proveedor=True)
        if entidad.ruc and (nombre := nombres.get(entidad.ruc))
        else entidad
        for deuda_id, entidad in leidas.items()
    }
    for deuda_id, proveedor_id in elegidos.items():
        proveedor = proveedores.por_id(gerente_id, proveedor_id)
        if proveedor is not None:
            ruc = proveedor.datos.ruc
            entidades[deuda_id] = Entidad(f"ruc:{ruc}", proveedor.nombre, ruc, proveedor=True)
    return entidades
