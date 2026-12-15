import { useSesionStore } from '@/features/acceso/stores/sesion'
import { enviarJson } from '@/shared/api/http'
import { enviarSellado, pedirSellado } from '@/shared/seguridad/sobre'

import type { CuentaPago, Proveedor, ProveedorResumen, TarjetaGuardada } from '../types'

const PROVEEDOR = 'proveedor'
const TARJETA = 'tarjeta'
const REVELACION = 'tarjeta-revelacion'
const CUENTA_BANCARIA = 'cuenta-bancaria'

/** Cada sobre se ata a la cuenta de la sesión: el servidor no abre uno de otra cuenta. */
const cuenta = () => useSesionStore().usuario?.id ?? ''

/** Quita los grupos vacíos: sin billetera o sin cuenta, el proveedor no los tiene. */
function limpiar(datos: Record<string, unknown>): Record<string, unknown> {
  const vacio = (g: unknown) =>
    !g || Object.values(g as Record<string, unknown>).every((v) => !String(v ?? '').trim())
  return {
    ...datos,
    billetera: vacio(datos.billetera) ? null : datos.billetera,
    cuenta: vacio(datos.cuenta) ? null : datos.cuenta,
  }
}

export const listarProveedores = (archivados = false) =>
  pedirSellado<ProveedorResumen[]>(
    `/proveedores${archivados ? '?archivados=true' : ''}`,
    PROVEEDOR,
    cuenta(),
  )

export const consultarProveedor = (id: string) =>
  pedirSellado<Proveedor>(`/proveedores/${encodeURIComponent(id)}`, PROVEEDOR, cuenta())

export const registrarProveedor = (datos: Record<string, unknown>) =>
  enviarSellado<Proveedor>('/proveedores', limpiar(datos), PROVEEDOR, cuenta())

export const editarProveedor = (id: string, datos: Record<string, unknown>) =>
  enviarSellado<Proveedor>(
    `/proveedores/${encodeURIComponent(id)}/edicion`,
    limpiar(datos),
    PROVEEDOR,
    cuenta(),
  )

export const archivarProveedor = (id: string, archivar: boolean) =>
  pedirSellado<ProveedorResumen>(
    `/proveedores/${encodeURIComponent(id)}/${archivar ? 'archivado' : 'reactivacion'}`,
    PROVEEDOR,
    cuenta(),
    'POST',
  )

export const consultarTarjeta = () =>
  pedirSellado<{ tarjeta: TarjetaGuardada | null }>('/cuenta/tarjeta', TARJETA, cuenta())

export const registrarTarjeta = (datos: Record<string, unknown>) =>
  enviarSellado<{ tarjeta: TarjetaGuardada }>('/cuenta/tarjeta', datos, TARJETA, cuenta())

export const revelarTarjeta = (contrasena: string) =>
  enviarSellado<{ numero: string }>(
    '/cuenta/tarjeta/revelacion',
    { contrasena },
    REVELACION,
    cuenta(),
  )

export const eliminarTarjeta = () => enviarJson<void>('/cuenta/tarjeta/eliminacion')

export const consultarCuentaPago = () =>
  pedirSellado<{ cuenta: CuentaPago | null }>('/cuenta/cuenta-bancaria', CUENTA_BANCARIA, cuenta())

export const registrarCuentaPago = (datos: Record<string, unknown>) =>
  enviarSellado<{ cuenta: CuentaPago }>('/cuenta/cuenta-bancaria', datos, CUENTA_BANCARIA, cuenta())

export const eliminarCuentaPago = () => enviarJson<void>('/cuenta/cuenta-bancaria/eliminacion')
