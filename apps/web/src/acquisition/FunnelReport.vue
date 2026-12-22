<script setup lang="ts">
import { ref } from 'vue'
import { client, useListing, query, money, type Product } from './data'
const props = defineProps<{ workspace: string; products: Product[]; enabled: boolean }>()
type Entry = {
  channel: string | null
  discovered: number
  matched: number
  valid: number
  followed: number
  won: number
  amount: string
  valid_rate: number | null
  win_rate: number | null
}
const steps = {
  discovered: '发现需求',
  matched: '匹配产品',
  valid: '有效线索',
  followed: '建立机会',
  won: '赢单',
}
const start = ref(''),
  end = ref(''),
  product = ref('')
const service = client(props.workspace)
const route = () =>
  props.enabled
    ? '/reports/funnel?' + query({ start: start.value, end: end.value, product_id: product.value })
    : ''
const { data, busy, error, reload } = useListing<{ total: Entry; channels: Entry[] } | null>(
  route,
  (url) => (url ? service.get(url) : Promise.resolve(null)),
)
const rate = (value: number | null) => (value == null ? '—' : value + '%')
</script>
<template>
  <section class="paper acq-pad">
    <h2>来源转化</h2>
    <p v-if="!enabled" class="muted">请在功能开关中启用转化漏斗。</p>
    <template v-else>
      <p class="muted">按首次入池日期筛选，展示所选线索的当前状态。日期含首尾两天，按北京时间计算。</p>
      <div class="acq-filters">
        <label>
          开始日期
          <input type="date" v-model="start" :max="end || undefined" />
        </label>
        <label>
          结束日期
          <input type="date" v-model="end" :min="start || undefined" />
        </label>
        <label>
          产品
          <select v-model="product">
            <option value="">全部产品</option>
            <option v-for="p in products" :key="p.id" :value="p.id">{{ p.profile.name }}</option>
          </select>
        </label>
        <button class="text-btn" @click="start = end = product = ''">重置条件</button>
      </div>
      <div v-if="error" role="alert" class="error">
        {{ error }}
        <button @click="reload()">重试</button>
      </div>
      <div v-else-if="busy" class="empty">正在汇总…</div>
      <template v-else-if="data?.total.discovered">
        <div class="acq-flow">
          <div>
            <div class="acq-step" v-for="(label, key) in steps" :key="key">
              <span>{{ label }}</span>
              <meter
                :min="0"
                :max="data.total.discovered"
                :value="data.total[key]"
                :aria-label="label"
              />
              <b>{{ data.total[key] }}</b>
            </div>
          </div>
          <div class="acq-revenue">
            <span>有效线索赢单金额</span>
            <b>{{ money(data.total.amount) }}</b>
            <p>有效率 {{ rate(data.total.valid_rate) }} · 赢单率 {{ rate(data.total.win_rate) }}</p>
          </div>
        </div>
        <h3>渠道明细</h3>
        <div class="acq-table" tabindex="0" role="region" aria-label="渠道明细">
          <table>
            <thead>
              <tr>
                <th scope="col">渠道</th>
                <th scope="col" v-for="label in steps" :key="label">{{ label }}</th>
                <th scope="col">有效率</th>
                <th scope="col">赢单率</th>
                <th scope="col">赢单金额</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="row in data.channels" :key="row.channel || 'other'">
                <th scope="row">{{ row.channel }}</th>
                <td v-for="(label, key) in steps" :key="label">{{ row[key] }}</td>
                <td>{{ rate(row.valid_rate) }}</td>
                <td>{{ rate(row.win_rate) }}</td>
                <td>{{ money(row.amount) }}</td>
              </tr>
            </tbody>
          </table>
        </div>
        <p class="small">
          同一来源在同一产品下只计一次。有效率按发现需求计算，赢单率按有效线索计算。无分母时显示「—」。赢单金额按当前有效线索汇总，不代表回款。
        </p>
      </template>
      <div v-else class="empty">当前范围内暂无需求</div>
    </template>
  </section>
</template>
