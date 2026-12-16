<script setup lang="ts">
import { computed, ref, useId, watch } from 'vue'

import BaseCampo from '@/shared/components/BaseCampo.vue'

import { ENTIDADES, ES_ENTIDAD } from '../formato'

/**
 * El banco, caja o financiera de una cuenta, elegido de la lista de entidades del Perú. Si no está,
 * «Otra entidad…» deja escribirla; un valor guardado que no está en la lista se muestra así. Con
 * `entidades`, solo esas y sin «Otra entidad…» (la cuenta del gerente: BCP o BBVA).
 */
const banco = defineModel<string>({ required: true })
const props = defineProps<{ error?: string; entidades?: Record<string, string[]> }>()
const lista = computed(() => props.entidades ?? ENTIDADES)
const conOtra = computed(() => !props.entidades)

const OTRA = '__otra__'
const id = useId()
const otra = ref(!props.entidades && Boolean(banco.value) && !ES_ENTIDAD(banco.value))
const eleccion = computed({
  get: () => (otra.value ? OTRA : banco.value),
  set: (valor: string) => {
    otra.value = valor === OTRA
    banco.value = otra.value ? '' : valor
  },
})

// Si el valor cambia desde fuera (al editar otra cuenta), se vuelve a decidir cómo mostrarlo.
watch(banco, (valor) => {
  if (conOtra.value && valor && !otra.value && !ES_ENTIDAD(valor)) otra.value = true
})
</script>

<template>
  <div>
    <label :for="id" class="mb-1.5 block text-[12px] font-bold">Banco</label>
    <select
      :id="id"
      v-model="eleccion"
      :aria-invalid="error && !otra ? 'true' : undefined"
      class="mb-4 min-h-11 w-full rounded-[7px] border bg-white px-2 text-[14px]"
      :class="error && !otra ? 'border-error' : 'border-control'"
    >
      <option value="" disabled>Elige tu banco</option>
      <optgroup v-for="(nombres, grupo) in lista" :key="grupo" :label="grupo">
        <option v-for="nombre in nombres" :key="nombre" :value="nombre">{{ nombre }}</option>
      </optgroup>
      <option v-if="conOtra" :value="OTRA">Otra entidad…</option>
    </select>
    <p v-if="error && !otra" class="-mt-3 mb-3 text-[12px] text-error">{{ error }}</p>
    <BaseCampo
      v-if="otra"
      v-model="banco"
      etiqueta="Nombre de la entidad"
      :maximo="80"
      :error="error"
    />
  </div>
</template>
