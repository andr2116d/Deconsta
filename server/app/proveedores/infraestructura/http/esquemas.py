"""Lo que viaja dentro de los sobres. Se arma como diccionario y se sella: nunca sale en claro."""

from typing import Any

from app.proveedores.dominio.modelos import CuentaGuardada, Proveedor, TarjetaGuardada


def oculto(numero: str) -> str:
    """«•••• 4821»: lo justo para reconocer la cuenta sin exponerla."""
    return f"•••• {numero[-4:]}"


def resumen(p: Proveedor) -> dict[str, Any]:
    d = p.datos
    return {
        "id": str(p.id),
        "nombre": p.nombre,
        "razon_social": d.razon_social,
        "ruc": d.ruc,
        "billetera": {"tipo": d.billetera.tipo.value, "numero": oculto(d.billetera.numero)}
        if d.billetera
        else None,
        "cuenta": {"banco": d.cuenta.banco, "numero": oculto(d.cuenta.numero)}
        if d.cuenta
        else None,
        "mora_diaria": str(d.mora_diaria) if d.mora_diaria else None,
        "archivado": p.archivado_en is not None,
    }


def detalle(p: Proveedor) -> dict[str, Any]:
    d = p.datos
    return {
        **resumen(p),
        "nombre_comercial": d.nombre_comercial,
        "contacto": d.contacto,
        "telefono": d.telefono,
        "correo": d.correo,
        "direccion": d.direccion,
        "mora_diaria": str(d.mora_diaria) if d.mora_diaria else None,
        "billetera": {"tipo": d.billetera.tipo.value, "numero": d.billetera.numero}
        if d.billetera
        else None,
        "cuenta": {
            "banco": d.cuenta.banco,
            "tipo": d.cuenta.tipo.value,
            "moneda": d.cuenta.moneda.value,
            "numero": d.cuenta.numero,
            "cci": d.cuenta.cci,
        }
        if d.cuenta
        else None,
        "creado_en": p.creado_en.isoformat(),
        "actualizado_en": p.actualizado_en.isoformat(),
    }


def tarjeta(t: TarjetaGuardada | None) -> dict[str, Any]:
    return {
        "tarjeta": {
            "marca": t.marca,
            "ultimos": t.ultimos,
            "titular": t.titular,
            "vence_mes": t.vence_mes,
            "vence_anio": t.vence_anio,
            "verificada": t.verificada,
            "con_clave": t.con_clave,
            "registrada_en": t.registrada_en.isoformat(),
        }
        if t
        else None
    }


def cuenta_pago(c: CuentaGuardada | None) -> dict[str, Any]:
    return {
        "cuenta": {
            "banco": c.cuenta.banco,
            "tipo": c.cuenta.tipo.value,
            "moneda": c.cuenta.moneda.value,
            "numero": c.cuenta.numero,
            "cci": c.cuenta.cci,
            "con_clave": c.con_clave,
            "verificada": c.verificada,
            "registrada_en": c.registrada_en.isoformat(),
        }
        if c
        else None
    }
