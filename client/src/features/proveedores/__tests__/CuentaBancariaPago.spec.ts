import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import CuentaBancariaPago from '../components/CuentaBancariaPago.vue'
import type { CuentaPago } from '../types'

type ApiProveedores = typeof import('../api/proveedores')

const api = vi.hoisted(() => ({
  consultarCuentaPago: vi.fn<ApiProveedores['consultarCuentaPago']>(),
  registrarCuentaPago: vi.fn<ApiProveedores['registrarCuentaPago']>(),
  eliminarCuentaPago: vi.fn<ApiProveedores['eliminarCuentaPago']>(),
}))

vi.mock('../api/proveedores', () => api)

const BCP: CuentaPago = {
  banco: 'BCP',
  tipo: 'ahorros',
  moneda: 'PEN',
  numero: '57003860591040',
  cci: null,
  con_clave: true,
  registrada_en: '2026-12-15T09:00:00-05:00',
}

async function montar() {
  const envoltorio = mount(CuentaBancariaPago, { attachTo: document.body })
  await flushPromises()
  return envoltorio
}

const boton = (envoltorio: Awaited<ReturnType<typeof montar>>, texto: string) =>
  envoltorio.findAllComponents({ name: 'BaseBoton' }).find((b) => b.text().includes(texto))!

describe('CuentaBancariaPago', () => {
  beforeEach(() => {
    Object.values(api).forEach((f) => f.mockReset())
  })
  afterEach(() => {
    document.body.innerHTML = ''
  })

  it('una cuenta del BCP pide la clave de internet y la envía una vez', async () => {
    api.consultarCuentaPago.mockResolvedValue({ cuenta: null })
    api.registrarCuentaPago.mockResolvedValue({ cuenta: BCP })
    const envoltorio = await montar()

    expect(envoltorio.find('input[type="password"]').exists()).toBe(false)
    await envoltorio.find('select').setValue('BCP')
    const [tipo] = envoltorio.findAll('select').slice(1)
    await tipo!.setValue('ahorros')
    await envoltorio.find('input[inputmode="numeric"]').setValue('570-03860591-0-40')
    const clave = envoltorio.find('input[type="password"]')
    expect(envoltorio.text()).toContain('Clave de internet del BCP')
    await clave.setValue('65a4321')
    await envoltorio.find('form').trigger('submit')
    await flushPromises()

    expect(api.registrarCuentaPago).toHaveBeenCalledWith(
      expect.objectContaining({ banco: 'BCP', clave: '654321' }),
    )
    expect(envoltorio.text()).toContain('tus asistentes pagan por transferencia')
  })

  it('al editar, sin clave conserva la guardada y otro banco no la envía', async () => {
    api.consultarCuentaPago.mockResolvedValue({ cuenta: BCP })
    api.registrarCuentaPago.mockResolvedValue({
      cuenta: { ...BCP, banco: 'BBVA', con_clave: false },
    })
    const envoltorio = await montar()

    await boton(envoltorio, 'Editar').trigger('click')
    expect(envoltorio.text()).toContain('Déjala vacía para conservar la guardada.')
    await envoltorio.find('input[type="password"]').setValue('654321')
    await envoltorio.find('select').setValue('BBVA')
    expect(envoltorio.find('input[type="password"]').exists()).toBe(false)
    await envoltorio.find('form').trigger('submit')
    await flushPromises()

    expect(api.registrarCuentaPago.mock.calls[0]![0]).not.toHaveProperty('clave')
    expect(envoltorio.text()).not.toContain('Sin clave de internet')
  })
})
