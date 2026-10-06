<template>
  <aside
    class="flex w-56 shrink-0 flex-col justify-between border-r border-outline-gray-2 bg-surface-gray-1 p-3"
  >
    <div>
      <div class="mb-4 flex items-center gap-2 px-2 pt-1">
        <div
          class="flex h-7 w-7 items-center justify-center rounded bg-surface-gray-7 text-xs font-semibold text-ink-white"
        >
          WA
        </div>
        <span class="text-base font-semibold">Gateway</span>
      </div>

      <nav class="flex flex-col gap-0.5">
        <router-link
          v-for="item in nav"
          :key="item.to"
          :to="item.to"
          class="flex items-center gap-2 rounded px-2 py-1.5 text-sm text-ink-gray-7 hover:bg-surface-gray-2"
          active-class="bg-surface-gray-3 font-medium text-ink-gray-9"
        >
          <FeatherIcon :name="item.icon" class="h-4 w-4" />
          {{ item.label }}
        </router-link>
      </nav>
    </div>

    <!-- Node health is the first thing to check when sending stops working,
         so it lives permanently in the chrome rather than behind a page. -->
    <div class="rounded border border-outline-gray-2 bg-surface-white p-2.5">
      <div class="flex items-center justify-between">
        <span class="text-xs text-ink-gray-6">Node</span>
        <Badge :theme="nodeOk ? 'green' : 'red'" variant="subtle" size="sm">
          {{ nodeOk ? 'healthy' : 'unreachable' }}
        </Badge>
      </div>
      <p v-if="!nodeOk" class="mt-1 text-xs leading-4 text-ink-gray-5">
        The Go service is not answering. Sending will fail.
      </p>
    </div>
  </aside>
</template>

<script setup>
import { computed, onMounted, onUnmounted } from 'vue'
import { createResource } from 'frappe-ui'

const nav = [
  { to: '/instances', label: 'Instances', icon: 'smartphone' },
  { to: '/messages', label: 'Messages', icon: 'message-square' },
  { to: '/usage', label: 'AI usage', icon: 'bar-chart-2' },
  { to: '/billing', label: 'Billing', icon: 'credit-card' },
  { to: '/settings', label: 'Settings', icon: 'settings' },
]

const health = createResource({
  url: 'wa_gateway.api.node_health',
  auto: true,
})

const nodeOk = computed(() => {
  const d = health.data
  if (!d) return false
  return d === true || d.ok === true || d.status === 'ok'
})

// Poll rather than push: the node's health is not a Frappe document, so
// there is no realtime event to subscribe to.
let timer
onMounted(() => {
  timer = setInterval(() => health.reload(), 30000)
})
onUnmounted(() => clearInterval(timer))
</script>
