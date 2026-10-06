<template>
  <div class="flex items-center justify-between border-b border-outline-gray-2 px-5 py-3">
    <div>
      <h1 class="text-lg font-semibold">Billing</h1>
      <p class="text-xs text-ink-gray-5">Computed on demand — nothing is issued or stored.</p>
    </div>
    <div class="flex items-center gap-2">
      <FormControl type="date" v-model="range.from_date" />
      <span class="text-xs text-ink-gray-5">to</span>
      <FormControl type="date" v-model="range.to_date" />
    </div>
  </div>

  <div class="flex-1 overflow-auto p-5">
    <div v-if="overview.loading" class="flex justify-center py-12"><Spinner /></div>

    <div v-else-if="overview.data" class="max-w-5xl space-y-5">
      <div class="grid grid-cols-3 gap-3">
        <Stat label="Tenants" :value="overview.data.rows.length" />
        <Stat label="On a plan" :value="onPlan" />
        <Stat label="Period total" :value="fmt(overview.data.grand_total)" />
      </div>

      <!-- An instance with no plan meters happily and bills nothing. That is a
           legitimate state (trial, internal) but a silent one, so it is called
           out rather than left to be spotted in the table. -->
      <div
        v-if="overview.data.unplanned.length"
        class="rounded border border-outline-amber-2 bg-surface-amber-1 px-4 py-3"
      >
        <p class="text-sm font-medium">
          {{ overview.data.unplanned.length }} instance(s) have no plan
        </p>
        <p class="mt-0.5 text-xs text-ink-gray-7">
          {{ overview.data.unplanned.join(', ') }} — usage is metered, nothing is charged.
        </p>
      </div>

      <section class="rounded border border-outline-gray-2">
        <table class="w-full text-sm">
          <thead class="text-left text-xs uppercase tracking-wide text-ink-gray-5">
            <tr class="border-b border-outline-gray-2">
              <th class="px-4 py-2 font-medium">Instance</th>
              <th class="px-4 py-2 font-medium">Plan</th>
              <th class="px-4 py-2 font-medium">Messages</th>
              <th class="px-4 py-2 font-medium">AI calls</th>
              <th class="px-4 py-2 font-medium text-right">Total</th>
              <th class="px-4 py-2"></th>
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="r in overview.data.rows"
              :key="r.instance"
              class="border-b border-outline-gray-1 last:border-0"
            >
              <td class="px-4 py-2.5">
                <div class="font-medium">{{ r.label || r.instance }}</div>
                <div class="text-xs text-ink-gray-5">{{ r.instance }}</div>
              </td>
              <td class="px-4 py-2.5">
                <Badge v-if="r.plan" theme="blue" variant="subtle" size="sm">
                  {{ r.plan.name }}
                </Badge>
                <span v-else class="text-xs text-ink-gray-5">none</span>
              </td>
              <td class="px-4 py-2.5 tabular-nums">{{ r.messages.billable || 0 }}</td>
              <td class="px-4 py-2.5 tabular-nums">{{ r.ai.calls || 0 }}</td>
              <td class="px-4 py-2.5 text-right tabular-nums font-medium">
                {{ fmt(r.total) }}
              </td>
              <td class="px-4 py-2.5 text-right">
                <Button size="sm" variant="subtle" @click="open(r)">Statement</Button>
              </td>
            </tr>
          </tbody>
        </table>
      </section>
    </div>
  </div>

  <Dialog v-model="showStatement" :options="{ title: 'Statement', size: 'lg' }">
    <template #body-content>
      <div v-if="active" class="space-y-4">
        <div class="flex items-baseline justify-between">
          <div>
            <div class="font-medium">{{ active.label || active.instance }}</div>
            <div class="text-xs text-ink-gray-5">
              {{ active.from_date }} to {{ active.to_date }}
            </div>
          </div>
          <div class="text-right">
            <div class="text-xl font-semibold tabular-nums">{{ fmt(active.total) }}</div>
            <div class="text-xs text-ink-gray-5">{{ active.currency }}</div>
          </div>
        </div>

        <div
          v-if="active.not_yet_billable"
          class="rounded bg-surface-gray-2 px-3 py-2 text-xs text-ink-gray-7"
        >
          Billing starts {{ active.billing_starts_on }} — this period is metered but not charged.
        </div>

        <table v-if="active.lines.length" class="w-full text-sm">
          <tbody>
            <tr v-for="(l, i) in active.lines" :key="i" class="border-b border-outline-gray-1">
              <td class="py-2">
                <div>{{ l.label }}</div>
                <div class="text-xs text-ink-gray-5">{{ l.detail }}</div>
              </td>
              <td class="py-2 text-right tabular-nums">{{ fmt(l.amount) }}</td>
            </tr>
          </tbody>
        </table>
        <p v-else class="text-sm text-ink-gray-5">Nothing chargeable in this period.</p>

        <!-- The working, shown always. A bill you cannot explain is a bill
             you end up crediting. -->
        <div class="rounded bg-surface-gray-1 p-3 text-xs">
          <div class="mb-1 font-medium text-ink-gray-7">How this was counted</div>
          <div class="grid grid-cols-2 gap-x-6 gap-y-1 text-ink-gray-6">
            <span>Billable messages (sent/delivered/read)</span>
            <span class="tabular-nums">{{ active.messages.billable || 0 }}</span>
            <span>Failed — not charged</span>
            <span class="tabular-nums">{{ active.messages.failed || 0 }}</span>
            <span>Incoming — not charged</span>
            <span class="tabular-nums">{{ active.messages.incoming || 0 }}</span>
            <span>AI provider cost before markup</span>
            <span class="tabular-nums">{{ fmt(active.ai.provider_cost) }}</span>
            <span v-if="active.ai.unrated" class="text-ink-amber-3">AI calls unpriced</span>
            <span v-if="active.ai.unrated" class="tabular-nums text-ink-amber-3">
              {{ active.ai.unrated }}
            </span>
          </div>
        </div>
      </div>
    </template>
  </Dialog>
</template>

<script setup>
import { computed, reactive, ref, watch } from 'vue'
import { createResource } from 'frappe-ui'
import Stat from '@/components/Stat.vue'

function daysAgo(n) {
  const d = new Date()
  d.setDate(d.getDate() - n)
  return d.toISOString().slice(0, 10)
}

const range = reactive({ from_date: daysAgo(30), to_date: daysAgo(0) })
const showStatement = ref(false)
const active = ref(null)

const overview = createResource({
  url: 'wa_gateway.billing.billing_overview',
  makeParams: () => ({ from_date: range.from_date, to_date: range.to_date }),
  auto: true,
})

const onPlan = computed(
  () => (overview.data?.rows || []).filter((r) => r.plan).length,
)

function open(row) {
  active.value = row
  showStatement.value = true
}

watch(range, () => overview.reload())

const fmt = (n) => Number(n || 0).toFixed(2)
</script>
