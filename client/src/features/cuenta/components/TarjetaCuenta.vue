<script setup lang="ts">
// Contenedor de cada bloque de «Mi cuenta». Mientras llegan los datos muestra un esqueleto con la
// forma del formulario, sin anunciarlo como contenido.
withDefaults(
  defineProps<{
    titulo: string
    descripcion?: string
    cargando?: boolean
    /** Para varios bloques lado a lado: menos aire y un título más chico. */
    compacta?: boolean
  }>(),
  { descripcion: undefined, cargando: false, compacta: false },
)
</script>

<template>
  <section
    class="rounded-[14px] border border-borde bg-white"
    :class="compacta ? 'p-5' : 'p-5 sm:p-7'"
    :aria-busy="cargando"
    :aria-label="titulo"
  >
    <div class="flex items-start justify-between gap-3">
      <h2
        class="leading-tight font-extrabold tracking-[-0.02em]"
        :class="compacta ? 'text-[16px]' : 'text-[19px]'"
      >
        {{ titulo }}
      </h2>
      <slot name="acciones" />
    </div>
    <p
      v-if="descripcion"
      class="mt-1 text-[13px] text-secundario"
      :class="compacta ? 'mb-4' : 'mb-6'"
    >
      {{ descripcion }}
    </p>
    <div v-else-if="compacta" class="mb-3" />
    <div
      v-if="cargando"
      aria-hidden="true"
      class="grid gap-4 motion-safe:animate-pulse sm:grid-cols-2"
    >
      <div v-for="n in 4" :key="n">
        <div class="mb-2 h-3 w-24 rounded bg-fondo" />
        <div class="h-[46px] rounded-[7px] bg-fondo" />
      </div>
    </div>
    <slot v-else />
  </section>
</template>
