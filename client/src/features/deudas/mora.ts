/**
 * La mora diaria pactada, como en un banco: un porcentaje del importe por cada día de atraso,
 * desde el día siguiente al vencimiento y sin interés sobre interés. El backend la calcula; aquí
 * solo se valida lo que se escribe y se explica cuánto suma.
 */

export const TASA_MINIMA = 0.01
export const TASA_MAXIMA = 10

const limpiar = (valor: string | null | undefined) =>
  (valor ?? '').trim().replace(',', '.').replace(/%$/, '').trim()

/** «1 %», «0.5 %»: sin ceros que sobran. */
export function tasa(valor: string): string {
  return `${Number.parseFloat(limpiar(valor))} %`
}

/** Como el backend: vacío es sin mora; si no, de 0.01 a 10, con hasta dos decimales. */
export function errorTasa(valor: string | null | undefined): string | null {
  const texto = limpiar(valor)
  if (!texto) return null
  if (!/^\d+(\.\d+)?$/.test(texto))
    return 'Escribe el porcentaje diario con números, por ejemplo 1 o 0.5.'
  if (!/^\d+(\.\d{1,2})?$/.test(texto)) return 'Usa como máximo dos decimales, por ejemplo 0.25.'
  const numero = Number.parseFloat(texto)
  if (numero < TASA_MINIMA || numero > TASA_MAXIMA)
    return `La mora diaria va de ${TASA_MINIMA} % a ${TASA_MAXIMA} %.`
  return null
}

/** Lo que se envía: el número limpio, o null si no cobra mora. */
export function aTasa(valor: string | null | undefined): string | null {
  return limpiar(valor) || null
}

/** Cuánto suma un día de atraso: el porcentaje del importe, en soles. */
export function moraPorDia(importe: string, valor: string): number | null {
  const monto = Number.parseFloat(importe.replace(',', '.'))
  const porcentaje = Number.parseFloat(limpiar(valor))
  if (!Number.isFinite(monto) || !Number.isFinite(porcentaje) || monto <= 0 || porcentaje <= 0)
    return null
  return Math.round(monto * porcentaje) / 100
}
