import { enviarJson, solicitar } from '@/shared/api/http'

import type { Bandeja } from '../types'

export const RUTA_FLUJO = '/api/v1/notificaciones/flujo'

export const listarNotificaciones = () => solicitar<Bandeja>('/notificaciones')

export const marcarLeida = (id: string) =>
  enviarJson<void>(`/notificaciones/${encodeURIComponent(id)}/lectura`)

export const marcarTodasLeidas = () => enviarJson<{ marcadas: number }>('/notificaciones/lectura')

/** La clave pública VAPID del servidor; null si no tiene los avisos en el dispositivo. */
export const consultarClaveDispositivo = () =>
  solicitar<{ clave_publica: string | null }>('/notificaciones/dispositivo/clave')

/** Guarda la suscripción de este navegador (PushSubscription.toJSON()). */
export const suscribirDispositivo = (suscripcion: PushSubscriptionJSON) =>
  enviarJson<void>('/notificaciones/dispositivo', suscripcion)

export const quitarDispositivo = (endpoint: string) =>
  enviarJson<void>('/notificaciones/dispositivo/baja', { endpoint })
