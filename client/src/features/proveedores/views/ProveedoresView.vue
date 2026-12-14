<script setup lang="ts">
import { computed, onMounted, ref, useId, watch } from 'vue'
import { RouterLink, useRouter } from 'vue-router'

import { useSesionStore } from '@/features/acceso/stores/sesion'
import { ErrorApi } from '@/shared/api/http'
import BaseAviso from '@/shared/components/BaseAviso.vue'
import BaseBoton from '@/shared/components/BaseBoton.vue'
import BaseIcono from '@/shared/components/BaseIcono.vue'

import { listarProveedores } from '../api/proveedores'
import SelloCifrado from '../components/SelloCifrado.vue'
import { BILLETERAS } from '../formato'
import type { ProveedorResumen } from '../types'

/**
 * Los proveedores del espacio: a quiénes se paga con factura y cómo. Al registrar una deuda, el RUC
 * del documento los reconoce. Todo llega cifrado y se descifra solo en este navegador.
 */
const router = useRouter()
const sesion = useSesionStore()

const proveedores = ref<ProveedorResumen[] | null>(null)
const archivados = ref(false)
const busqueda = ref('')
const fallo = ref(false)
const cargando = ref(false)
const idBusqueda = useId()

const normal = (texto: string) => texto.normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase()
const visibles = computed(() => {
  const termino = normal(busqueda.value.trim())
  return (proveedores.value ?? []).filter(
    (p) => !termino || normal(`${p.nombre} ${p.razon_social} ${p.ruc}`).includes(termino),
  )
})
const activos = computed(() => (proveedores.value ?? []).filter((p) => !p.archivado).length)

async function cargar() {
  cargando.value = true
  fallo.value = false
  try {
    proveedores.value = await listarProveedores(archivados.value)
  } catch (error) {
    if (error instanceof ErrorApi && error.codigo === 'NO_AUTENTICADO') {
      sesion.olvidar()
      void router.replace({ name: 'inicio-sesion' })
      return
    }
    fallo.value = true
  } finally {
    cargando.value = false
  }
}

onMounted(cargar)
watch(archivados, cargar)
</script>

<template>
  <section aria-labelledby="titulo-seccion">
    <header class="mb-6 flex flex-col gap-4 sm:mb-8 sm:flex-row sm:items-end sm:justify-between">
      <div class="flex items-start gap-4">
        <span
          aria-hidden="true"
          class="grid size-12 shrink-0 place-items-center rounded-[14px] bg-acento-suave text-acento"
        >
          <BaseIcono nombre="proveedor" class="size-6" />
        </span>
        <div>
          <h1
            id="titulo-seccion"
            tabindex="-1"
            class="text-[26px] leading-tight font-extrabold tracking-[-0.03em] focus:outline-none sm:text-[32px]"
          >
            Proveedores
          </h1>
          <p class="mt-1 max-w-[60ch] text-[13px] text-secundario">
            A quiénes pagas con factura y cómo pagarles. Cuando tu asistente suba una factura de uno
            de ellos, Deconsta lo reconocerá por su RUC.
          </p>
        </div>
      </div>
      <RouterLink
        :to="{ name: 'registrar-proveedor' }"
        class="inline-flex min-h-11 items-center gap-2 self-start rounded-[9px] bg-acento px-4 text-[13px] font-bold text-white transition-colors duration-200 hover:bg-acento-hover sm:self-auto"
      >
        <BaseIcono nombre="mas" class="size-4" />
        Registrar proveedor
      </RouterLink>
    </header>

    <SelloCifrado class="mb-4" />

    <div v-if="fallo && !proveedores" class="flex flex-col items-start gap-3">
      <BaseAviso tono="error" titulo="No pudimos cargar tus proveedores" class="w-full">
        Revisa tu conexión y vuelve a intentarlo.
      </BaseAviso>
      <BaseBoton variante="secundario" :cargando="cargando" @click="cargar">
        Volver a intentar
      </BaseBoton>
    </div>

    <div
      v-else-if="!proveedores"
      aria-hidden="true"
      class="h-[260px] rounded-[16px] border border-borde bg-white motion-safe:animate-pulse"
    />

    <section
      v-else
      aria-labelledby="titulo-lista"
      class="overflow-hidden rounded-[16px] border border-borde bg-white"
    >
      <div
        class="flex flex-col gap-3 px-5 pt-5 pb-3 sm:px-6 lg:flex-row lg:items-center lg:justify-between"
      >
        <h2 id="titulo-lista" class="flex items-center gap-2 text-[15px] font-extrabold">
          <BaseIcono nombre="lista" class="size-4 text-acento" />
          {{ activos }} {{ activos === 1 ? 'proveedor activo' : 'proveedores activos' }}
        </h2>
        <div class="flex flex-col gap-2 sm:flex-row sm:items-center">
          <label
            class="inline-flex min-h-11 cursor-pointer items-center gap-2 text-[13px] font-bold text-secundario"
          >
            <input v-model="archivados" type="checkbox" class="size-4 accent-acento" />
            Ver archivados
          </label>
          <label
            :for="idBusqueda"
            class="flex min-h-11 items-center gap-2 rounded-[9px] border border-control bg-white px-3 focus-within:border-acento lg:w-[300px]"
          >
            <BaseIcono nombre="buscar" class="size-4 text-secundario" />
            <span class="sr-only">Buscar por nombre o RUC</span>
            <input
              :id="idBusqueda"
              v-model="busqueda"
              type="search"
              placeholder="Buscar por nombre o RUC"
              class="min-w-0 flex-1 bg-transparent text-[13px] outline-none"
            />
          </label>
        </div>
      </div>

      <div
        v-if="!proveedores.length"
        class="flex flex-col items-center border-t border-borde px-6 py-12 text-center"
      >
        <span
          aria-hidden="true"
          class="grid size-14 place-items-center rounded-[16px] bg-acento-suave text-acento"
        >
          <BaseIcono nombre="proveedor" class="size-6" />
        </span>
        <p class="mt-5 text-[18px] font-extrabold">Registra tu primer proveedor.</p>
        <p class="mt-2 max-w-[46ch] text-[13px] text-secundario">
          Su RUC, su contacto y cómo pagarle. Desde ese momento, sus facturas se reconocen solas.
        </p>
      </div>

      <ul v-else class="divide-y divide-borde border-t border-borde">
        <li v-for="p in visibles" :key="p.id">
          <RouterLink
            :to="{ name: 'proveedor', params: { id: p.id } }"
            class="group flex flex-wrap items-center gap-x-4 gap-y-2 px-5 py-4 transition-colors hover:bg-rosa-suave sm:px-6"
          >
            <span
              aria-hidden="true"
              class="grid size-10 shrink-0 place-items-center rounded-[11px] bg-fondo text-[15px] font-extrabold text-acento"
            >
              {{ p.nombre.charAt(0).toUpperCase() }}
            </span>
            <span class="min-w-0 flex-1">
              <strong class="block truncate text-[14px] font-extrabold">
                {{ p.nombre }}
                <span
                  v-if="p.archivado"
                  class="ml-2 rounded-full bg-fondo px-2 py-0.5 text-[10px] font-bold text-secundario"
                >
                  Archivado
                </span>
              </strong>
              <small class="block text-[12px] text-secundario tabular-nums">RUC {{ p.ruc }}</small>
            </span>
            <span class="flex flex-wrap gap-2">
              <span
                v-if="p.billetera"
                class="inline-flex items-center gap-1.5 rounded-full bg-fondo px-2.5 py-1 text-[11px] font-bold"
              >
                <BaseIcono nombre="billetera" class="size-3.5 text-acento" />
                {{ BILLETERAS[p.billetera.tipo] }} {{ p.billetera.numero }}
              </span>
              <span
                v-if="p.cuenta"
                class="inline-flex items-center gap-1.5 rounded-full bg-fondo px-2.5 py-1 text-[11px] font-bold"
              >
                <BaseIcono nombre="banco" class="size-3.5 text-acento" />
                {{ p.cuenta.banco }} {{ p.cuenta.numero }}
              </span>
              <span
                v-if="!p.billetera && !p.cuenta"
                class="rounded-full bg-aviso-fondo px-2.5 py-1 text-[11px] font-bold text-aviso"
              >
                Sin medio de pago
              </span>
            </span>
            <BaseIcono
              nombre="derecha"
              class="size-4 shrink-0 text-acento transition-transform group-hover:translate-x-0.5 motion-reduce:transition-none"
            />
          </RouterLink>
        </li>
        <li v-if="!visibles.length" class="px-6 py-8 text-center text-[13px] text-secundario">
          Ningún proveedor coincide con la búsqueda.
        </li>
      </ul>
    </section>
  </section>
</template>
