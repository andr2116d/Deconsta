import type { Moneda, TarjetaGuardada, TipoBilletera, TipoCuenta } from './types'

export const BILLETERAS: Record<TipoBilletera, string> = { yape: 'Yape', plin: 'Plin' }
export const TIPOS_CUENTA: Record<TipoCuenta, string> = {
  ahorros: 'Ahorros',
  corriente: 'Corriente',
}
export const MONEDAS: Record<Moneda, string> = { PEN: 'Soles', USD: 'Dólares' }
export const MARCAS: Record<TarjetaGuardada['marca'], string> = {
  visa: 'Visa',
  mastercard: 'Mastercard',
  amex: 'American Express',
  diners: 'Diners Club',
  otra: 'Tarjeta',
}

/** «987 654 321». */
export const celular = (numero: string) => numero.replace(/^(\d{3})(\d{3})(\d{3})$/, '$1 $2 $3')

/** «4111 1111 1111 1111» (American Express: 4-6-5). */
export function numeroTarjeta(numero: string): string {
  const digitos = numero.replace(/\D/g, '')
  if (/^3[47]/.test(digitos)) {
    return [digitos.slice(0, 4), digitos.slice(4, 10), digitos.slice(10, 15)]
      .filter(Boolean)
      .join(' ')
  }
  return digitos.replace(/(\d{4})(?=\d)/g, '$1 ')
}

export const vence = (t: Pick<TarjetaGuardada, 'vence_mes' | 'vence_anio'>) =>
  `${String(t.vence_mes).padStart(2, '0')}/${String(t.vence_anio).slice(-2)}`

/** La misma revisión que el servidor (SUNAT): 11 dígitos, prefijo y dígito verificador. */
export function rucValido(ruc: string): boolean {
  if (!/^\d{11}$/.test(ruc) || !['10', '15', '16', '17', '20'].includes(ruc.slice(0, 2))) {
    return false
  }
  const pesos = [5, 4, 3, 2, 7, 6, 5, 4, 3, 2]
  const suma = pesos.reduce((total, peso, i) => total + peso * Number(ruc[i]), 0)
  return (11 - (suma % 11)) % 10 === Number(ruc[10])
}
