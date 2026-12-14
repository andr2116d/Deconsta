/**
 * Avisos en este dispositivo (Web Push). El trabajador `public/sw.js` los muestra aunque
 * Deconsta esté cerrado; aquí se pide el permiso y se guarda la suscripción en el servidor.
 *
 * En iPhone y iPad, el navegador solo los permite con Deconsta agregado a la pantalla de inicio.
 *
 * Un navegador tiene una sola suscripción y el servidor la guarda a nombre de una sola cuenta: al
 * entrar pasa a la cuenta que entra y al cerrar sesión se quita, para que el dispositivo nunca
 * muestre las deudas de una cuenta que ya no está en él.
 */

import {
  consultarClaveDispositivo,
  quitarDispositivo,
  suscribirDispositivo,
} from './api/notificaciones'

export type EstadoAvisos =
  /** El navegador no los admite. */
  | 'no_soportado'
  /** iPhone o iPad en Safari: primero hay que agregarla a la pantalla de inicio. */
  | 'instalar'
  /** El servidor no tiene claves VAPID. */
  | 'no_configurado'
  /** La persona los bloqueó: solo se reactivan desde la configuración del sitio. */
  | 'bloqueado'
  | 'inactivo'
  | 'activo'

const TRABAJADOR = '/sw.js'

const esIos = () =>
  /iphone|ipad|ipod/i.test(navigator.userAgent) ||
  (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1)

const instalada = () =>
  window.matchMedia?.('(display-mode: standalone)').matches ||
  (navigator as Navigator & { standalone?: boolean }).standalone === true

export const soportaAvisos = () =>
  typeof window !== 'undefined' &&
  'serviceWorker' in navigator &&
  'PushManager' in window &&
  'Notification' in window

/** Registra el trabajador al iniciar: así un aviso tocado siempre sabe a dónde llevar. */
export function registrarTrabajador(): Promise<ServiceWorkerRegistration | null> {
  if (!('serviceWorker' in navigator)) return Promise.resolve(null)
  return navigator.serviceWorker.register(TRABAJADOR).catch(() => null)
}

async function registro(): Promise<ServiceWorkerRegistration | null> {
  return (await navigator.serviceWorker.getRegistration()) ?? (await registrarTrabajador())
}

function aBytes(base64url: string): Uint8Array<ArrayBuffer> {
  const base64 = (base64url + '='.repeat((4 - (base64url.length % 4)) % 4))
    .replace(/-/g, '+')
    .replace(/_/g, '/')
  const binario = atob(base64)
  const bytes = new Uint8Array(new ArrayBuffer(binario.length))
  for (let i = 0; i < binario.length; i++) bytes[i] = binario.charCodeAt(i)
  return bytes
}

export async function estadoAvisos(): Promise<EstadoAvisos> {
  if (!soportaAvisos()) return esIos() && !instalada() ? 'instalar' : 'no_soportado'
  if (Notification.permission === 'denied') return 'bloqueado'
  const actual = await (await registro())?.pushManager.getSubscription()
  return actual && Notification.permission === 'granted' ? 'activo' : 'inactivo'
}

/** Pide el permiso (debe llamarse desde un clic) y suscribe este navegador. */
export async function activarAvisos(): Promise<EstadoAvisos> {
  if (!soportaAvisos()) return estadoAvisos()
  const { clave_publica: clave } = await consultarClaveDispositivo()
  if (!clave) return 'no_configurado'
  const permiso = await Notification.requestPermission()
  if (permiso === 'denied') return 'bloqueado'
  if (permiso !== 'granted') return 'inactivo'
  const trabajador = await registro()
  if (!trabajador) return 'no_soportado'
  await navigator.serviceWorker.ready
  const suscripcion =
    (await trabajador.pushManager.getSubscription()) ??
    (await trabajador.pushManager.subscribe({
      userVisibleOnly: true,
      applicationServerKey: aBytes(clave),
    }))
  await suscribirDispositivo(suscripcion.toJSON())
  return 'activo'
}

async function suscripcionActual(): Promise<PushSubscription | null> {
  if (!soportaAvisos() || Notification.permission !== 'granted') return null
  const trabajador = await navigator.serviceWorker.getRegistration()
  return (await trabajador?.pushManager.getSubscription()) ?? null
}

/**
 * Al entrar: si este navegador ya tiene los avisos activados, la suscripción pasa a la cuenta que
 * acaba de entrar. Sin esto, seguiría a nombre de quien la activó antes en el mismo navegador.
 */
export async function sincronizarAvisos(): Promise<void> {
  try {
    const suscripcion = await suscripcionActual()
    if (suscripcion) await suscribirDispositivo(suscripcion.toJSON())
  } catch {
    // Sin conexión: se vuelve a intentar en el siguiente ingreso.
  }
}

/**
 * Antes de cerrar sesión: el servidor deja de avisar a este navegador. El permiso y la suscripción
 * del navegador se quedan, así la siguiente cuenta que entre la recibe sin volver a pedir permiso.
 */
export async function soltarAvisos(): Promise<void> {
  try {
    const suscripcion = await suscripcionActual()
    if (suscripcion) await quitarDispositivo(suscripcion.endpoint)
  } catch {
    // Si no se pudo quitar, el siguiente ingreso la pasa a su cuenta.
  }
}

export async function desactivarAvisos(): Promise<EstadoAvisos> {
  const suscripcion = await (await registro())?.pushManager.getSubscription()
  if (suscripcion) {
    await quitarDispositivo(suscripcion.endpoint).catch(() => undefined)
    await suscripcion.unsubscribe()
  }
  return 'inactivo'
}
