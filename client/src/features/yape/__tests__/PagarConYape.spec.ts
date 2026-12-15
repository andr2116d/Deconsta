import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import type { Comprobante, Pago } from '@/features/pagos/types'
import { ErrorApi } from '@/shared/api/http'

import PagarConYape from '../components/PagarConYape.vue'
import type { DestinoYape, Yapeo } from '../types'

type ApiYape = typeof import('../api/yape')
type ApiPagos = typeof import('@/features/pagos/api/pagos')

const api = vi.hoisted(() => ({
  consultarDestino: vi.fn<ApiYape['consultarDestino']>(),
  iniciarYapeo: vi.fn<ApiYape['iniciarYapeo']>(),
  consultarYapeo: vi.fn<ApiYape['consultarYapeo']>(),
  registrarPagoYapeo: vi.fn<ApiYape['registrarPagoYapeo']>(),
  descargarCaptura: vi.fn<ApiYape['descargarCaptura']>(),
  consultarComprobante: vi.fn<ApiPagos['consultarComprobante']>(),
  descargarComprobante: vi.fn<ApiPagos['descargarComprobante']>(),
}))

vi.mock('../api/yape', () => ({
  consultarDestino: api.consultarDestino,
  iniciarYapeo: api.iniciarYapeo,
  consultarYapeo: api.consultarYapeo,
  registrarPagoYapeo: api.registrarPagoYapeo,
  descargarCaptura: api.descargarCaptura,
}))
vi.mock('@/features/pagos/api/pagos', () => ({
  consultarComprobante: api.consultarComprobante,
  descargarComprobante: api.descargarComprobante,
}))

const DESTINO: DestinoYape = {
  deuda_id: 'd1',
  cuota: 1,
  concepto: 'Factura de útiles',
  proveedor: 'Útiles La Pizarra',
  numero: '*** *** 906',
  importe: '1.00',
  billetera: 'yape',
  conectado: true,
  configurado: true,
}

const yapeo = (cambios: Partial<Yapeo> = {}): Yapeo => ({
  id: 'y1',
  deuda_id: 'd1',
  cuota: 1,
  proveedor: 'Útiles La Pizarra',
  numero: '*** *** 906',
  importe: '1.00',
  billetera: 'yape',
  paso: 'abriendo',
  envio: 'no',
  destinatario: null,
  operacion: null,
  comprobante_id: null,
  pago_id: null,
  captura: false,
  error_codigo: null,
  error_mensaje: null,
  avisos: [],
  iniciado_en: '2026-12-14T22:16:00Z',
  terminado_en: null,
  ...cambios,
})

const COMPROBANTE: Comprobante = {
  id: 'c1',
  deuda_id: 'd1',
  cuota: 1,
  estado: 'listo',
  tipo_archivo: 'image/png',
  nombre_archivo: 'yape.png',
  tamano: 1000,
  subido_en: '2026-12-14T22:16:10Z',
  analizado_en: '2026-12-14T22:16:20Z',
  riesgo: 'bajo',
  senales: [],
  lectura: {
    lugar: 'billetera',
    medio: 'Yape',
    empresa: null,
    numero_operacion: '36714958',
    pagado_el: '2026-12-14',
    importe: '1.00',
    comision: null,
    mora: null,
  },
  pago_id: null,
  proposito: 'pago',
  registro_bloqueado: false,
}

const PAGO: Pago = {
  id: 'p1',
  deuda_id: 'd1',
  concepto: 'Factura de útiles',
  cuota: 1,
  importe: '1.00',
  comision: '0.00',
  mora: '0.00',
  lugar_pago: 'billetera',
  pagado_el: '2026-12-14',
  estado: 'confirmado',
  confianza: null,
  comprobaciones: null,
  comprobantes: ['c1'],
  registrado_por: 'Dannae Ríos',
  registrado_en: '2026-12-14T22:16:30Z',
  decidido_en: null,
  motivo_decision: null,
}

async function montar() {
  const envoltorio = mount(PagarConYape, {
    props: { deudaId: 'd1', cuota: 1 },
    attachTo: document.body,
  })
  await flushPromises()
  return envoltorio
}

async function avanzar(ms = 1000) {
  await vi.advanceTimersByTimeAsync(ms)
  await flushPromises()
}

type Envoltorio = Awaited<ReturnType<typeof montar>>

const boton = (envoltorio: Envoltorio, texto: string) =>
  envoltorio.findAllComponents({ name: 'BaseBoton' }).find((b) => b.text().includes(texto))!

const texto = () => document.body.textContent ?? ''

describe('PagarConYape', () => {
  beforeEach(() => {
    vi.useFakeTimers()
    Object.values(api).forEach((f) => f.mockReset())
    URL.createObjectURL = vi.fn<typeof URL.createObjectURL>(() => 'blob:constancia')
    URL.revokeObjectURL = vi.fn<typeof URL.revokeObjectURL>()
  })
  afterEach(() => {
    vi.useRealTimers()
    document.body.innerHTML = ''
  })

  it('no aparece si la deuda no la cobra un proveedor con Yape', async () => {
    api.consultarDestino.mockRejectedValue(
      new ErrorApi(404, { code: 'SIN_DESTINO_YAPE', detail: 'Sin Yape.' }),
    )
    const envoltorio = await montar()

    expect(api.consultarDestino).toHaveBeenCalledWith('d1', 1)
    expect(envoltorio.find('section').exists()).toBe(false)
  })

  it('con un proveedor que tiene Plin, paga con Plin desde BBVA', async () => {
    api.consultarDestino.mockResolvedValue({ ...DESTINO, billetera: 'plin' })
    api.iniciarYapeo.mockResolvedValue(yapeo({ billetera: 'plin' }))
    api.consultarYapeo.mockResolvedValue(yapeo({ billetera: 'plin', paso: 'enviando' }))
    const envoltorio = await montar()

    expect(texto()).toContain('Pagar con Plin')
    expect(texto()).toContain('tiene Plin')
    await boton(envoltorio, 'con Plin').trigger('click')
    await avanzar()

    expect(texto()).toContain('Estamos procesando tu pago')
    expect(texto()).not.toMatch(/celular|BBVA/)
  })

  it('con un proveedor que solo tiene cuenta del BCP, le transfiere desde el BCP', async () => {
    const bcp = { ...DESTINO, billetera: 'bcp' as const, numero: 'Cta. •••• 1040' }
    api.consultarDestino.mockResolvedValue(bcp)
    api.iniciarYapeo.mockResolvedValue(yapeo({ billetera: 'bcp' }))
    api.consultarYapeo
      .mockResolvedValueOnce(yapeo({ billetera: 'bcp', paso: 'enviando', envio: 'en_duda' }))
      .mockResolvedValue(
        yapeo({
          billetera: 'bcp',
          paso: 'listo',
          envio: 'si',
          comprobante_id: 'c1',
          destinatario: 'UTILES LA PIZARRA SAC',
          operacion: '02354845',
        }),
      )
    api.consultarComprobante.mockResolvedValue({ ...COMPROBANTE, lectura: null })
    api.registrarPagoYapeo.mockResolvedValue(PAGO)
    api.descargarComprobante.mockResolvedValue(new Blob(['jpg']))
    const envoltorio = await montar()

    expect(texto()).toContain('Pagar con transferencia BCP')
    expect(texto()).toContain('tiene cuenta en el BCP (Cta. •••• 1040)')
    expect(texto()).toContain('a nombre del proveedor')
    await boton(envoltorio, 'con transferencia BCP').trigger('click')
    await avanzar()

    expect(texto()).toContain('Estamos procesando tu pago')
    expect(texto()).not.toContain('celular')
    await avanzar()
    expect(texto()).toMatch(/Pagaste S\/\s1\.00 con transferencia BCP/)
    // El número de operación lo leyó Deconsta en el BCP.
    expect(texto()).toContain('02354845')
    expect(texto()).toContain('UTILES LA PIZARRA SAC')
  })

  it('sin la cuenta del BCP del gerente no deja transferir', async () => {
    api.consultarDestino.mockResolvedValue({
      ...DESTINO,
      billetera: 'bcp',
      numero: 'Cta. •••• 1040',
      configurado: false,
    })
    const envoltorio = await montar()

    expect(texto()).toContain('cuenta del BCP en soles con su clave de internet')
    expect(boton(envoltorio, 'con transferencia BCP').attributes('disabled')).toBeDefined()
  })

  it('no deja yapear sin la clave del gerente ni sin el celular', async () => {
    api.consultarDestino.mockResolvedValue({ ...DESTINO, configurado: false })
    let envoltorio = await montar()
    expect(texto()).toContain('aún no registró su Yape')
    expect(boton(envoltorio, 'con Yape').attributes('disabled')).toBeDefined()
    envoltorio.unmount()

    api.consultarDestino.mockResolvedValue({ ...DESTINO, conectado: false })
    envoltorio = await montar()
    expect(texto()).toContain('El servicio de pagos no está disponible')
    expect(texto()).not.toContain('celular')
    expect(boton(envoltorio, 'con Yape').attributes('disabled')).toBeDefined()
  })

  it('yapea, espera la revisión de la constancia y registra el pago confirmado', async () => {
    api.consultarDestino.mockResolvedValue(DESTINO)
    api.iniciarYapeo.mockResolvedValue(yapeo())
    api.consultarYapeo
      .mockResolvedValueOnce(yapeo({ paso: 'enviando', envio: 'en_duda' }))
      .mockResolvedValueOnce(
        yapeo({ paso: 'listo', envio: 'si', comprobante_id: 'c1', destinatario: 'Nicolas Rom*' }),
      )
    api.consultarComprobante
      .mockResolvedValueOnce({ ...COMPROBANTE, estado: 'analizando' })
      .mockResolvedValue(COMPROBANTE)
    api.registrarPagoYapeo.mockResolvedValue(PAGO)
    api.descargarComprobante.mockResolvedValue(new Blob(['png']))
    const envoltorio = await montar()

    await boton(envoltorio, 'con Yape').trigger('click')
    await flushPromises()
    expect(api.iniciarYapeo).toHaveBeenCalledWith('d1', 1)
    expect(texto()).toContain('Estamos procesando tu pago')
    // Una sola pantalla de carga: sin los pasos ni el celular.
    expect(texto()).not.toMatch(/celular|Yapeando|Abriendo/)

    await avanzar()
    await avanzar()
    expect(api.registrarPagoYapeo).not.toHaveBeenCalled()
    await avanzar(1500)

    expect(api.registrarPagoYapeo).toHaveBeenCalledWith('y1')
    expect(texto()).toMatch(/Pagaste S\/\s1\.00 con Yape/)
    expect(texto()).toContain('registrado y confirmado')
    expect(texto()).toContain('36714958')
    // Avisa que pagó al cerrar, después de ver la constancia.
    expect(envoltorio.emitted('pagado')).toBeUndefined()
    await boton(envoltorio, 'Listo').trigger('click')
    expect(envoltorio.emitted('pagado')).toEqual([[PAGO]])
  })

  it('si la revisión no acepta la constancia, el pago se registra igual', async () => {
    api.consultarDestino.mockResolvedValue(DESTINO)
    api.iniciarYapeo.mockResolvedValue(yapeo())
    api.consultarYapeo.mockResolvedValue(
      yapeo({ paso: 'listo', envio: 'si', comprobante_id: 'c1' }),
    )
    api.consultarComprobante.mockResolvedValue({ ...COMPROBANTE, estado: 'ilegible' })
    api.registrarPagoYapeo.mockResolvedValue(PAGO)
    api.descargarComprobante.mockResolvedValue(new Blob(['png']))
    const envoltorio = await montar()

    await boton(envoltorio, 'con Yape').trigger('click')
    await avanzar()

    expect(api.registrarPagoYapeo).toHaveBeenCalledWith('y1')
    expect(texto()).toContain('Pagaste')
  })

  it('si el registro falla, deja registrarlo otra vez sin volver a yapear', async () => {
    api.consultarDestino.mockResolvedValue(DESTINO)
    api.iniciarYapeo.mockResolvedValue(yapeo())
    api.consultarYapeo.mockResolvedValue(
      yapeo({ paso: 'listo', envio: 'si', comprobante_id: 'c1' }),
    )
    api.consultarComprobante.mockResolvedValue(COMPROBANTE)
    api.registrarPagoYapeo
      .mockRejectedValueOnce(new ErrorApi(0, { code: 'SIN_CONEXION', detail: 'Sin conexión.' }))
      .mockResolvedValue(PAGO)
    api.descargarComprobante.mockResolvedValue(new Blob(['png']))
    const envoltorio = await montar()

    await boton(envoltorio, 'con Yape').trigger('click')
    await avanzar()
    expect(texto()).toContain('Sin conexión.')

    await boton(envoltorio, 'Registrar el pago').trigger('click')
    await flushPromises()

    expect(api.iniciarYapeo).toHaveBeenCalledTimes(1)
    expect(texto()).toContain('Pagaste')
  })

  it('si el envío quedó en duda no ofrece reintentar', async () => {
    api.consultarDestino.mockResolvedValue(DESTINO)
    api.iniciarYapeo.mockResolvedValue(yapeo())
    api.consultarYapeo.mockResolvedValue(
      yapeo({
        paso: 'fallido',
        envio: 'en_duda',
        error_codigo: 'ENVIO_EN_DUDA',
        error_mensaje: 'Revisa los movimientos de Yape.',
      }),
    )
    const envoltorio = await montar()

    await boton(envoltorio, 'con Yape').trigger('click')
    await avanzar()

    expect(texto()).toContain('No sabemos si el dinero salió')
    expect(texto()).not.toContain('Intentar otra vez')
    expect(api.registrarPagoYapeo).not.toHaveBeenCalled()
  })

  it('si falló antes de enviar dice que no salió dinero y deja reintentar', async () => {
    api.consultarDestino.mockResolvedValue(DESTINO)
    api.iniciarYapeo.mockResolvedValue(yapeo())
    api.consultarYapeo.mockResolvedValue(
      yapeo({
        paso: 'fallido',
        envio: 'no',
        error_codigo: 'NUMERO_NO_ENCONTRADO',
        error_mensaje: 'Yape no encontró el número que termina en 906.',
      }),
    )
    const envoltorio = await montar()

    await boton(envoltorio, 'con Yape').trigger('click')
    await avanzar()

    expect(texto()).toContain('No se envió dinero')
    expect(texto()).toContain('Intentar otra vez')
  })
})
