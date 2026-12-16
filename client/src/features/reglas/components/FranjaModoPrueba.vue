<script setup lang="ts">
import { onMounted } from 'vue'

import BaseIcono from '@/shared/components/BaseIcono.vue'

import { useModoPruebaStore } from '../stores/modoPrueba'

/** Mientras el modo prueba está activo, una franja lo recuerda en todo el espacio. */
const modo = useModoPruebaStore()
onMounted(() => void modo.cargar().catch(() => undefined))
</script>

<template>
  <div
    v-if="modo.activo"
    role="status"
    class="flex items-center justify-center gap-2 bg-aviso px-4 py-1.5 text-center text-[12px] font-bold text-white"
  >
    <BaseIcono nombre="alerta" class="size-3.5 shrink-0" />
    <span class="sm:hidden">Modo prueba: verificaciones apagadas.</span>
    <span class="hidden sm:inline">
      Modo prueba: no se comprueba a nombre de quién están las cuentas y se aceptan boletas de
      prueba. Apágalo antes de usar Deconsta de verdad.
    </span>
  </div>
</template>
