import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { respuesta } from '@/features/acceso/__tests__/respuestas'

import AvisosDispositivo from '../components/AvisosDispositivo.vue'
import { sincronizarAvisos, soltarAvisos } from '../dispositivo'

const CLAVE =
  'BEl62iUYgUivxIkv69yViEuiBIa-Ib9-SkvMeAtA3LFgDzkrxZJjSgSnfckjBJuBkr3qBUYIHBQFLXYp5Nksh8U'
const SUSCRIPCION = {
  endpoint: 'https://push.ejemplo.com/1',
  keys: { p256dh: 'p256dh', auth: 'auth' },
}

function simularNavegador(permiso: NotificationPermission, suscrito = false) {
  const suscripcion = {
    endpoint: SUSCRIPCION.endpoint,
    toJSON: () => SUSCRIPCION,
    unsubscribe: vi.fn<() => Promise<boolean>>(() => Promise.resolve(true)),
  }
  const pushManager = {
    getSubscription: vi.fn<() => Promise<typeof suscripcion | null>>(() =>
      Promise.resolve(suscrito ? suscripcion : null),
    ),
    subscribe: vi.fn<() => Promise<typeof suscripcion>>(() => Promise.resolve(suscripcion)),
  }
  const registro = { pushManager }
  Object.defineProperty(navigator, 'serviceWorker', {
    configurable: true,
    value: {
      getRegistration: vi.fn<() => Promise<typeof registro>>(() => Promise.resolve(registro)),
      register: vi.fn<() => Promise<typeof registro>>(() => Promise.resolve(registro)),
      ready: Promise.resolve(registro),
    },
  })
  const notificacion = Object.assign(function Notification() {}, {
    permission: permiso,
    requestPermission: vi.fn<() => Promise<NotificationPermission>>(() =>
      Promise.resolve('granted'),
    ),
  })
  vi.stubGlobal('Notification', notificacion)
  vi.stubGlobal('PushManager', function PushManager() {})
  return { pushManager, notificacion, suscripcion }
}

async function montar(modo: 'invitacion' | 'ajuste') {
  const vista = mount(AvisosDispositivo, { props: { modo }, attachTo: document.body })
  await flushPromises()
  return vista
}

describe('AvisosDispositivo', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    localStorage.clear()
  })
  afterEach(() => {
    vi.unstubAllGlobals()
    Reflect.deleteProperty(navigator, 'serviceWorker')
    document.body.innerHTML = ''
  })

  it('explica antes de pedir el permiso y suscribe este dispositivo', async () => {
    const { pushManager, notificacion } = simularNavegador('default')
    const api = vi.fn<typeof fetch>((entrada) =>
      Promise.resolve(
        String(entrada).endsWith('/clave')
          ? respuesta(200, { clave_publica: CLAVE })
          : respuesta(204),
      ),
    )
    vi.stubGlobal('fetch', api)
    const vista = await montar('invitacion')

    expect(vista.text()).toContain('Recibe aquí lo que vence hoy')
    await vista
      .findAll('button')
      .find((b) => b.text() === 'Activar avisos')
      ?.trigger('click')
    await flushPromises()
    // Primero la ventana propia; el permiso del navegador, solo al continuar.
    expect(document.body.textContent).toContain('Activa los avisos en este dispositivo')
    expect(notificacion.requestPermission).not.toHaveBeenCalled()

    const continuar = [...document.querySelectorAll('button')].find(
      (b) => b.textContent?.trim() === 'Continuar',
    )
    continuar?.click()
    await flushPromises()

    expect(notificacion.requestPermission).toHaveBeenCalled()
    expect(pushManager.subscribe).toHaveBeenCalledWith(
      expect.objectContaining({ userVisibleOnly: true }),
    )
    const [ruta, opciones] = api.mock.calls[api.mock.calls.length - 1] ?? []
    expect(ruta).toBe('/api/v1/notificaciones/dispositivo')
    expect(JSON.parse(String(opciones?.body))).toEqual(SUSCRIPCION)
    expect(vista.text()).toContain('Avisos activados en este dispositivo')
  })

  it('la invitación se puede descartar y no vuelve a aparecer', async () => {
    simularNavegador('default')
    const vista = await montar('invitacion')
    await vista
      .findAll('button')
      .find((b) => b.text() === 'Ahora no')
      ?.trigger('click')
    expect(vista.text()).toBe('')
    expect((await montar('invitacion')).text()).toBe('')
  })

  it('con los avisos activos permite desactivarlos', async () => {
    const { suscripcion } = simularNavegador('granted', true)
    const api = vi.fn<typeof fetch>(() => Promise.resolve(respuesta(204)))
    vi.stubGlobal('fetch', api)
    const vista = await montar('ajuste')

    expect(vista.text()).toContain('Avisos activos en este dispositivo')
    await vista
      .findAll('button')
      .find((b) => b.text() === 'Desactivar')
      ?.trigger('click')
    await flushPromises()
    expect(api).toHaveBeenCalledWith(
      '/api/v1/notificaciones/dispositivo/baja',
      expect.objectContaining({ body: JSON.stringify({ endpoint: SUSCRIPCION.endpoint }) }),
    )
    expect(suscripcion.unsubscribe).toHaveBeenCalled()
  })

  it('si el navegador los bloqueó, dice cómo permitirlos', async () => {
    simularNavegador('denied')
    const vista = await montar('ajuste')
    expect(vista.text()).toContain('El navegador los tiene bloqueados')
    expect(vista.findAll('button').some((b) => b.text() === 'Activar avisos')).toBe(false)
  })

  it('al entrar, la suscripción de este navegador pasa a la cuenta que entró', async () => {
    simularNavegador('granted', true)
    const api = vi.fn<typeof fetch>(() => Promise.resolve(respuesta(204)))
    vi.stubGlobal('fetch', api)
    await sincronizarAvisos()
    expect(api).toHaveBeenCalledWith(
      '/api/v1/notificaciones/dispositivo',
      expect.objectContaining({ body: JSON.stringify(SUSCRIPCION) }),
    )
  })

  it('al entrar, sin permiso o sin suscripción no se registra nada', async () => {
    const api = vi.fn<typeof fetch>(() => Promise.resolve(respuesta(204)))
    vi.stubGlobal('fetch', api)
    simularNavegador('granted', false)
    await sincronizarAvisos()
    simularNavegador('default', true)
    await sincronizarAvisos()
    expect(api).not.toHaveBeenCalled()
  })

  it('al salir, el servidor deja de avisar y el navegador conserva su suscripción', async () => {
    const { suscripcion } = simularNavegador('granted', true)
    const api = vi.fn<typeof fetch>(() => Promise.resolve(respuesta(204)))
    vi.stubGlobal('fetch', api)
    await soltarAvisos()
    expect(api).toHaveBeenCalledWith(
      '/api/v1/notificaciones/dispositivo/baja',
      expect.objectContaining({ body: JSON.stringify({ endpoint: SUSCRIPCION.endpoint }) }),
    )
    expect(suscripcion.unsubscribe).not.toHaveBeenCalled()
  })
})
