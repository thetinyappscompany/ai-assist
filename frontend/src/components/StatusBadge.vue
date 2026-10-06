<template>
  <Badge :theme="theme" variant="subtle" size="sm">{{ status || 'Unknown' }}</Badge>
</template>

<script setup>
import { computed } from 'vue'

const props = defineProps({ status: String })

// Mirrors the Select options on WhatsApp Instance / WhatsApp Message so a new
// status renders as neutral rather than throwing.
const THEMES = {
  Connected: 'green',
  Pairing: 'orange',
  Disconnected: 'gray',
  Sent: 'blue',
  Delivered: 'green',
  Read: 'green',
  Queued: 'orange',
  Failed: 'red',
  Received: 'blue',
}

const theme = computed(() => THEMES[props.status] || 'gray')
</script>
