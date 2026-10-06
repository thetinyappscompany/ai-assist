<template>
  <div class="flex items-center gap-3 border-b border-outline-gray-2 px-5 py-3">
    <Button variant="ghost" icon="arrow-left" @click="$router.push('/instances')" />
    <div class="flex-1">
      <h1 class="text-lg font-semibold">{{ doc?.label || id }}</h1>
      <p class="text-xs text-ink-gray-5">{{ id }}</p>
    </div>
    <StatusBadge :status="doc?.status" />
  </div>

  <div class="flex-1 overflow-auto p-5">
    <div v-if="instance.loading" class="flex justify-center py-12"><Spinner /></div>

    <div v-else class="grid max-w-4xl gap-5">
      <!-- Connection -->
      <section class="rounded border border-outline-gray-2 p-4">
        <h2 class="mb-3 text-sm font-semibold">Connection</h2>
        <div class="grid grid-cols-2 gap-3 text-sm">
          <div>
            <div class="text-xs text-ink-gray-5">Number</div>
            <div class="tabular-nums">{{ doc?.phone_number || 'Not paired' }}</div>
          </div>
          <div>
            <div class="text-xs text-ink-gray-5">Last seen</div>
            <div>{{ doc?.last_seen || '—' }}</div>
          </div>
        </div>
        <div class="mt-4 flex gap-2">
          <Button variant="solid" :loading="pair.loading" @click="startPairing">
            {{ doc?.status === 'Connected' ? 'Re-pair' : 'Pair device' }}
          </Button>
          <Button
            v-if="doc?.status === 'Connected'"
            theme="red"
            :loading="logout.loading"
            @click="logout.submit({ instance: id })"
          >
            Log out
          </Button>
        </div>
      </section>

      <!-- Credentials. Secrets are Password fields, so they never arrive with
           the document — they come only from the explicit endpoint. -->
      <section class="rounded border border-outline-gray-2 p-4">
        <h2 class="mb-1 text-sm font-semibold">Client credentials</h2>
        <p class="mb-3 text-xs text-ink-gray-5">
          The customer puts these in their site config. The secret is shown on request only.
        </p>
        <div class="space-y-2">
          <CopyRow label="API key" :value="doc?.api_key" />
          <CopyRow
            label="API secret"
            :value="creds.data?.api_secret"
            :masked="!creds.data"
            @reveal="creds.reload()"
          />
        </div>
      </section>

      <!-- Delivery -->
      <section class="rounded border border-outline-gray-2 p-4">
        <h2 class="mb-3 text-sm font-semibold">Delivery</h2>
        <div class="grid grid-cols-2 gap-3 text-sm">
          <div>
            <div class="text-xs text-ink-gray-5">Webhook URL</div>
            <div class="break-all">{{ doc?.webhook_url || 'Not set' }}</div>
          </div>
          <div>
            <div class="text-xs text-ink-gray-5">Rate limit</div>
            <div>{{ doc?.rate_limit_per_minute || 0 }} / minute</div>
          </div>
        </div>
      </section>
    </div>
  </div>

  <!-- Pairing. The QR expires, so the dialog listens for the status change
       rather than asking the user to refresh. -->
  <Dialog v-model="showQr" :options="{ title: 'Scan to pair' }">
    <template #body-content>
      <div class="flex flex-col items-center gap-3 py-2">
        <img v-if="qrSrc" :src="qrSrc" alt="Pairing QR" class="h-56 w-56" />
        <Spinner v-else />
        <p class="text-center text-xs text-ink-gray-6">
          WhatsApp &rsaquo; Linked devices &rsaquo; Link a device.
          <br />This code expires — reopen if it stops working.
        </p>
        <ErrorMessage :message="pair.error" />
      </div>
    </template>
  </Dialog>
</template>

<script setup>
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { createDocumentResource, createResource } from 'frappe-ui'
import { socket } from '@/socket'
import StatusBadge from '@/components/StatusBadge.vue'
import CopyRow from '@/components/CopyRow.vue'

const props = defineProps({ id: String })

const instance = createDocumentResource({
  doctype: 'WhatsApp Instance',
  name: props.id,
  auto: true,
})
const doc = computed(() => instance.doc)

const creds = createResource({
  url: 'wa_gateway.api.client_credentials',
  params: { instance: props.id },
})

const showQr = ref(false)
const qrSrc = ref(null)

const pair = createResource({
  url: 'wa_gateway.api.pair',
  onSuccess(data) {
    // api.pair() renders the pairing string server-side with pyqrcode and
    // returns it as `qr_image` (an inline SVG data URL), so the raw code
    // never reaches the browser. `qr` is the unrendered string — not an image.
    qrSrc.value = data?.qr_image || null
  },
})

const logout = createResource({
  url: 'wa_gateway.api.logout',
  onSuccess: () => instance.reload(),
})

function startPairing() {
  qrSrc.value = null
  showQr.value = true
  pair.submit({ instance: props.id })
}

// Close the dialog the moment the node reports a connection.
function onStatus(payload) {
  if (payload?.instance && payload.instance !== props.id) return
  instance.reload()
  if (payload?.status === 'Connected') showQr.value = false
}

onMounted(() => socket?.on('wa_instance_status', onStatus))
onUnmounted(() => socket?.off('wa_instance_status', onStatus))

watch(showQr, (open) => {
  if (!open) qrSrc.value = null
})
</script>
