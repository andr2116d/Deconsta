<script setup lang="ts">
import { computed } from 'vue'

import { formatearSoles } from '@/features/reglas/importes'

export interface ParteEstado {
  clave: string
  etiqueta: string
  importe: number
  /** Clase de fondo de su barra, como «bg-exito». */
  color: string
}

/**
 * El estado del dinero en barras: arriba, el total partido en sus partes; debajo, cada parte con
 * su barra, su porcentaje y su importe. Cuando cambian las cifras, las barras se estiran hasta el
 * nuevo valor.
 */
const props = defineProps<{ partes: ParteEstado[]; titulo: string }>()

const total = computed(() => props.partes.reduce((suma, p) => suma + p.importe, 0))
const porcentaje = (importe: number) =>
  total.value ? Math.round((importe / total.value) * 100) : 0
</script>

<template>
  <figure class="m-0">
    <figcaption class="flex items-baseline justify-between gap-3">
      <span class="text-[12px] font-bold text-secundario">Total</span>
      <strong class="text-[24px] leading-none font-extrabold tracking-[-0.02em] tabular-nums">
        {{ formatearSoles(total) }}
      </strong>
    </figcaption>

    <!-- El total partido en sus partes, en una sola barra. -->
    <div
      role="img"
      :aria-label="titulo"
      class="mt-3 flex h-3 w-full overflow-hidden rounded-full bg-fondo"
    >
      <span
        v-for="p in partes"
        :key="p.clave"
        class="h-full transition-[width] duration-500 ease-out motion-reduce:transition-none"
        :class="p.color"
        :style="{ width: `${total ? (p.importe / total) * 100 : 0}%` }"
      />
    </div>

    <ul class="mt-5 flex flex-col gap-3.5">
      <li v-for="p in partes" :key="p.clave">
        <span class="flex items-baseline justify-between gap-3 text-[12px]">
          <span class="flex items-center gap-2 font-bold text-secundario">
            <i aria-hidden="true" class="size-2.5 shrink-0 rounded-[3px]" :class="p.color" />
            {{ p.etiqueta }}
          </span>
          <span class="tabular-nums">
            <strong class="text-[14px] font-extrabold text-tinta">
              {{ formatearSoles(p.importe) }}
            </strong>
            <span class="ml-1.5 text-secundario">{{ porcentaje(p.importe) }}%</span>
          </span>
        </span>
        <span aria-hidden="true" class="mt-1.5 block h-2 overflow-hidden rounded-full bg-fondo">
          <span
            class="block h-full rounded-full transition-[width] duration-500 ease-out motion-reduce:transition-none"
            :class="p.color"
            :style="{ width: `${porcentaje(p.importe)}%` }"
          />
        </span>
      </li>
    </ul>
  </figure>
</template>
