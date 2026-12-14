<script setup lang="ts">
import BaseIcono from '@/shared/components/BaseIcono.vue'

/** Recuerda, sin alarmar, cómo viajan y se guardan estos datos. */
defineProps<{ texto?: string }>()
</script>

<template>
  <p
    class="flex items-start gap-2.5 rounded-[12px] border border-exito/25 bg-exito-fondo px-4 py-3 text-[12px] text-exito"
  >
    <BaseIcono nombre="candado" class="mt-0.5 size-4 shrink-0" />
    <span>
      {{
        texto ??
        'Cifrado de punta a punta: estos datos viajan cifrados desde tu navegador, se guardan cifrados y solo se descifran aquí, en tu pantalla.'
      }}
    </span>
  </p>
</template>
