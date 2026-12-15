import type { Pago } from '@/features/pagos/types'
import { useSesionStore } from '@/features/acceso/stores/sesion'
import { descargar, enviarJson, solicitar } from '@/shared/api/http'
import { enviarSellado, pedirSellado } from '@/shared/seguridad/sobre'

import type { TipoBilletera } from '@/features/proveedores/types'

import type { BilleterasGerente, DestinoYape, Yapeo } from '../types'

const SOBRE = 'billetera'
const yapeo = (id: string) => `/yape/yapeos/${encodeURIComponent(id)}`
const cuenta = () => useSesionStore().usuario?.id ?? ''

/** El gerente: sus billeteras digitales. Llegan en un sobre; la clave nunca vuelve. */
export const listarBilleteras = () =>
  pedirSellado<BilleterasGerente>('/cuenta/billeteras', SOBRE, cuenta())

/** Registra o reemplaza una billetera. Yape lleva su clave; sin clave, se conserva la guardada. */
export const guardarBilletera = (datos: { tipo: TipoBilletera; numero: string; clave?: string }) =>
  enviarSellado<BilleterasGerente>('/cuenta/billeteras', datos, SOBRE, cuenta())

export const quitarBilletera = (tipo: TipoBilletera) =>
  enviarJson<void>(`/cuenta/billeteras/${tipo}/eliminacion`)

/** La asistente: a quién y cuánto se yapearía la cuota; 404 si no la cobra un proveedor con Yape. */
export const consultarDestino = (deudaId: string, cuota?: number) =>
  solicitar<DestinoYape>(
    `/yape/destinos/${encodeURIComponent(deudaId)}${cuota ? `?cuota=${cuota}` : ''}`,
  )

/** Empieza el yapeo en el celular: responde enseguida y se sigue con consultarYapeo. */
export const iniciarYapeo = (deudaId: string, cuota: number) =>
  enviarJson<Yapeo>('/yape/yapeos', { deuda_id: deudaId, cuota })

export const consultarYapeo = (id: string) => solicitar<Yapeo>(yapeo(id))

/** El pago de la cuota con la constancia del yapeo: queda confirmado. */
export const registrarPagoYapeo = (id: string) => enviarJson<Pago>(`${yapeo(id)}/pago`)

export const descargarCaptura = (id: string) => descargar(`${yapeo(id)}/captura`)
