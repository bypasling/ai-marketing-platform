<script setup lang="ts">
import { ref, watch, onBeforeUnmount, computed } from 'vue'
import { ChevronRight, ArrowRight, CalendarClock, SlidersHorizontal, Search } from '@lucide/vue'
import {
  client,
  useListing,
  query,
  statuses,
  stages,
  grades,
  channels,
  when,
  points,
  money,
  intents,
  nameOf,
  type Lead,
  type Product,
  type Pipeline,
} from './data'

const props = defineProps<{
  workspace: string
  products: Product[]
  refresh: number
  commerce: boolean
}>()
const emit = defineEmits<{ open: [string]; intake: []; sales: [] }>()
const service = client(props.workspace)
const priority = ref(true),
  product = ref(''),
  status = ref(''),
  grade = ref(''),
  channel = ref(''),
  search = ref(''),
  q = ref('')
let debounce: number
watch(search, (value) => {
  window.clearTimeout(debounce)
  debounce = window.setTimeout(() => {
    q.value = value.trim()
  }, 250)
})
onBeforeUnmount(() => window.clearTimeout(debounce))
const route = () =>
  '/leads?' +
  query(
    priority.value
      ? { priority: 'true' }
      : {
          product_id: product.value,
          status: status.value,
          grade: grade.value,
          channel: channel.value,
          q: q.value,
        },
  )
const leads = useListing<{ items: Lead[]; next: string | null }>(route, service.get)
const { data, busy, error } = leads
const tasks = useListing<Pipeline>(
  () => (props.commerce ? '/deals?active=true&limit=8' : ''),
  (url) => (url ? service.get(url) : Promise.resolve({ items: [], more: false })),
)
const { data: active, busy: checking, error: taskError } = tasks
const condensed = ref(true)
const shortlist = computed(
  () =>
    priority.value &&
    condensed.value &&
    active.value?.items.length &&
    (data.value?.items.length || 0) > 2,
)
const reset = () => {
  product.value = grade.value = status.value = channel.value = search.value = q.value = ''
}
function showPriority() {
  priority.value = true
  condensed.value = true
}
function more() {
  if (!data.value?.next || busy.value) return
  void leads.reload(route() + '&cursor=' + encodeURIComponent(data.value.next), (before, next) => ({
    items: [
      ...before.items,
      ...next.items.filter((item) => !before.items.some((old) => old.id === item.id)),
    ],
    next: next.next,
  }))
}
watch(
  () => props.refresh,
  () => {
    void leads.reload()
    void tasks.reload()
  },
)
</script>
<template>
  <div class="acq-inbox" :class="{ 'acq-all': !priority }">
    <section class="paper">
      <div class="acq-block">
        <div class="acq-line">
          <h2>{{ priority ? '高意向线索' : '全部线索' }}</h2>
          <button v-if="priority" class="text-btn" @click="priority = false">
            <SlidersHorizontal />
            全部线索
          </button>
          <button v-else class="text-btn" @click="showPriority">只看高意向</button>
        </div>
        <p v-if="priority" class="muted">尚未建立销售机会的 S、A 级有效需求，按得分排序。</p>
        <div v-else class="acq-filters">
          <div class="field-icon">
            <Search />
            <input
              v-model="search"
              type="search"
              maxlength="120"
              aria-label="搜索线索"
              placeholder="客户、原文或编号"
            />
          </div>
          <select v-model="product" aria-label="筛选产品">
            <option value="">全部产品</option>
            <option v-for="p in products" :key="p.id" :value="p.id">{{ p.profile.name }}</option>
          </select>
          <select v-model="status" aria-label="线索状态">
            <option value="">全部状态</option>
            <option v-for="(label, key) in statuses" :key="key" :value="key">{{ label }}</option>
          </select>
          <select v-model="grade" aria-label="线索等级">
            <option value="">全部等级</option>
            <option v-for="g in grades" :key="g">{{ g }}</option>
          </select>
          <input
            v-model.trim="channel"
            list="acq-channels"
            maxlength="60"
            aria-label="渠道"
            placeholder="全部渠道"
          />
          <datalist id="acq-channels">
            <option v-for="ch in channels" :key="ch">{{ ch }}</option>
          </datalist>
          <button class="text-btn" @click="reset">清空筛选</button>
        </div>
      </div>
      <div v-if="error" class="error" role="alert">
        {{ error }}
        <button @click="leads.reload()">重试</button>
      </div>
      <div v-if="!data && busy" class="empty">正在读取线索…</div>
      <div v-else-if="data && !data.items.length && !error" class="empty">
        <h3>{{ priority ? '暂时没有高意向线索' : '没有符合条件的线索' }}</h3>
        <p v-if="priority">导入新需求，或打开全部线索查看待复核项。</p>
        <button v-if="priority" @click="emit('intake')">
          导入第一批需求
          <ArrowRight />
        </button>
        <button v-else @click="reset">重置条件</button>
      </div>
      <div
        v-if="data?.items.length"
        class="acq-results"
        :class="{ 'acq-shortlist': shortlist }"
        aria-label="线索列表"
      >
        <button
          class="acq-lead"
          v-for="lead in data.items"
          :key="lead.id"
          @click="emit('open', lead.id)"
        >
          <span
            class="acq-score"
            :class="{ 'acq-high': lead.status === 'valid' && ['S', 'A'].includes(lead.grade || '') }"
          >
            <b>{{ lead.grade || '—' }}</b>
            <small>{{ points(lead.score) }}</small>
          </span>
          <span class="acq-description">
            <span class="acq-line">
              <b>{{ nameOf(lead) }}</b>
              <small>{{ lead.channel }} · {{ intents[lead.intent] }}</small>
            </span>
            <span class="acq-excerpt">{{ lead.excerpt }}</span>
            <span class="acq-meta">
              <span>{{ lead.product }}</span>
              <span>{{ lead.published_at ? when(lead.published_at) : '发布日期未知' }}</span>
              <span v-if="!priority" :class="lead.status === 'valid' ? 'acq-positive' : 'acq-warning'">
                {{ statuses[lead.status] }} · {{ lead.reason }}
              </span>
              <span v-if="lead.stage">{{ stages[lead.stage] }}</span>
            </span>
          </span>
          <ChevronRight />
        </button>
        <button v-if="shortlist" class="acq-expand text-btn" @click="condensed = false">
          展开其余 {{ data.items.length - 2 }} 条高意向需求
        </button>
        <button v-if="data.next" class="acq-more text-btn" :disabled="busy" @click="more">
          加载更多线索
        </button>
      </div>
    </section>
    <section v-if="priority" class="paper" aria-label="待跟进列表">
      <div class="acq-block">
        <div class="acq-line">
          <h2>待跟进</h2>
          <button class="text-btn" @click="emit('sales')">
            全部机会
            <ArrowRight />
          </button>
        </div>
        <p class="muted">按下次跟进时间排序，未安排的机会排在最后。</p>
      </div>
      <div v-if="taskError" class="error" role="alert">
        {{ taskError }}
        <button @click="tasks.reload()">重试</button>
      </div>
      <div v-else-if="checking && !active" class="empty">正在读取跟进项…</div>
      <div v-else-if="!active?.items.length" class="empty">
        <CalendarClock />
        <h3>{{ commerce ? '暂无待跟进项' : '客户或销售机会功能未启用' }}</h3>
        <p v-if="commerce">从有效线索创建销售机会后，跟进安排会显示在这里。</p>
      </div>
      <button
        v-for="item in active?.items"
        :key="item.id"
        class="acq-task"
        @click="emit('open', item.lead_id)"
      >
        <span class="acq-line">
          <b>{{ item.customer }}</b>
          <small>{{ stages[item.stage] }}</small>
        </span>
        <span
          class="acq-due"
          :class="{ 'acq-late': item.next_at && Date.parse(item.next_at) < Date.now() }"
        >
          <CalendarClock />
          {{ when(item.next_at) }}
          <span v-if="item.next_at && Date.parse(item.next_at) < Date.now()">已逾期</span>
        </span>
        <span class="acq-line">
          <small>{{ item.product }} · {{ item.channel }}</small>
          <span v-if="item.amount">{{ money(item.amount) }}</span>
        </span>
      </button>
      <button v-if="active?.more" class="acq-more text-btn" @click="emit('sales')">查看更多机会</button>
    </section>
  </div>
</template>
