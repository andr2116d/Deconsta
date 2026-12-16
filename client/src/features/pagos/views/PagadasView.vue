<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'

import { useSesionStore } from '@/features/acceso/stores/sesion'
import { formatearFecha } from '@/features/deudas/catalogo'
import { formatearSoles } from '@/features/reglas/importes'
import { ErrorApi } from '@/shared/api/http'
import BaseAviso from '@/shared/components/BaseAviso.vue'
import BaseBoton from '@/shared/components/BaseBoton.vue'
import BaseIcono from '@/shared/components/BaseIcono.vue'

import { descargarComprobante, listarPagos } from '../api/pagos'
import DialogoPago from '../components/DialogoPago.vue'
import type { Pago } from '../types'

/**
 * Las deudas pagadas con el voucher que respalda cada pago: la foto subida o la constancia del
 * pago hecho desde Deconsta. Cada una abre su detalle.
 */
const router = useRouter()
const sesion = useSesionStore()

const pagos = ref<Pago[] | null>(null)
const fallo = ref<string | null>(null)
const busqueda = ref('')
const viendo = ref<string | null>(null)
// La miniatura de cada pago: su primer voucher, si es una imagen.
const miniaturas = ref<Record<string, string | 'pdf' | 'error'>>({})

const visibles = computed(() => {
  const texto = busqueda.value.trim().toLowerCase()
  return (pagos.value ?? []).filter((p) => !texto || p.concepto.toLowerCase().includes(texto))
})
const total = computed(() => visibles.value.reduce((suma, p) => suma + Number(p.importe), 0))

async function cargarMiniatura(pago: Pago) {
  const id = pago.comprobantes[0]
  if (!id || miniaturas.value[pago.id]) return
  try {
    const archivo = await descargarComprobante(id)
    miniaturas.value[pago.id] = archivo.type.startsWith('image/')
      ? URL.createObjectURL(archivo)
      : 'pdf'
  } catch {
    miniaturas.value[pago.id] = 'error'
  }
}

async function cargar() {
  fallo.value = null
  try {
    const lista = await listarPagos()
    pagos.value = lista.filter((p) => p.estado !== 'devuelto')
    for (const pago of pagos.value.slice(0, 40)) void cargarMiniatura(pago)
  } catch (error) {
    if (error instanceof ErrorApi && error.codigo === 'NO_AUTENTICADO') {
      sesion.olvidar()
      void router.replace({ name: 'inicio-sesion' })
      return
    }
    fallo.value = error instanceof ErrorApi ? error.message : 'No pudimos cargar los pagos.'
  }
}

onMounted(cargar)
onBeforeUnmount(() => {
  for (const url of Object.values(miniaturas.value)) {
    if (url !== 'pdf' && url !== 'error') URL.revokeObjectURL(url)
  }
})
</script>

<template>
  <section aria-labelledby="titulo-seccion">
    <header class="mb-6 flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
      <div>
        <h1
          id="titulo-seccion"
          tabindex="-1"
          class="text-[26px] leading-tight font-extrabold tracking-[-0.03em] focus:outline-none sm:text-[32px]"
        >
          Deudas pagadas
        </h1>
        <p class="mt-1 max-w-[62ch] text-[13px] text-secundario">
          Cada pago con su voucher: la foto que se subió o la constancia del pago hecho desde
          Deconsta. Toca uno para ver su detalle.
        </p>
      </div>
      <label class="flex flex-col gap-1.5 sm:w-[260px]">
        <span class="text-[12px] font-bold">Buscar</span>
        <input
          v-model="busqueda"
          type="search"
          placeholder="Concepto de la deuda"
          class="min-h-11 rounded-[7px] border border-control bg-white px-3 text-[14px] hover:border-tinta"
        />
      </label>
    </header>

    <div v-if="fallo" class="flex flex-col items-start gap-3">
      <BaseAviso tono="error" class="w-full">{{ fallo }}</BaseAviso>
      <BaseBoton variante="secundario" @click="cargar">Volver a intentar</BaseBoton>
    </div>

    <div
      v-else-if="!pagos"
      aria-hidden="true"
      class="grid gap-4 sm:grid-cols-2 lg:grid-cols-3 motion-safe:animate-pulse"
    >
      <div v-for="n in 6" :key="n" class="h-[260px] rounded-[14px] border border-borde bg-white" />
    </div>

    <div
      v-else-if="!visibles.length"
      class="flex flex-col items-center gap-3 rounded-[16px] border border-dashed border-borde bg-white px-6 py-14 text-center"
    >
      <span
        aria-hidden="true"
        class="grid size-12 place-items-center rounded-[14px] bg-acento-suave text-acento"
      >
        <BaseIcono nombre="documento" class="size-6" />
      </span>
      <p class="text-[14px] font-bold">
        {{ busqueda ? 'Ningún pago coincide con la búsqueda.' : 'Aún no hay deudas pagadas.' }}
      </p>
    </div>

    <template v-else>
      <p class="mb-3 text-[13px] font-extrabold text-secundario">
        {{ visibles.length }} {{ visibles.length === 1 ? 'pago' : 'pagos' }} ·
        {{ formatearSoles(total) }}
      </p>
      <ul class="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        <li v-for="p in visibles" :key="p.id">
          <button
            type="button"
            class="group flex h-full w-full cursor-pointer flex-col overflow-hidden rounded-[14px] border border-borde bg-white text-left transition hover:-translate-y-0.5 hover:shadow-[0_8px_20px_#30233014] motion-reduce:transition-none"
            :aria-label="`Ver el pago de ${p.concepto}`"
            @click="viendo = p.id"
          >
            <span class="grid h-[170px] place-items-center overflow-hidden bg-fondo">
              <img
                v-if="miniaturas[p.id] && !['pdf', 'error'].includes(miniaturas[p.id]!)"
                :src="miniaturas[p.id]"
                alt=""
                class="h-full w-full object-cover object-top"
              />
              <span v-else class="flex flex-col items-center gap-1 text-[11px] text-secundario">
                <BaseIcono nombre="documento" class="size-6 text-acento" />
                {{
                  miniaturas[p.id] === 'pdf'
                    ? 'Voucher en PDF'
                    : miniaturas[p.id] === 'error'
                      ? 'Sin vista previa'
                      : 'Cargando…'
                }}
              </span>
            </span>
            <span class="flex flex-1 flex-col gap-1 p-4">
              <strong class="truncate text-[14px]" :title="p.concepto">{{ p.concepto }}</strong>
              <span class="flex items-baseline justify-between gap-2">
                <span class="text-[12px] text-secundario">
                  {{ formatearFecha(p.pagado_el) }} · {{ p.registrado_por }}
                </span>
                <strong class="text-[15px] tabular-nums">{{ formatearSoles(p.importe) }}</strong>
              </span>
              <span v-if="Number(p.mora) > 0" class="text-[11px] text-error">
                Incluye {{ formatearSoles(p.mora) }} de mora
              </span>
              <span class="mt-1 inline-flex items-center gap-1 text-[12px] font-bold text-acento">
                Ver detalle
                <BaseIcono nombre="derecha" class="size-3.5" />
              </span>
            </span>
          </button>
        </li>
      </ul>
    </template>

    <DialogoPago v-if="viendo" :key="viendo" :pago-id="viendo" @cerrar="viendo = null" />
  </section>
</template>
