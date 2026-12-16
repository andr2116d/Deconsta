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

/** Las entidades del Perú donde se abre una cuenta, agrupadas como las publica la SBS. */
export const ENTIDADES: Record<string, string[]> = {
  Bancos: [
    'BCP',
    'BBVA',
    'Interbank',
    'Scotiabank',
    'Banco de la Nación',
    'BanBif',
    'Banco Pichincha',
    'Mibanco',
    'Banco Falabella',
    'Banco Ripley',
    'Banco GNB',
    'Banco de Comercio',
    'Banco Santander',
    'Citibank',
    'Alfin Banco',
    'ICBC Perú Bank',
    'Bank of China',
    'Banco BCI',
  ],
  'Cajas municipales': [
    'Caja Arequipa',
    'Caja Huancayo',
    'Caja Piura',
    'Caja Trujillo',
    'Caja Cusco',
    'Caja Sullana',
    'Caja Ica',
    'Caja Tacna',
    'Caja Maynas',
    'Caja Paita',
    'Caja del Santa',
    'Caja Metropolitana de Lima',
  ],
  Financieras: [
    'Financiera Confianza',
    'Compartamos Financiera',
    'Financiera Oh!',
    'Financiera Efectiva',
    'Financiera Qapaq',
    'Financiera ProEmpresa',
    'CrediScotia',
  ],
}

/** Los bancos de la cuenta del gerente: los que maneja el servicio de pagos. */
export const BANCOS_GERENTE: Record<string, string[]> = { Bancos: ['BCP', 'BBVA'] }

export const ES_ENTIDAD = (nombre: string) =>
  Object.values(ENTIDADES).some((grupo) => grupo.includes(nombre))

/** Si la entidad es el BCP, elegida de la lista o escrita a mano. */
export function esBcp(banco: string) {
  const limpio = banco
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .toLowerCase()
    .replace(/\./g, ' ')
    .split(/\s+/)
    .filter(Boolean)
    .join(' ')
  return ['bcp', 'banco de credito', 'banco de credito del peru'].includes(limpio)
}
