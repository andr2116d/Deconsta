import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { useCuentaStore } from '@/features/cuenta/stores/cuenta'
import type { Cuenta } from '@/features/cuenta/types'

import { ErrorApi } from '@/shared/api/http'

import BilleteraDigital from '../components/BilleteraDigital.vue'
import type { BilleterasGerente } from '../types'

type ApiYape = typeof import('../api/yape')

const api = vi.hoisted(() => ({
  listarBilleteras: vi.fn<ApiYape['listarBilleteras']>(),
  guardarBilletera: vi.fn<ApiYape['guardarBilletera']>(),
  quitarBilletera: vi.fn<ApiYape['quitarBilletera']>(),
}))

vi.mock('../api/yape', () => api)

const YAPE = {
  tipo: 'yape' as const,
  numero: '974772906',
  con_clave: true,
  registrada_en: '2026-12-15T09:00:00-05:00',
}
const respuesta = (billeteras = [YAPE]): BilleterasGerente => ({ billeteras, habilitado: true })

async function montar(telefono: string | null = '+51 974 772 906') {
  useCuentaStore().cuenta = { telefono } as Cuenta
  const envoltorio = mount(BilleteraDigital, { attachTo: document.body })
  await flushPromises()
  return envoltorio
}

const boton = (envoltorio: Awaited<ReturnType<typeof montar>>, texto: string) =>
  envoltorio.findAllComponents({ name: 'BaseBoton' }).find((b) => b.text().includes(texto))!

describe('BilleteraDigital', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    Object.values(api).forEach((f) => f.mockReset())
  })
  afterEach(() => {
    document.body.innerHTML = ''
  })

  it('sin billeteras abre el formulario con el celular de Mis datos', async () => {
    api.listarBilleteras.mockResolvedValue(respuesta([]))
    api.guardarBilletera.mockResolvedValue(respuesta())
    const envoltorio = await montar()

    const celular = envoltorio.find('input[type="tel"]')
    expect((celular.element as HTMLInputElement).value.replace(/\D/g, '')).toBe('974772906')
    expect(envoltorio.text()).toContain('El de Mis datos.')
    await envoltorio.find('input[type="password"]').setValue('211602')
    await envoltorio.find('form').trigger('submit')
    await flushPromises()

    expect(api.guardarBilletera).toHaveBeenCalledWith({
      tipo: 'yape',
      numero: '974772906',
      clave: '211602',
    })
    expect(envoltorio.text()).toContain('Clave guardada')
    expect(envoltorio.html()).not.toContain('211602')
  })

  it('editar el Yape sin escribir la clave conserva la guardada', async () => {
    api.listarBilleteras.mockResolvedValue(respuesta())
    api.guardarBilletera.mockResolvedValue(respuesta([{ ...YAPE, numero: '912345678' }]))
    const envoltorio = await montar()

    await boton(envoltorio, 'Editar').trigger('click')
    expect(envoltorio.text()).toContain('Déjala vacía para conservar la guardada.')
    await envoltorio.find('input[type="tel"]').setValue('912345678')
    await envoltorio.find('form').trigger('submit')
    await flushPromises()

    expect(api.guardarBilletera).toHaveBeenCalledWith({ tipo: 'yape', numero: '912345678' })
  })

  it('Plin también guarda su clave, que no siempre es de 6 dígitos', async () => {
    api.listarBilleteras.mockResolvedValue(respuesta())
    api.guardarBilletera.mockResolvedValue(respuesta())
    const envoltorio = await montar(null)

    await boton(envoltorio, 'Agregar').trigger('click')
    expect(envoltorio.text()).toContain('Clave de Plin')
    await envoltorio.find('input[type="tel"]').setValue('912345678')
    await envoltorio.find('input[type="password"]').setValue('Plin 2026')
    await envoltorio.find('form').trigger('submit')
    await flushPromises()

    expect(api.guardarBilletera).toHaveBeenCalledWith({
      tipo: 'plin',
      numero: '912345678',
      clave: 'Plin2026',
    })
  })

  it('mientras guarda una billetera nueva, avisa que la verifica, sin mencionar el celular', async () => {
    api.listarBilleteras.mockResolvedValue(respuesta([]))
    let responder: (valor: BilleterasGerente) => void = () => {}
    api.guardarBilletera.mockReturnValue(new Promise((r) => (responder = r)))
    const envoltorio = await montar()

    expect(envoltorio.text()).toContain('verificamos que el número esté a tu nombre')
    await envoltorio.find('input[type="password"]').setValue('211602')
    await envoltorio.find('form').trigger('submit')
    await flushPromises()
    expect(envoltorio.text()).toContain('Estamos verificando que el Yape esté a tu nombre')

    responder(respuesta())
    await flushPromises()
    expect(envoltorio.text()).not.toContain('Estamos verificando')
  })

  it('si el número no es del gerente, lo dice en el campo y no guarda', async () => {
    api.listarBilleteras.mockResolvedValue(respuesta([]))
    api.guardarBilletera.mockRejectedValue(
      new ErrorApi(422, {
        code: 'DATOS_INVALIDOS',
        detail: 'Revisa los datos marcados.',
        fields: {
          numero: 'Ese número no está registrado a un Yape a tu nombre. Verifica el número.',
        },
      }),
    )
    const envoltorio = await montar()

    await envoltorio.find('input[type="password"]').setValue('211602')
    await envoltorio.find('form').trigger('submit')
    await flushPromises()

    expect(envoltorio.text()).toContain('no está registrado a un Yape a tu nombre')
    expect(envoltorio.find('form').exists()).toBe(true)
  })
})
