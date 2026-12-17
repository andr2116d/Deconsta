import { describe, expect, it } from 'vitest'

import { formatearSoles as soles } from '@/features/reglas/importes'

import { conMora, moraDeCuota, totalConMora } from '../formato'
import type { CuotaReporte } from '../types'

const cuota = (cambios: Partial<CuotaReporte>): CuotaReporte => ({
  deuda_id: 'd1',
  concepto: 'Alquiler',
  categoria: null,
  cuota: 1,
  cuotas: 1,
  importe: '100.00',
  vence_el: '2026-12-12',
  estado: 'vencida',
  pagado_el: null,
  pagado_por: null,
  entidad: null,
  mora: '0.00',
  mora_pendiente: '0.00',
  mora_diaria: '1.00',
  mora_hoy: '4.00',
  dias_atraso: 4,
  total: '104.00',
  ...cambios,
})

describe('la mora de cada cuota del reporte', () => {
  it('sin pagar dice la mora de hoy, sus días y su tasa', () => {
    expect(moraDeCuota(cuota({}))).toMatchObject({
      cifra: soles('4.00'),
      detalle: 'a hoy · 4 días × 1 %',
    })
  })

  it('pagada con mora dice cuánto se pagó y cuánto falta', () => {
    const pagada = cuota({
      estado: 'pagada',
      mora: '2.00',
      mora_pendiente: '2.00',
      mora_hoy: '0.00',
    })
    expect(moraDeCuota(pagada)).toMatchObject({
      cifra: soles('2.00'),
      detalle: `pagada · faltan ${soles('2.00')}`,
    })
  })

  it('pagada sin la mora la muestra pendiente', () => {
    const pendiente = cuota({ estado: 'pagada', mora_pendiente: '4.00', mora_hoy: '0.00' })
    expect(moraDeCuota(pendiente)).toMatchObject({
      cifra: soles('4.00'),
      detalle: 'pendiente · 4 días tarde',
    })
  })

  it('sin tasa no cobra mora y no cuenta para el filtro', () => {
    const sinTasa = cuota({ mora_diaria: null, mora_hoy: '0.00', total: '100.00' })
    expect(moraDeCuota(sinTasa).cifra).toBe('No cobra')
    expect(conMora(sinTasa)).toBe(false)
    expect(conMora(cuota({}))).toBe(true)
  })

  it('la barra de una entidad crece con toda su mora', () => {
    const cifras = {
      total: '300.00',
      pagado: '100.00',
      por_pagar: '200.00',
      vencido: '200.00',
      cuotas: 3,
      cuotas_pagadas: 1,
      mora: '1.00',
      mora_pendiente: '2.00',
      mora_hoy: '3.00',
    }
    expect(totalConMora(cifras)).toBe(306)
  })
})
