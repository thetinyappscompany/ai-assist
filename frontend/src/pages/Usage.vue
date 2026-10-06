<template>
  <div class="flex items-center justify-between border-b border-outline-gray-2 px-5 py-3">
    <h1 class="text-lg font-semibold">AI usage</h1>
    <div class="flex items-center gap-2">
      <FormControl type="date" v-model="range.from_date" />
      <span class="text-xs text-ink-gray-5">to</span>
      <FormControl type="date" v-model="range.to_date" />
    </div>
  </div>

  <div class="flex-1 overflow-auto p-5">
    <div v-if="summary.loading" class="flex justify-center py-12"><Spinner /></div>

    <div v-else-if="summary.data" class="max-w-5xl space-y-5">
      <!-- Headline -->
      <div class="grid grid-cols-4 gap-3">
        <Stat label="Calls" :value="fmtInt(t.calls)" />
        <Stat label="Input tokens" :value="fmtInt(t.input_tokens)" />
        <Stat label="Output tokens" :value="fmtInt(t.output_tokens)" />
        <Stat label="Cost" :value="fmtCost(t.cost)" :muted="!t.cost" />
      </div>

      <!-- Unpriced models are a silent billing hole, so they are an alert,
           not a column someone has to notice. -->
      <div
        v-if="t.unrated"
        class="rounded border border-outline-amber-2 bg-surface-amber-1 px-4 py-3"
      >
        <p class="text-sm font-medium">
          {{ fmtInt(t.unrated) }} of {{ fmtInt(t.calls) }} calls are unpriced
        </p>
        <p class="mt-0.5 text-xs text-ink-gray-7">
          No AI Model Rate exists for
          <span class="font-medium">{{ unratedNames }}</span
          >. Tokens are recorded, cost reads zero until a rate is added.
        </p>
      </div>

      <div
        v-if="t.errors"
        class="rounded border border-outline-red-2 bg-surface-red-1 px-4 py-3 text-sm"
      >
        {{ fmtInt(t.errors) }} call(s) recorded an error in this period.
      </div>

      <!-- By model -->
      <section class="rounded border border-outline-gray-2">
        <h2 class="border-b border-outline-gray-2 px-4 py-2.5 text-sm font-semibold">By model</h2>
        <table class="w-full text-sm">
          <thead class="text-left text-xs uppercase tracking-wide text-ink-gray-5">
            <tr class="border-b border-outline-gray-1">
              <th class="px-4 py-2 font-medium">Model</th>
              <th class="px-4 py-2 font-medium">Calls</th>
              <th class="px-4 py-2 font-medium">Tokens</th>
              <th class="px-4 py-2 font-medium">Cost</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="m in summary.data.by_model" :key="m.model" class="border-b border-outline-gray-1 last:border-0">
              <td class="px-4 py-2">
                {{ m.model }}
                <Badge v-if="!m.rated" theme="orange" variant="subtle" size="sm" class="ml-1">
                  unpriced
                </Badge>
              </td>
              <td class="px-4 py-2 tabular-nums">{{ fmtInt(m.calls) }}</td>
              <td class="px-4 py-2 tabular-nums">{{ fmtInt(m.tokens) }}</td>
              <td class="px-4 py-2 tabular-nums">{{ fmtCost(m.cost) }}</td>
            </tr>
            <tr v-if="!summary.data.by_model?.length">
              <td colspan="4" class="px-4 py-6 text-center text-ink-gray-5">
                No usage recorded in this period.
              </td>
            </tr>
          </tbody>
        </table>
      </section>

      <!-- By instance -->
      <section class="rounded border border-outline-gray-2">
        <h2 class="border-b border-outline-gray-2 px-4 py-2.5 text-sm font-semibold">
          By instance
        </h2>
        <table class="w-full text-sm">
          <thead class="text-left text-xs uppercase tracking-wide text-ink-gray-5">
            <tr class="border-b border-outline-gray-1">
              <th class="px-4 py-2 font-medium">Instance</th>
              <th class="px-4 py-2 font-medium">Calls</th>
              <th class="px-4 py-2 font-medium">Tokens</th>
              <th class="px-4 py-2 font-medium">Cost</th>
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="i in summary.data.by_instance"
              :key="i.instance"
              class="cursor-pointer border-b border-outline-gray-1 last:border-0 hover:bg-surface-gray-1"
              @click="$router.push(`/instances/${i.instance}`)"
            >
              <td class="px-4 py-2">{{ i.instance }}</td>
              <td class="px-4 py-2 tabular-nums">{{ fmtInt(i.calls) }}</td>
              <td class="px-4 py-2 tabular-nums">{{ fmtInt(i.tokens) }}</td>
              <td class="px-4 py-2 tabular-nums">{{ fmtCost(i.cost) }}</td>
            </tr>
            <tr v-if="!summary.data.by_instance?.length">
              <td colspan="4" class="px-4 py-6 text-center text-ink-gray-5">Nothing yet.</td>
            </tr>
          </tbody>
        </table>
      </section>
    </div>
  </div>
</template>

<script setup>
import { computed, reactive, watch } from 'vue'
import { createResource } from 'frappe-ui'
import Stat from '@/components/Stat.vue'

function daysAgo(n) {
  const d = new Date()
  d.setDate(d.getDate() - n)
  return d.toISOString().slice(0, 10)
}

const range = reactive({ from_date: daysAgo(30), to_date: daysAgo(0) })

const summary = createResource({
  url: 'wa_gateway.ai.usage_summary',
  makeParams: () => ({ from_date: range.from_date, to_date: range.to_date }),
  auto: true,
})

const unrated = createResource({ url: 'wa_gateway.ai.unrated_models', auto: true })

const t = computed(() => summary.data?.totals || {})

const unratedNames = computed(() =>
  (unrated.data || []).map((r) => r.model).slice(0, 4).join(', ') || 'one or more models',
)

watch(range, () => summary.reload())

const fmtInt = (n) => Number(n || 0).toLocaleString()
// Six decimals: a single cheap call can cost a small fraction of a cent, and
// rounding to 2 would show every one of them as 0.00.
const fmtCost = (n) => (Number(n || 0) ? Number(n).toFixed(6) : '0')
</script>
