<script setup lang="ts">
import { ref, watch, computed } from 'vue'
import { ChevronRight } from '@lucide/vue'
import {
  client,
  useListing,
  query,
  money,
  when,
  stages,
  statuses,
  type Product,
  type Customer,
  type Pipeline,
} from './data'
const props = defineProps<{
  workspace: string
  products: Product[]
  refresh: number
  commerce: boolean
}>()
defineEmits<{ open: [string] }>()
const service = client(props.workspace)
const customer = ref(''),
  stage = ref(''),
  product = ref('')
const route = () =>
  props.commerce
    ? '/deals?' + query({ product_id: product.value, customer_id: customer.value, stage: stage.value })
    : ''
const sales = useListing<Pipeline>(route, (url) =>
  url ? service.get(url) : Promise.resolve({ items: [], more: false }),
)
const clients = useListing<Customer[]>(
  () => (props.commerce ? '/customers' : ''),
  (url) => (url ? service.get(url) : Promise.resolve([])),
)
const { data, busy, error } = sales
const { data: accounts, error: lookupError } = clients
const account = computed(() => accounts.value?.find((c) => c.id === customer.value))
function more() {
  if (data.value?.more && !busy.value)
    void sales.reload(route() + '&offset=' + data.value.items.length, (before, next) => ({
      items: [
        ...before.items,
        ...next.items.filter((item) => !before.items.some((old) => old.id === item.id)),
      ],
      more: next.more,
    }))
}
function retry() {
  void sales.reload()
  void clients.reload()
}
watch(
  () => props.refresh,
  () => {
    void sales.reload()
    void clients.reload()
  },
)
</script>
<template>
  <section class="paper acq-sales-panel">
    <div class="acq-block">
      <h2>销售机会</h2>
      <p v-if="!commerce" class="muted">请在功能开关中启用客户和销售机会。</p>
      <p v-else class="muted">{{ accounts?.length || 0 }} 位客户 · 点击机会查看原始需求与跟进记录。</p>
      <p v-if="commerce && account" class="muted">
        {{ account.name }} · {{ account.profile || '未填写客户资料' }}
      </p>
    </div>
    <div v-if="lookupError || error" class="acq-sales-results">
      <div class="error" role="alert">
        {{ lookupError || error }}
        <button @click="retry">重试</button>
      </div>
    </div>
    <template v-else-if="commerce">
      <div class="acq-sales-results">
        <div class="empty" v-if="!data?.items.length">
          {{ busy ? '正在读取…' : '暂无符合条件的销售机会' }}
        </div>
        <template v-else>
          <div class="acq-sale acq-columns" aria-hidden="true">
            <span>客户与渠道</span>
            <span>产品与需求</span>
            <span>阶段</span>
            <span>金额（元）</span>
            <span>下次跟进</span>
          </div>
          <button
            v-for="deal in data.items"
            :key="deal.id"
            class="acq-sale"
            @click="$emit('open', deal.lead_id)"
          >
            <span>
              <b>{{ deal.customer }}</b>
              <small>{{ deal.channel }} · {{ deal.username }}</small>
            </span>
            <span class="acq-product">
              <span>{{ deal.product }}</span>
              <small>{{ deal.excerpt }}</small>
            </span>
            <span>
              <b :class="{ 'acq-positive': deal.stage === 'won' }">{{ stages[deal.stage] }}</b>
              <small v-if="deal.status !== 'valid'" class="acq-warning">
                {{ statuses[deal.status] }}
              </small>
            </span>
            <span>{{ money(deal.amount) }}</span>
            <span>{{ ['won', 'lost'].includes(deal.stage) ? '已结束' : when(deal.next_at) }}</span>
            <ChevronRight />
          </button>
          <button v-if="data.more" class="acq-more text-btn" :disabled="busy" @click="more">
            加载更多机会
          </button>
        </template>
      </div>
      <div class="acq-filters acq-sales-filters">
        <select aria-label="筛选客户" v-model="customer">
          <option value="">全部客户</option>
          <option v-for="c in accounts" :key="c.id" :value="c.id">
            {{ c.name }} · {{ c.deals }} 个机会 · {{ c.id.slice(0, 6) }}
          </option>
        </select>
        <select aria-label="筛选销售阶段" v-model="stage">
          <option value="">全部阶段</option>
          <option v-for="(name, key) in stages" :key="key" :value="key">{{ name }}</option>
        </select>
        <select aria-label="筛选产品" v-model="product">
          <option value="">全部产品</option>
          <option v-for="p in products" :key="p.id" :value="p.id">{{ p.profile.name }}</option>
        </select>
      </div>
    </template>
  </section>
</template>
