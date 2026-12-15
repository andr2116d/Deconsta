import { describe, expect, it } from 'vitest'

import { celular, esBcp, numeroTarjeta, rucValido, vence } from '../formato'

describe('formato de proveedores y tarjeta', () => {
  it('revisa el RUC con su dígito verificador', () => {
    expect(rucValido('20132023540')).toBe(true)
    expect(rucValido('20100047218')).toBe(true)
    expect(rucValido('20132023541')).toBe(false)
    expect(rucValido('30132023540')).toBe(false)
    expect(rucValido('2013202354')).toBe(false)
  })

  it('agrupa los números como se leen', () => {
    expect(numeroTarjeta('4111111111111111')).toBe('4111 1111 1111 1111')
    expect(numeroTarjeta('378282246310005')).toBe('3782 822463 10005')
    expect(celular('987654321')).toBe('987 654 321')
    expect(vence({ vence_mes: 3, vence_anio: 2030 })).toBe('03/30')
  })

  it('reconoce el BCP elegido de la lista o escrito a mano', () => {
    expect(esBcp('BCP')).toBe(true)
    expect(esBcp('Banco de Crédito del Perú')).toBe(true)
    expect(esBcp(' b.c.p ')).toBe(false)
    expect(esBcp('BBVA')).toBe(false)
  })
})
