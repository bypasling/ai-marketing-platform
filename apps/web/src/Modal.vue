<script setup lang="ts">
import { ref, onMounted, onBeforeUnmount } from 'vue'
import { X } from '@lucide/vue'
const props = defineProps<{ title: string; busy?: boolean }>()
const emit = defineEmits<{ close: [] }>()
const dialog = ref<HTMLDialogElement>()
onMounted(() => dialog.value?.showModal())
onBeforeUnmount(() => dialog.value?.close())
function close() {
  if (!props.busy) emit('close')
}
</script>
<template>
  <dialog ref="dialog" aria-labelledby="dialog-heading" @cancel.prevent="close">
    <div class="dialog-head">
      <h2 id="dialog-heading">{{ title }}</h2>
      <button class="icon" aria-label="关闭对话框" :disabled="busy" @click="close"><X /></button>
    </div>
    <slot />
  </dialog>
</template>
