<template>
  <div class="flex items-center justify-between border-b border-outline-gray-2 px-5 py-3">
    <h1 class="text-lg font-semibold">Instances</h1>
    <Button variant="solid" icon-left="plus" @click="showNew = true">New instance</Button>
  </div>

  <div class="flex-1 overflow-auto p-5">
    <div v-if="instances.loading" class="flex justify-center py-12"><Spinner /></div>

    <div
      v-else-if="!instances.data?.length"
      class="rounded border border-dashed border-outline-gray-3 p-10 text-center"
    >
      <p class="text-base font-medium">No instances yet</p>
      <p class="mt-1 text-sm text-ink-gray-6">
        Each instance is one WhatsApp number, paired by QR.
      </p>
      <Button class="mt-4" variant="solid" @click="showNew = true">Create the first one</Button>
    </div>

    <table v-else class="w-full text-sm">
      <thead class="text-left text-xs uppercase tracking-wide text-ink-gray-5">
        <tr class="border-b border-outline-gray-2">
          <th class="py-2 font-medium">Instance</th>
          <th class="py-2 font-medium">Number</th>
          <th class="py-2 font-medium">Status</th>
          <th class="py-2 font-medium">Last seen</th>
          <th class="py-2"></th>
        </tr>
      </thead>
      <tbody>
        <tr
          v-for="row in instances.data"
          :key="row.name"
          class="cursor-pointer border-b border-outline-gray-1 hover:bg-surface-gray-1"
          @click="$router.push(`/instances/${row.name}`)"
        >
          <td class="py-2.5">
            <div class="font-medium">{{ row.label || row.instance_id }}</div>
            <div class="text-xs text-ink-gray-5">{{ row.instance_id }}</div>
          </td>
          <td class="py-2.5 tabular-nums">{{ row.phone_number || '—' }}</td>
          <td class="py-2.5"><StatusBadge :status="row.status" /></td>
          <td class="py-2.5 text-ink-gray-6">{{ row.last_seen || '—' }}</td>
          <td class="py-2.5 text-right">
            <Badge v-if="!row.enabled" theme="gray" variant="subtle" size="sm">disabled</Badge>
          </td>
        </tr>
      </tbody>
    </table>
  </div>

  <Dialog v-model="showNew" :options="{ title: 'New instance' }">
    <template #body-content>
      <div class="space-y-3">
        <FormControl
          v-model="draft.label"
          label="Name"
          placeholder="Cowberry Industries"
          description="The client this number belongs to."
        />
        <p v-if="derivedId" class="text-xs text-ink-gray-5">
          Instance ID: <span class="font-mono">{{ derivedId }}</span> — generated, used in API paths.
        </p>
        <ErrorMessage :message="createInstance.error" />
      </div>
    </template>
    <template #actions>
      <Button
        variant="solid"
        :loading="createInstance.loading"
        :disabled="!draft.label.trim()"
        @click="submit"
      >
        Create
      </Button>
    </template>
  </Dialog>
</template>

<script setup>
import { computed, reactive, ref } from 'vue'
import { createListResource } from 'frappe-ui'
import StatusBadge from '@/components/StatusBadge.vue'

const showNew = ref(false)
const draft = reactive({ label: '' })

// Mirrors the server's slugify so the operator sees the id before creating.
const derivedId = computed(() =>
  draft.label.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '').slice(0, 40),
)

const instances = createListResource({
  doctype: 'WhatsApp Instance',
  fields: ['name', 'instance_id', 'label', 'status', 'phone_number', 'last_seen', 'enabled'],
  orderBy: 'modified desc',
  pageLength: 100,
  auto: true,
})

const createInstance = instances.insert

function submit() {
  createInstance.submit(
    { label: draft.label.trim(), enabled: 1 },
    {
      onSuccess() {
        showNew.value = false
        draft.label = ''
        instances.reload()
      },
    },
  )
}
</script>
