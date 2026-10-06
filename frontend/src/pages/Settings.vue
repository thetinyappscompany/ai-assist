<template>
  <div class="p-6">
    <h1 class="mb-1 text-xl font-semibold">Settings</h1>
    <p class="mb-6 text-sm text-ink-gray-6">
      One credential per tenant. The same key authenticates <b>both</b> the WhatsApp API and
      the AI proxy, so a client configures it once.
    </p>

    <div class="mb-4 max-w-sm">
      <FormControl
        type="select"
        v-model="selected"
        label="Tenant"
        :options="instanceOptions"
      />
    </div>

    <div v-if="selected" class="space-y-6">
      <section class="rounded border border-outline-gray-2 bg-surface-white p-4">
        <div class="mb-1 flex items-center justify-between">
          <h2 class="font-medium">API credentials</h2>
          <Button size="sm" variant="subtle" :loading="rotating" @click="rotate">Regenerate</Button>
        </div>
        <p class="mb-3 text-xs text-ink-gray-5">
          The secret is shown on request only. Regenerating invalidates the old pair
          immediately — update the client site at the same time.
        </p>
        <div class="space-y-2">
          <CopyRow label="API key" :value="creds.api_key" />
          <CopyRow
            label="API secret"
            :value="revealed ? creds.api_secret : '••••••••••••'"
            :masked="!revealed"
            @reveal="revealed = true"
          />
          <CopyRow label="Gateway URL" :value="origin" />
        </div>
      </section>

      <section class="rounded border border-outline-gray-2 bg-surface-white p-4">
        <h2 class="mb-1 font-medium">WhatsApp — send a message</h2>
        <p class="mb-2 text-xs text-ink-gray-5">Messages are metered against this tenant's plan.</p>
        <pre class="overflow-x-auto rounded bg-surface-gray-1 p-3 text-xs">{{ waExample }}</pre>
      </section>

      <section class="rounded border border-outline-gray-2 bg-surface-white p-4">
        <h2 class="mb-1 font-medium">AI — ask a model</h2>
        <p class="mb-2 text-xs text-ink-gray-5">
          Same credential. Tokens are metered per call and appear under AI usage; the tenant
          never sees our provider key.
        </p>
        <pre class="overflow-x-auto rounded bg-surface-gray-1 p-3 text-xs">{{ aiExample }}</pre>
      </section>
    </div>
  </div>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import { createListResource, createResource } from 'frappe-ui'
import CopyRow from '@/components/CopyRow.vue'

const origin = window.location.origin
const selected = ref('')
const revealed = ref(false)
const rotating = ref(false)
const creds = ref({ api_key: '', api_secret: '' })

const instances = createListResource({
  doctype: 'WhatsApp Instance',
  fields: ['name', 'label'],
  orderBy: 'modified desc',
  pageLength: 100,
  auto: true,
  onSuccess(rows) {
    if (!selected.value && rows.length) selected.value = rows[0].name
  },
})

const instanceOptions = computed(() =>
  (instances.data || []).map((r) => ({ label: r.label || r.name, value: r.name })),
)

const credentials = createResource({
  url: 'wa_gateway.api.client_credentials',
  onSuccess(d) {
    creds.value = d || {}
  },
})

watch(
  selected,
  (id) => {
    if (!id) return
    revealed.value = false
    credentials.submit({ instance: id })
  },
  { immediate: true },
)

function rotate() {
  rotating.value = true
  createResource({ url: 'wa_gateway.api.regenerate_credentials' })
    .submit({ instance: selected.value })
    .then((d) => {
      creds.value = { ...creds.value, ...d }
      revealed.value = true
    })
    .finally(() => (rotating.value = false))
}

const waExample = computed(
  () => `curl -X POST ${origin}/api/method/wa_gateway.api.send \\
  -H "X-WA-Key: ${creds.value.api_key || '<key>'}" \\
  -H "X-WA-Secret: <secret>" \\
  -H "Content-Type: application/json" \\
  -d '{"to":"919999999999","text":"Invoice SINV-0001 is ready"}'`,
)

const aiExample = computed(
  () => `curl -X POST ${origin}/api/method/wa_gateway.ai.proxy_chat \\
  -H "X-WA-Key: ${creds.value.api_key || '<key>'}" \\
  -H "X-WA-Secret: <secret>" \\
  -H "Content-Type: application/json" \\
  -d '{"messages":[{"role":"user","content":"Summarise this bill"}]}'`,
)
</script>
