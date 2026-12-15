import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createMemoryHistory, createRouter } from 'vue-router'

import { respuesta } from '@/features/acceso/__tests__/respuestas'

import { mesCorto, solesCortos, topeRedondo } from '../formato'
import ReporteMesView from '../views/ReporteMesView.vue'
import ReportesView from '../views/ReportesView.vue'

const mes = (m: string, total = '0.00', pagado = '0.00', vencido = '0.00', cuotas = 0) => ({
  mes: m,
  total,
  pagado,
  por_pagar: (Number(total) - Number(pagado)).toFixed(2),
  vencido,
  cuotas,
  cuotas_pagadas: Number(pagado) ? 1 : 0,
})

const SERIE = {
  hoy: '2026-12-09',
  meses: [
    ...Array.from({ length: 10 }, (_, i) => mes(`2026-${String(i + 1).padStart(2, '0')}`)),
    mes('2026-11', '300.00', '200.00', '100.00', 2),
    mes('2026-12', '232.40', '182.40', '0.00', 2),
  ],
}

const REPORTE = {
  hoy: '2026-12-09',
  resumen: mes('2026-12', '232.40', '182.40', '0.00', 2),
  cuotas: [
    {
      deuda_id: 'luz',
      concepto: 'Luz de la casa',
      categoria: 'Luz',
      cuota: 1,
      cuotas: 1,
      importe: '182.40',
      vence_el: '2026-12-05',
      estado: 'pagada',
      pagado_el: '2026-12-04',
      pagado_por: 'Lucía Vega',
      entidad: 'ruc:20132023540',
    },
    {
      deuda_id: 'agua',
      concepto: 'Agua de la casa',
      categoria: null,
      cuota: 2,
      cuotas: 6,
      importe: '50.00',
      vence_el: '2026-12-20',
      estado: 'pendiente',
      pagado_el: null,
      pagado_por: null,
      entidad: null,
    },
  ],
  entidades: [
    {
      clave: 'ruc:20132023540',
      nombre: 'Hidrandina',
      ruc: '20132023540',
      proveedor: true,
      total: '182.40',
      pagado: '182.40',
      por_pagar: '0.00',
      vencido: '0.00',
      cuotas: 1,
      cuotas_pagadas: 1,
    },
    {
      clave: null,
      nombre: null,
      ruc: null,
      proveedor: false,
      total: '50.00',
      pagado: '0.00',
      por_pagar: '50.00',
      vencido: '0.00',
      cuotas: 1,
      cuotas_pagadas: 0,
    },
  ],
}

function simularApi(rutas: Record<string, () => Response>) {
  const mock = vi.fn<typeof fetch>((entrada) => {
    const ruta = new URL(String(entrada), 'http://localhost').pathname.replace('/api/v1', '')
    const respuestaRuta = rutas[ruta]
    return Promise.resolve(respuestaRuta ? respuestaRuta() : respuesta(404, {}))
  })
  vi.stubGlobal('fetch', mock)
  return mock
}

async function montar(inicio: string) {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/reportes', name: 'reportes', component: ReportesView },
      { path: '/reportes/:mes', name: 'reporte-mes', component: ReporteMesView },
      { path: '/pagos', name: 'pagos-por-completar', component: { template: '<p />' } },
      { path: '/ingresar', name: 'inicio-sesion', component: { template: '<p />' } },
    ],
  })
  await router.push(inicio)
  const vista = mount(
    { template: '<RouterView />' },
    { global: { plugins: [router] }, attachTo: document.body },
  )
  await flushPromises()
  return { vista, router }
}

describe('formato de los reportes', () => {
  it('redondea el eje y abrevia las cifras', () => {
    expect(topeRedondo(0)).toBe(100)
    expect(topeRedondo(232.4)).toBe(250)
    expect(topeRedondo(1800)).toBe(2000)
    expect(topeRedondo(7400)).toBe(10000)
    expect(solesCortos(2500)).toBe('S/ 2.5 mil')
    expect(solesCortos(250)).toBe('S/ 250')
    expect(mesCorto('2026-12')).toBe('dic')
  })
})

describe('ReportesView', () => {
  beforeEach(() => setActivePinia(createPinia()))
  afterEach(() => {
    vi.unstubAllGlobals()
    document.body.innerHTML = ''
  })

  it('grafica los doce meses y al tocar uno muestra a quién se le paga', async () => {
    simularApi({
      '/reportes/mensual': () => respuesta(200, SERIE),
      '/reportes/mensual/2026-12': () => respuesta(200, REPORTE),
    })
    const { vista, router } = await montar('/reportes')

    const barras = vista.findAll('ol[aria-label="Meses"] button')
    expect(barras).toHaveLength(12)
    expect(barras[10]?.attributes('aria-label')?.replace(/\s/g, ' ')).toBe(
      'Noviembre de 2026: S/ 300.00 en 2 cuotas, S/ 200.00 pagado y S/ 100.00 por pagar, ' +
        'de los que S/ 100.00 están vencidos.',
    )
    expect(vista.text()).toContain('Total del año')
    expect(vista.text().replace(/\s/g, ' ')).toContain('S/ 532.40')

    await barras[11]?.trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.fullPath).toBe('/reportes?mes=2026-12')
    expect(vista.get('#titulo-grafico').text()).toBe('A quién se paga en diciembre de 2026')
    const texto = () => vista.text().replace(/\s/g, ' ')
    // Las cifras y el estado pasan a ser las del mes.
    expect(texto()).toContain('Total a pagar')
    expect(texto()).toContain('Estado: Diciembre de 2026')
    const entidades = () => vista.findAll('ol[aria-label="Entidades"] button')
    expect(entidades().map((e) => e.text().split('S/')[0]?.trim())).toEqual([
      'Hidrandina Proveedor',
      'Otras entidades',
    ])
    expect(vista.findAll('tbody tr')).toHaveLength(2)

    // Al elegir una entidad, todo se queda con lo suyo; al tocarla otra vez, se suelta.
    await entidades()[0]?.trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({ mes: '2026-12', entidad: 'ruc:20132023540' })
    expect(entidades()[0]?.attributes('aria-pressed')).toBe('true')
    expect(texto()).toContain('Cuotas de Hidrandina en diciembre de 2026')
    expect(vista.findAll('tbody tr').map((f) => f.text())).toEqual([
      expect.stringContaining('Luz de la casa'),
    ])
    expect(texto()).toContain('100% del total, 1 de 1 cuotas')
    await entidades()[0]?.trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({ mes: '2026-12' })

    // Volver regresa al gráfico de los meses, con el foco en el mes de donde se vino.
    await vista.get('button[aria-label="Volver a todos los meses"]').trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.fullPath).toBe('/reportes')
    expect(document.activeElement?.getAttribute('data-mes')).toBe('2026-12')
    expect(texto()).toContain('Total del año')
  })

  it('abre el mes de la dirección y pasa al mes anterior', async () => {
    const api = simularApi({
      '/reportes/mensual': () => respuesta(200, SERIE),
      '/reportes/mensual/2026-12': () => respuesta(200, REPORTE),
      '/reportes/mensual/2026-11': () =>
        respuesta(200, { ...REPORTE, resumen: SERIE.meses[10], cuotas: [], entidades: [] }),
    })
    const { vista, router } = await montar('/reportes?mes=2026-12')

    expect(vista.findAll('ol[aria-label="Entidades"] button')).toHaveLength(2)
    expect(vista.find('button[aria-label="Ver Enero de 2027"]').exists()).toBe(false)
    await vista.get('button[aria-label="Ver Noviembre de 2026"]').trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({ mes: '2026-11' })
    expect(vista.text()).toContain('Ninguna deuda registrada vence en este mes.')
    expect(api).toHaveBeenCalledWith('/api/v1/reportes/mensual/2026-11', expect.anything())
  })

  it('si falla la carga ofrece volver a intentar', async () => {
    simularApi({ '/reportes/mensual': () => respuesta(500, {}) })
    const { vista } = await montar('/reportes')
    expect(vista.text()).toContain('No pudimos cargar tus reportes')
  })
})

describe('ReporteMesView', () => {
  beforeEach(() => setActivePinia(createPinia()))
  afterEach(() => {
    vi.unstubAllGlobals()
    document.body.innerHTML = ''
  })

  it('lista las cuotas del mes con su estado y descarga el PDF', async () => {
    const api = simularApi({
      '/reportes/mensual/2026-12': () => respuesta(200, REPORTE),
      '/reportes/mensual/2026-12/pdf': () =>
        // Texto y no un Blob: en Node 22, Response no acepta el Blob de jsdom.
        new Response('%PDF-1.4', { headers: { 'Content-Type': 'application/pdf' } }),
    })
    const crear = vi.fn(() => 'blob:pdf')
    vi.stubGlobal('URL', Object.assign(URL, { createObjectURL: crear, revokeObjectURL: vi.fn() }))
    const clics = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {})
    const { vista } = await montar('/reportes/2026-12')

    expect(vista.get('h1').text()).toBe('Diciembre de 2026')
    const filas = vista.findAll('tbody tr').map((f) => f.text())
    expect(filas[0]).toContain('Luz de la casa')
    expect(filas[0]).toContain('Pagada')
    expect(filas[0]).toContain('por Lucía Vega')
    expect(filas[0]).toContain('Hidrandina')
    expect(filas[1]).toContain('Otras entidades')
    expect(filas[1]).toContain('cuota 2 de 6')
    expect(filas[1]).toContain('Pendiente')
    expect(vista.text()).toContain('78%')
    expect(vista.get('nav[aria-label="Ruta"]').text()).toContain('Reportes')
    // Diciembre es el mes en curso: no hay un mes siguiente que revisar.
    expect(vista.find('a[aria-label="Ver Enero de 2027"]').exists()).toBe(false)

    const boton = vista.findAll('button').find((b) => b.text().includes('Descargar PDF'))
    await boton?.trigger('click')
    await flushPromises()
    expect(api).toHaveBeenCalledWith('/api/v1/reportes/mensual/2026-12/pdf', expect.anything())
    expect(crear).toHaveBeenCalled()
    expect(clics).toHaveBeenCalled()
    clics.mockRestore()
  })

  it('busca y filtra las cuotas, y cambia de mes desde el selector', async () => {
    simularApi({ '/reportes/mensual/2026-12': () => respuesta(200, REPORTE) })
    const { vista, router } = await montar('/reportes/2026-12')

    await vista.get('input[type="search"]').setValue('lúz')
    expect(vista.findAll('tbody tr').map((f) => f.text())).toHaveLength(1)
    await vista.get('input[type="search"]').setValue('hidrandina')
    expect(vista.findAll('tbody tr').map((f) => f.text())).toHaveLength(1)
    await vista.get('input[type="search"]').setValue('')

    const pendientes = vista.findAll('button').find((b) => b.text().startsWith('Pendiente'))!
    await pendientes.trigger('click')
    expect(pendientes.attributes('aria-pressed')).toBe('true')
    expect(vista.findAll('tbody tr').every((f) => f.text().includes('Pendiente'))).toBe(true)
    expect(vista.text()).toMatch(/Mostrando \d+ de \d+ cuotas/)

    await vista.get('select').setValue('2026-11')
    await flushPromises()
    expect(router.currentRoute.value.fullPath).toBe('/reportes/2026-11')
  })

  it('un mes mal escrito no pide nada y lo explica', async () => {
    const api = simularApi({})
    const { vista } = await montar('/reportes/diciembre')
    expect(api).not.toHaveBeenCalled()
    expect(vista.text()).toContain('Ese mes no tiene reporte')
  })
})
