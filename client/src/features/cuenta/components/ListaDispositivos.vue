<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import * as api from '@/features/acceso/api/acceso'
import type { SesionAbierta } from '@/features/acceso/types'
import { ErrorApi } from '@/shared/api/http'
import BaseAviso from '@/shared/components/BaseAviso.vue'
import BaseBoton from '@/shared/components/BaseBoton.vue'

import { formatearFecha } from '../datos'

const emit = defineEmits<{ 'sesion-terminada': [] }>()

const sesiones = ref<SesionAbierta[] | null>(null)
const error = ref<string | null>(null)
const exito = ref<string | null>(null)
const cerrando = ref<string | null>(null)

const otras = computed(() => sesiones.value?.filter((s) => !s.actual) ?? [])

const MINUTO = 60_000
const HORA = 60 * MINUTO
const DIA = 24 * HORA

/** «Ahora», «hace 25 minutos», «hace 3 horas», «ayer», «hace 5 días» o la fecha. */
function usadaHace(sesion: SesionAbierta): string {
  if (sesion.actual) return 'Activa ahora'
  const pasado = Date.now() - new Date(sesion.usada_en).getTime()
  if (pasado < 15 * MINUTO) return 'Usada hace un momento'
  if (pasado < HORA) return `Usada hace ${Math.floor(pasado / MINUTO)} minutos`
  if (pasado < DIA) {
    const horas = Math.floor(pasado / HORA)
    return horas === 1 ? 'Usada hace 1 hora' : `Usada hace ${horas} horas`
  }
  if (pasado < 2 * DIA) return 'Usada ayer'
  if (pasado < 30 * DIA) return `Usada hace ${Math.floor(pasado / DIA)} días`
  return `Usada el ${formatearFecha(sesion.usada_en)}`
}

function duracion(sesion: SesionAbierta): string {
  return sesion.recordar
    ? 'Sesión mantenida: sigue iniciada mientras se use al menos una vez cada 90 días.'
    : `Sesión temporal: termina el ${formatearFecha(sesion.expira_en)} o al cerrar el navegador.`
}

function tratar(causa: unknown) {
  if (causa instanceof ErrorApi && causa.codigo === 'NO_AUTENTICADO') {
    emit('sesion-terminada')
    return
  }
  error.value =
    causa instanceof ErrorApi
      ? causa.message
      : 'No pudimos actualizar tus dispositivos. Inténtalo de nuevo.'
}

async function cargar() {
  try {
    sesiones.value = await api.listarSesiones()
  } catch (causa) {
    tratar(causa)
  }
}

async function cerrar(sesion: SesionAbierta) {
  cerrando.value = sesion.id
  error.value = exito.value = null
  try {
    await api.cerrarSesionDe(sesion.id)
    exito.value = `Cerraste la sesión en ${sesion.navegador ?? 'ese dispositivo'}.`
  } catch (causa) {
    // Ya estaba cerrada: la lista se actualiza igual.
    if (!(causa instanceof ErrorApi && causa.codigo === 'SESION_NO_ENCONTRADA')) tratar(causa)
  } finally {
    cerrando.value = null
  }
  await cargar()
}

async function cerrarOtras() {
  cerrando.value = 'otras'
  error.value = exito.value = null
  try {
    const { cerradas } = await api.cerrarOtrasSesiones()
    exito.value =
      cerradas === 1
        ? 'Cerraste la sesión en otro dispositivo.'
        : `Cerraste la sesión en ${cerradas} dispositivos.`
  } catch (causa) {
    tratar(causa)
  } finally {
    cerrando.value = null
  }
  await cargar()
}

onMounted(cargar)
</script>

<template>
  <div>
    <BaseAviso v-if="error" tono="error" class="mb-4">{{ error }}</BaseAviso>
    <BaseAviso v-if="exito" tono="exito" class="mb-4">
      {{ exito }} Ese dispositivo deja de recibir avisos.
    </BaseAviso>

    <p v-if="!sesiones" class="text-[13px] text-secundario">Cargando tus dispositivos…</p>
    <ul v-else class="flex flex-col divide-y divide-borde">
      <li
        v-for="sesion in sesiones"
        :key="sesion.id"
        class="flex flex-wrap items-center justify-between gap-3 py-3 first:pt-0 last:pb-0"
      >
        <div class="min-w-0">
          <p class="text-[14px] font-bold text-tinta">
            {{ sesion.navegador ?? 'Navegador sin identificar' }}
            <span
              v-if="sesion.actual"
              class="ml-1.5 rounded-full bg-fondo px-2 py-0.5 text-[11px] font-bold text-acento"
            >
              Este dispositivo
            </span>
          </p>
          <p class="mt-0.5 text-[12px] text-secundario">
            {{ usadaHace(sesion) }} · Iniciada el {{ formatearFecha(sesion.creada_en) }}
          </p>
          <p class="mt-0.5 text-[12px] text-secundario">{{ duracion(sesion) }}</p>
        </div>
        <BaseBoton
          v-if="!sesion.actual"
          variante="secundario"
          :cargando="cerrando === sesion.id"
          :deshabilitado="cerrando !== null"
          @click="cerrar(sesion)"
        >
          Cerrar sesión
        </BaseBoton>
      </li>
    </ul>

    <BaseBoton
      v-if="otras.length > 1"
      variante="discreto"
      class="mt-4"
      :cargando="cerrando === 'otras'"
      :deshabilitado="cerrando !== null"
      @click="cerrarOtras"
    >
      Cerrar la sesión en todos los demás
    </BaseBoton>
  </div>
</template>
