<template>
  <div class="rounded border border-outline-gray-2 px-4 py-3">
    <div class="text-xs text-ink-gray-5">{{ label }}</div>
    <div
      class="mt-1 text-xl font-semibold tabular-nums"
      :class="muted ? 'text-ink-gray-4' : 'text-ink-gray-9'"
    >
      {{ value }}
    </div>
  </div>
</template>

<script setup>
defineProps({ label: String, value: [String, Number], muted: Boolean })
</script>
