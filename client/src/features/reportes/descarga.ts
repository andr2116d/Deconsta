import { descargarPdf } from './api/reportes'

/** Descarga el reporte del mes «AAAA-MM» en PDF con un nombre que dice de qué mes es. */
export async function guardarPdf(mes: string): Promise<void> {
  const archivo = await descargarPdf(mes)
  const enlace = document.createElement('a')
  enlace.href = URL.createObjectURL(archivo)
  enlace.download = `deconsta-reporte-${mes}.pdf`
  enlace.click()
  URL.revokeObjectURL(enlace.href)
}
