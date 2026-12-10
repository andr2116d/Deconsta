<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import { useSesionStore } from '@/features/acceso/stores/sesion'
import BaseAviso from '@/shared/components/BaseAviso.vue'
import BaseBoton from '@/shared/components/BaseBoton.vue'
import BaseDialogo from '@/shared/components/BaseDialogo.vue'
import BaseIcono from '@/shared/components/BaseIcono.vue'

import { activarAvisos, desactivarAvisos, estadoAvisos, type EstadoAvisos } from '../dispositivo'

/**
 * Avisos en este dispositivo. «invitacion»: una tarjeta que se puede descartar, solo mientras no
 * estén activos. «ajuste»: una fila que siempre dice su estado y permite apagarlos.
 */
const props = withDefaults(defineProps<{ modo?: 'invitacion' | 'ajuste' }>(), {
  modo: 'ajuste',
})

const DESCARTADO = 'deconsta:avisos-dispositivo-descartado'

const sesion = useSesionStore()
const estado = ref<EstadoAvisos | null>(null)
const dialogo = ref(false)
const trabajando = ref(false)
const fallo = ref(false)
const recienActivado = ref(false)
const descartado = ref(localStorage.getItem(DESCARTADO) === '1')

const quienes = computed(() =>
  sesion.usuario?.rol === 'gerente' ? 'a ti y a tus asistentes' : 'a ti y al resto del equipo',
)
const visible = computed(() => {
  if (estado.value === null) return false
  if (props.modo === 'ajuste') return estado.value !== 'no_soportado'
  if (recienActivado.value) return true
  return !descartado.value && (estado.value === 'inactivo' || estado.value === 'instalar')
})

onMounted(async () => {
  estado.value = await estadoAvisos().catch((): EstadoAvisos => 'no_soportado')
})

async function activar() {
  trabajando.value = true
  fallo.value = false
  try {
    estado.value = await activarAvisos()
    recienActivado.value = estado.value === 'activo'
    dialogo.value = false
  } catch {
    fallo.value = true
  } finally {
    trabajando.value = false
  }
}

async function desactivar() {
  trabajando.value = true
  fallo.value = false
  try {
    estado.value = await desactivarAvisos()
    recienActivado.value = false
  } catch {
    fallo.value = true
  } finally {
    trabajando.value = false
  }
}

function descartar() {
  localStorage.setItem(DESCARTADO, '1')
  descartado.value = true
}
</script>

<template>
  <div v-if="visible">
    <BaseAviso
      v-if="modo === 'invitacion' && recienActivado"
      tono="exito"
      titulo="Avisos activados en este dispositivo"
    >
      Te avisaremos aquí de cada cuota que vence hoy, aunque Deconsta esté cerrado.
    </BaseAviso>

    <div
      v-else
      class="flex flex-col gap-4 rounded-[14px] border bg-white p-4 sm:flex-row sm:items-center sm:gap-5 sm:p-5"
      :class="modo === 'invitacion' ? 'border-acento/30' : 'border-borde'"
    >
      <span
        aria-hidden="true"
        class="grid size-11 shrink-0 place-items-center rounded-xl"
        :class="estado === 'activo' ? 'bg-exito-fondo text-exito' : 'bg-acento-suave text-acento'"
      >
        <BaseIcono nombre="avisos" class="size-5" />
      </span>
      <div class="min-w-0 flex-1">
        <p class="text-[14px] font-extrabold">
          <template v-if="estado === 'activo'">Avisos activos en este dispositivo</template>
          <template v-else>Recibe aquí lo que vence hoy</template>
        </p>
        <p class="mt-0.5 text-[12px] text-secundario">
          <template v-if="estado === 'activo'">
            Te avisaremos de cada cuota que vence hoy, aunque Deconsta esté cerrado.
          </template>
          <template v-else-if="estado === 'bloqueado'">
            El navegador los tiene bloqueados. Permítelos desde la configuración del sitio (el
            candado junto a la dirección) y vuelve a esta página.
          </template>
          <template v-else-if="estado === 'no_configurado'">
            Aún no están disponibles en este servidor. Siguen llegando a tu campana.
          </template>
          <template v-else-if="estado === 'instalar'">
            En iPhone y iPad llegan con Deconsta en tu pantalla de inicio: toca Compartir y luego
            «Agregar a inicio».
          </template>
          <template v-else>
            Un aviso en el celular o la computadora, {{ quienes }}, el día en que vence cada cuota
            sin pagar. Sin abrir Deconsta ni revisar el correo.
          </template>
        </p>
      </div>
      <div class="flex flex-wrap gap-2 sm:justify-end">
        <BaseBoton
          v-if="estado === 'activo'"
          variante="secundario"
          :cargando="trabajando"
          @click="desactivar"
        >
          Desactivar
        </BaseBoton>
        <BaseBoton
          v-else-if="estado === 'inactivo' || estado === 'instalar'"
          @click="dialogo = true"
        >
          Activar avisos
        </BaseBoton>
        <BaseBoton v-if="modo === 'invitacion'" variante="discreto" @click="descartar">
          Ahora no
        </BaseBoton>
      </div>
    </div>

    <BaseAviso v-if="fallo" tono="error" class="mt-3">
      No pudimos cambiar los avisos de este dispositivo. Revisa tu conexión y vuelve a intentarlo.
    </BaseAviso>

    <BaseDialogo
      :abierto="dialogo"
      titulo="Activa los avisos en este dispositivo"
      @cerrar="dialogo = false"
    >
      <template #icono><BaseIcono nombre="avisos" class="size-5" /></template>
      <template v-if="estado === 'instalar'">
        <ol class="mt-3 flex list-decimal flex-col gap-1.5 pl-5 text-[14px] text-secundario">
          <li>Toca el botón Compartir de Safari.</li>
          <li>Elige «Agregar a inicio» y confirma.</li>
          <li>Abre Deconsta desde el ícono nuevo y vuelve a activar los avisos.</li>
        </ol>
        <div class="mt-6 flex justify-end">
          <BaseBoton @click="dialogo = false">Entendido</BaseBoton>
        </div>
      </template>
      <template v-else>
        <p class="mt-3 text-[14px] text-secundario">
          Cuando una cuota venza hoy y aún no tenga un pago registrado, este dispositivo te avisará
          aunque Deconsta esté cerrado. Al continuar, el navegador te pedirá permiso: elige
          «Permitir».
        </p>
        <p class="mt-3 text-[12px] text-secundario">
          Puedes desactivarlos cuando quieras desde tus avisos.
        </p>
        <div class="mt-6 flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
          <BaseBoton variante="secundario" @click="dialogo = false">Cancelar</BaseBoton>
          <BaseBoton :cargando="trabajando" @click="activar">Continuar</BaseBoton>
        </div>
      </template>
    </BaseDialogo>
  </div>
</template>
