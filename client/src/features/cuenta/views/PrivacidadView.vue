<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import { useSesionStore } from '@/features/acceso/stores/sesion'

import { obtenerDocumentos } from '@/features/incorporacion/api/incorporacion'
import LectorDocumento from '@/features/incorporacion/components/LectorDocumento.vue'
import type { DocumentoLegal } from '@/features/incorporacion/types'
import { useModoPruebaStore } from '@/features/reglas/stores/modoPrueba'
import { ErrorApi } from '@/shared/api/http'
import BaseAviso from '@/shared/components/BaseAviso.vue'
import BaseBoton from '@/shared/components/BaseBoton.vue'
import BaseIcono from '@/shared/components/BaseIcono.vue'

import TarjetaCuenta from '../components/TarjetaCuenta.vue'
import { formatearFecha } from '../datos'

// Constancia de lo que la cuenta aceptó: la versión vigente de cada documento y su fecha.
const documentos = ref<DocumentoLegal[] | null>(null)
const error = ref<string | null>(null)
const abierto = ref<DocumentoLegal | null>(null)
const cargando = ref(false)

async function cargar() {
  cargando.value = true
  error.value = null
  try {
    documentos.value = await obtenerDocumentos()
  } catch (fallo) {
    error.value =
      fallo instanceof ErrorApi ? fallo.message : 'No pudimos cargar los documentos aceptados.'
  } finally {
    cargando.value = false
  }
}

onMounted(cargar)

// El modo prueba, para una demostración: el gerente lo descubre tocando cinco veces el título.
// No se muestra en ningún otro lado: para apagarlo se vuelve a tocar el título.
const TOQUES = 5
const VENTANA_MS = 3000
const sesion = useSesionStore()
const modo = useModoPruebaStore()
const esGerente = computed(() => sesion.usuario?.rol === 'gerente')
const descubierto = ref(false)
const cambiando = ref(false)
const errorModo = ref<string | null>(null)
let toques: number[] = []

onMounted(() => {
  if (esGerente.value) void modo.cargar().catch(() => undefined)
})

function alTocar(evento: MouseEvent) {
  if (!esGerente.value || !(evento.target as HTMLElement).closest('h2')) return
  const ahora = Date.now()
  toques = [...toques.filter((t) => ahora - t < VENTANA_MS), ahora]
  if (toques.length >= TOQUES) {
    descubierto.value = true
    toques = []
  }
}

async function cambiarModo() {
  cambiando.value = true
  errorModo.value = null
  try {
    await modo.cambiar(!modo.activo)
  } catch (fallo) {
    errorModo.value =
      fallo instanceof ErrorApi ? fallo.message : 'No pudimos cambiar el modo prueba.'
  } finally {
    cambiando.value = false
  }
}
</script>

<template>
  <TarjetaCuenta
    titulo="Privacidad y autorizaciones"
    descripcion="Los documentos que aceptaste para usar Deconsta. Si publicamos una versión nueva, te pediremos aceptarla al ingresar."
    :cargando="documentos === null && !error"
    @click="alTocar"
  >
    <div v-if="error" class="flex flex-col items-start gap-3">
      <BaseAviso tono="error" class="w-full">{{ error }}</BaseAviso>
      <BaseBoton variante="secundario" :cargando="cargando" @click="cargar">Reintentar</BaseBoton>
    </div>
    <ul v-else-if="documentos" class="flex flex-col gap-3">
      <li
        v-for="documento in documentos"
        :key="documento.tipo"
        class="flex flex-col gap-3 rounded-[10px] border border-borde p-4 sm:flex-row sm:items-center"
      >
        <span
          aria-hidden="true"
          class="grid size-10 shrink-0 place-items-center rounded-[10px] bg-acento-suave text-acento"
        >
          <BaseIcono nombre="documento" class="size-5" />
        </span>
        <div class="min-w-0 flex-1">
          <p class="text-[14px] font-bold">{{ documento.titulo }}</p>
          <p class="text-[12px] text-secundario">{{ documento.resumen }}</p>
          <p
            class="mt-1 text-[12px] font-bold"
            :class="documento.aceptado_en ? 'text-exito' : 'text-aviso'"
          >
            Versión {{ documento.version }} ·
            {{
              documento.aceptado_en
                ? `aceptada el ${formatearFecha(documento.aceptado_en)}`
                : 'pendiente de aceptar'
            }}
          </p>
        </div>
        <BaseBoton variante="secundario" @click="abierto = documento">Leer</BaseBoton>
      </li>
    </ul>
    <p class="mt-5 text-[12px] text-secundario">
      Conforme a la Ley N.° 29733, puedes solicitar el acceso, la rectificación, la cancelación o la
      oposición al tratamiento de tus datos personales.
    </p>
    <section
      v-if="esGerente && descubierto"
      aria-labelledby="titulo-modo-prueba"
      class="mt-6 rounded-[12px] border p-4"
      :class="modo.activo ? 'border-aviso bg-aviso-fondo' : 'border-borde bg-fondo'"
    >
      <h3 id="titulo-modo-prueba" class="flex items-center gap-2 text-[14px] font-extrabold">
        <BaseIcono nombre="alerta" class="size-4 text-aviso" />
        Modo prueba {{ modo.activo ? 'activo' : '' }}
      </h3>
      <p class="mt-2 text-[12px]">Para una demostración. Mientras esté activo:</p>
      <ul class="mt-1 list-disc pl-5 text-[12px]">
        <li>Las transferencias a un proveedor no comprueban a nombre de quién está la cuenta.</li>
        <li>Tu billetera, tu tarjeta y tu cuenta se guardan sin comprobar que sean tuyas.</li>
        <li>Se aceptan boletas de prueba: solo se revisan el monto y la fecha.</li>
        <li>
          De los vouchers solo se revisa el monto, contra la cuota y su mora de hoy. El mismo
          voucher puede subirse más de una vez y los vouchers se suman.
        </li>
      </ul>
      <p class="mt-2 text-[12px] font-bold">
        No se muestra en ningún otro lado: para apagarlo, vuelve aquí. Apágalo antes de usar
        Deconsta de verdad.
      </p>
      <BaseAviso v-if="errorModo" tono="error" class="mt-3">{{ errorModo }}</BaseAviso>
      <BaseBoton
        class="mt-3"
        :variante="modo.activo ? 'principal' : 'secundario'"
        :cargando="cambiando"
        @click="cambiarModo"
      >
        {{ modo.activo ? 'Apagar el modo prueba' : 'Activar el modo prueba' }}
      </BaseBoton>
    </section>
    <LectorDocumento :documento="abierto" @cerrar="abierto = null" />
  </TarjetaCuenta>
</template>
