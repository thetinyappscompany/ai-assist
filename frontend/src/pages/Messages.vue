<template>
  <div class="flex items-center justify-between border-b border-outline-gray-2 px-5 py-3">
    <h1 class="text-lg font-semibold">Messages</h1>
    <div class="flex items-center gap-2">
      <FormControl
        type="select"
        :options="instanceOptions"
        v-model="filters.instance"
        placeholder="All instances"
      />
      <FormControl
        type="select"
        :options="STATUSES"
        v-model="filters.status"
        placeholder="Any status"
      />
    </div>
  </div>

  <div class="flex-1 overflow-auto p-5">
    <div v-if="messages.loading" class="flex justify-center py-12"><Spinner /></div>

    <p v-else-if="!messages.data?.length" class="py-12 text-center text-sm text-ink-gray-5">
      No messages match this filter.
    </p>

    <table v-else class="w-full text-sm">
      <thead class="text-left text-xs uppercase tracking-wide text-ink-gray-5">
        <tr class="border-b border-outline-gray-2">
          <th class="py-2 font-medium">When</th>
          <th class="py-2 font-medium">Instance</th>
          <th class="py-2 font-medium">Dir</th>
          <th class="py-2 font-medium">Counterparty</th>
          <th class="py-2 font-medium">Body</th>
          <th class="py-2 font-medium">Status</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="m in messages.data" :key="m.name" class="border-b border-outline-gray-1">
          <td class="whitespace-nowrap py-2.5 text-ink-gray-6">{{ m.creation }}</td>
          <td class="py-2.5">{{ m.instance }}</td>
          <td class="py-2.5">
            <FeatherIcon
              :name="m.direction === 'Incoming' ? 'arrow-down-left' : 'arrow-up-right'"
              class="h-3.5 w-3.5"
              :class="m.direction === 'Incoming' ? 'text-ink-blue-3' : 'text-ink-gray-6'"
            />
          </td>
          <td class="py-2.5 tabular-nums">
            {{ m.direction === 'Incoming' ? m.from_number : m.to_number }}
          </td>
          <td class="max-w-md truncate py-2.5">
            <span v-if="m.message_type !== 'text'" class="text-ink-gray-5">
              [{{ m.message_type }}] </span
            >{{ m.body || m.file_name || '—' }}
          </td>
          <td class="py-2.5">
            <Tooltip :text="m.error || ''">
              <StatusBadge :status="m.status" />
            </Tooltip>
          </td>
        </tr>
      </tbody>
    </table>

    <Button
      v-if="messages.hasNextPage"
      class="mt-4"
      variant="subtle"
      :loading="messages.loading"
      @click="messages.next()"
    >
      Load more
    </Button>
  </div>
</template>

<script setup>
import { computed, reactive, watch } from 'vue'
import { createListResource } from 'frappe-ui'
import StatusBadge from '@/components/StatusBadge.vue'

const STATUSES = ['', 'Queued', 'Sent', 'Delivered', 'Read', 'Failed', 'Received']

const filters = reactive({ instance: '', status: '' })

const instanceList = createListResource({
  doctype: 'WhatsApp Instance',
  fields: ['name'],
  pageLength: 100,
  auto: true,
})

const instanceOptions = computed(() => [
  '',
  ...(instanceList.data || []).map((i) => i.name),
])

const messages = createListResource({
  doctype: 'WhatsApp Message',
  fields: [
    'name', 'instance', 'direction', 'status', 'from_number', 'to_number',
    'body', 'message_type', 'file_name', 'error', 'creation',
  ],
  orderBy: 'creation desc',
  pageLength: 50,
  auto: true,
})

// Drop empty values — Frappe treats filters={status: ''} as "equals empty",
// which matches nothing, rather than as "no filter".
watch(filters, () => {
  const f = {}
  if (filters.instance) f.instance = filters.instance
  if (filters.status) f.status = filters.status
  messages.update({ filters: f })
  messages.reload()
})
</script>
