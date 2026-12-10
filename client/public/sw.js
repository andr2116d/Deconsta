/*
 * Trabajador de Deconsta: muestra los avisos del servidor (Web Push) aunque la aplicación esté
 * cerrada, como las cuotas que vencen hoy. Al tocar un aviso, abre o enfoca Deconsta en la
 * pantalla donde se atiende. No guarda nada en caché: la aplicación siempre se pide al servidor.
 */

self.addEventListener('install', () => self.skipWaiting())
self.addEventListener('activate', (evento) => evento.waitUntil(self.clients.claim()))

self.addEventListener('push', (evento) => {
  let datos = {}
  try {
    datos = evento.data ? evento.data.json() : {}
  } catch {
    datos = { cuerpo: evento.data ? evento.data.text() : '' }
  }
  evento.waitUntil(
    self.registration.showNotification(datos.titulo || 'Deconsta', {
      body: datos.cuerpo || '',
      icon: '/icon-192.png',
      lang: 'es',
      tag: datos.etiqueta,
      renotify: Boolean(datos.etiqueta),
      data: { url: datos.url || '/' },
    }),
  )
})

self.addEventListener('notificationclick', (evento) => {
  evento.notification.close()
  const destino = new URL(evento.notification.data?.url || '/', self.location.origin).href
  evento.waitUntil(
    (async () => {
      const ventanas = await self.clients.matchAll({ type: 'window', includeUncontrolled: true })
      const abierta = ventanas.find((v) => new URL(v.url).origin === self.location.origin)
      if (abierta) {
        await abierta.focus()
        if ('navigate' in abierta) await abierta.navigate(destino)
        return
      }
      await self.clients.openWindow(destino)
    })(),
  )
})
