<template>
  <div class="flex items-center gap-2 rounded bg-surface-gray-1 px-3 py-2">
    <div class="w-24 shrink-0 text-xs text-ink-gray-5">{{ label }}</div>
    <code class="flex-1 truncate text-xs">{{ shown }}</code>
    <Button v-if="masked" size="sm" variant="subtle" @click="$emit('reveal')">Reveal</Button>
    <Button
      v-else-if="value"
      size="sm"
      variant="subtle"
      :icon-left="copied ? 'check' : 'copy'"
      @click="copy"
    >
      {{ copied ? 'Copied' : 'Copy' }}
    </Button>
  </div>
</template>

<script setup>
import { computed, ref } from 'vue'

const props = defineProps({
  label: String,
  value: String,
  masked: { type: Boolean, default: false },
})
defineEmits(['reveal'])

const copied = ref(false)
const shown = computed(() => {
  if (props.masked) return '••••••••••••'
  return props.value || '—'
})

async function copy() {
  // navigator.clipboard is unavailable outside a secure context, which a
  // plain-HTTP internal deployment is — fail quietly rather than throwing.
  try {
    await navigator.clipboard.writeText(props.value)
    copied.value = true
    setTimeout(() => (copied.value = false), 1500)
  } catch (e) {
    /* no clipboard available */
  }
}
</script>
