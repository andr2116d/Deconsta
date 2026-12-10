import './assets/main.css'

import { createApp } from 'vue'
import { createPinia } from 'pinia'

import App from './App.vue'
import { registrarTrabajador } from './features/notificaciones/dispositivo'
import router from './router'

const app = createApp(App)

app.use(createPinia())
app.use(router)

app.mount('#app')

// Muestra los avisos del servidor (Web Push) aunque la aplicación esté cerrada.
void registrarTrabajador()
