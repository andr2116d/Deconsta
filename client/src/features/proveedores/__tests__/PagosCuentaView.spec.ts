import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { useModoPruebaStore } from '@/features/reglas/stores/modoPrueba'

import PagosCuentaView from '../views/PagosCuentaView.vue'
import type { TarjetaGuardada } from '../types'

type ApiProveedores = typeof import('../api/proveedores')

const api = vi.hoisted(() => ({
  consultarTarjeta: vi.fn<ApiProveedores['consultarTarjeta']>(),
  registrarTarjeta: vi.fn<ApiProveedores['registrarTarjeta']>(),
  revelarTarjeta: vi.fn<ApiProveedores['revelarTarjeta']>(),
  eliminarTarjeta: vi.fn<ApiProveedores['eliminarTarjeta']>(),
}))

vi.mock('../api/proveedores', () => api)
vi.mock('vue-router', () => ({ useRouter: () => ({ replace: vi.fn<() => void>() }) }))

const VERIFICADA: TarjetaGuardada = {
  marca: 'visa',
  ultimos: '4455',
  titular: 'Johel Vargas',
  vence_mes: 12,
  vence_anio: 2030,
  verificada: true,
  con_clave: true,
  registrada_en: '2026-12-15T09:00:00-05:00',
}

async function montar() {
  const envoltorio = mount(PagosCuentaView, {
    attachTo: document.body,
    global: { stubs: { BilleteraDigital: true, CuentaBancariaPago: true } },
  })
  await flushPromises()
  return envoltorio
}

async function llenar(envoltorio: Awaited<ReturnType<typeof montar>>) {
  const campos = envoltorio.findAll('form input')
  // Sin titular: es el gerente, con su nombre de Mis datos.
  expect(envoltorio.text()).not.toContain('Titular, como aparece')
  await campos[0]!.setValue('4111 1111 1111 4455')
  await campos[1]!.setValue('1230')
  await campos[2]!.setValue('123')
  await campos[3]!.setValue('654321')
}

describe('PagosCuentaView: la tarjeta', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    Object.values(api).forEach((f) => f.mockReset())
  })
  afterEach(() => {
    document.body.innerHTML = ''
  })

  it('pide la clave de internet, avisa que verifica y la envía sin nombrar al banco', async () => {
    api.consultarTarjeta.mockResolvedValue({ tarjeta: null })
    let responder: (valor: { tarjeta: TarjetaGuardada }) => void = () => {}
    api.registrarTarjeta.mockReturnValue(new Promise((r) => (responder = r)))
    const envoltorio = await montar()

    await llenar(envoltorio)
    await envoltorio.find('form').trigger('submit')
    await flushPromises()

    expect(envoltorio.text()).toContain('Estamos verificando que la tarjeta esté a tu nombre.')
    expect(envoltorio.text()).not.toMatch(/BCP|celular/)
    expect(api.registrarTarjeta).toHaveBeenCalledWith({
      numero: '4111111111114455',
      vence_mes: '12',
      vence_anio: '30',
      cvv: '123',
      clave: '654321',
    })

    responder({ tarjeta: VERIFICADA })
    await flushPromises()
    expect(envoltorio.text()).toContain('Verificamos que la tarjeta está a tu nombre')
    expect(envoltorio.text()).toContain('Verificada a tu nombre')
  })

  it('en modo prueba no pide la clave de internet', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn<typeof fetch>(() => new Promise(() => {})),
    )
    useModoPruebaStore().activo = true
    api.consultarTarjeta.mockResolvedValue({ tarjeta: null })
    api.registrarTarjeta.mockResolvedValue({ tarjeta: { ...VERIFICADA, verificada: false } })
    const envoltorio = await montar()

    expect(envoltorio.text()).not.toContain('Clave de internet')
    // Sin avisos del modo prueba: no debe notarse.
    expect(envoltorio.text()).not.toMatch(/modo prueba/i)
    const campos = envoltorio.findAll('form input')
    await campos[0]!.setValue('4111 1111 1111 4455')
    await campos[1]!.setValue('1230')
    await campos[2]!.setValue('123')
    await envoltorio.find('form').trigger('submit')
    await flushPromises()

    expect(api.registrarTarjeta).toHaveBeenCalledWith(expect.objectContaining({ clave: '' }))
    vi.unstubAllGlobals()
  })

  it('si no es suya lo dice en el número y limpia la clave', async () => {
    api.consultarTarjeta.mockResolvedValue({ tarjeta: null })
    const { ErrorApi } = await import('@/shared/api/http')
    api.registrarTarjeta.mockRejectedValue(
      new ErrorApi(422, {
        code: 'TARJETA_AJENA',
        detail: 'Esta tarjeta no está a tu nombre. Revisa los datos.',
        fields: { numero: 'Esta tarjeta no está a tu nombre.' },
      }),
    )
    const envoltorio = await montar()

    await llenar(envoltorio)
    await envoltorio.find('form').trigger('submit')
    await flushPromises()

    expect(envoltorio.text()).toContain('Esta tarjeta no está a tu nombre.')
    const campos = envoltorio.findAll('form input')
    expect((campos[3]!.element as HTMLInputElement).value).toBe('')
    expect((campos[2]!.element as HTMLInputElement).value).toBe('')
  })
})
