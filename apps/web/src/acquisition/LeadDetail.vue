<script setup lang="ts">
import { computed, ref, shallowRef, onMounted, onBeforeUnmount, nextTick } from 'vue'
import { ArrowLeft, RefreshCw } from '@lucide/vue'
import { explain, type Workspace } from '../api'
import Modal from '../Modal.vue'
import Evidence from './Evidence.vue'
import BatchReport from './BatchReport.vue'
import SignalFields from './SignalFields.vue'
import {
  client,
  compactSignal,
  stages,
  statuses,
  beijingInput,
  type Customer,
  type Models,
  type Detail,
  type Job,
  type Signal,
  type Receipt,
  type Batch,
} from './data'

const props = defineProps<{ workspace: Workspace; id: string; enabled: Record<string, boolean> }>()
const emit = defineEmits<{ changed: [string]; close: []; dirty: [boolean] }>()
const service = client(props.workspace.id)
const path = '/leads/' + props.id
const titles = {
  view: '线索详情',
  sale: '销售机会',
  review: '人工复核',
  correct: '更正来源',
  model: '模型复核',
}
type Mode = keyof typeof titles
const mode = ref<Mode>('view')
const item = shallowRef<Detail>(),
  models = shallowRef<Models>(),
  customers = shallowRef<Customer[]>([])
const busy = ref(false),
  error = ref(''),
  message = ref(''),
  dirty = ref(false),
  top = ref<HTMLElement>()
const stage = ref<keyof typeof stages>('initial'),
  review = ref('pending'),
  note = ref(''),
  amount = ref(''),
  next = ref('')
const customer = ref(''),
  existing = ref(''),
  profile = ref('')
const endpoint = ref(''),
  allowed = ref(false),
  correction = ref<Signal>({ channel: '', text: '' })
const preview = shallowRef<Receipt>(),
  batch = shallowRef<Batch>()
const target = computed(() => models.value?.endpoints.find((x) => x.id === endpoint.value))
const closed = computed(() => ['won', 'lost'].includes(stage.value))
const eligible = computed(() => !!item.value && !item.value.outdated && item.value.status !== 'expired')
const commerce = computed(() => props.enabled['crm.account'] && props.enabled['crm.deal'])
const canModel = props.workspace.permissions.includes('models.use')
let timer: number,
  disposed = false

function touch(value: boolean) {
  dirty.value = value
  emit('dirty', value)
}
function leave() {
  if (busy.value || (dirty.value && !window.confirm('放弃尚未保存的修改？'))) return false
  touch(false)
  return true
}
async function show(value: Mode) {
  mode.value = value
  touch(false)
  await nextTick()
  top.value?.closest('dialog')?.scrollTo(0, 0)
  top.value?.focus({ preventScroll: true })
}
function back() {
  if (leave()) {
    error.value = ''
    void show('view')
  }
}
function backToCorrection() {
  preview.value = undefined
  error.value = ''
}
async function load() {
  item.value = await service.get<Detail>(path)
  const pending = item.value.jobs.find((job) => ['queued', 'running'].includes(job.state))
  window.clearTimeout(timer)
  if (pending && !disposed) timer = window.setTimeout(() => void poll(pending.id), 1300)
}
async function poll(id: string) {
  if (disposed) return
  try {
    const result = await service.get<Job>('/model-jobs/' + id)
    if (disposed) return
    if (mode.value !== 'view' || busy.value || ['queued', 'running'].includes(result.state)) {
      timer = window.setTimeout(() => void poll(id), 1800)
    } else await load()
  } catch (e) {
    error.value = explain(e)
  }
}
async function run(action: () => Promise<void>) {
  if (busy.value) return
  busy.value = true
  error.value = message.value = ''
  try {
    await action()
  } catch (e) {
    error.value = explain(e)
  } finally {
    busy.value = false
  }
}
async function open(value: Mode) {
  const lead = item.value
  if (!lead) return
  await run(async () => {
    note.value = profile.value = existing.value = ''
    preview.value = batch.value = undefined
    review.value = lead.status
    if (value === 'sale') {
      const deal = lead.deal
      stage.value = deal ? (lead.status === 'valid' ? deal.stage : 'lost') : 'initial'
      amount.value = deal?.amount || ''
      next.value =
        deal?.next_at && Date.parse(deal.next_at) > Date.now() ? beijingInput(deal.next_at) : ''
      customer.value = deal?.customer || lead.customer || lead.author || ''
      if (!deal) customers.value = await service.get('/customers')
    } else if (value === 'correct') {
      correction.value = { ...lead.signal, revision: lead.latest_revision + 1 }
    } else if (value === 'model') {
      models.value = await service.get('/models')
      endpoint.value = ''
      allowed.value = false
    }
    await show(value)
  })
}
async function changed(label: string) {
  touch(false)
  emit('changed', label)
  await show('view')
  message.value = label
  await load()
}
function repeat() {
  const lead = item.value
  if (!lead) return
  if (lead.reviewed && !window.confirm('重新分析会替换当前人工结论，原复核记录仍会保留。继续？')) return
  void run(async () => {
    await service.post(path + '/reanalyze', {
      version: lead.version,
      product_version: lead.latest_product,
    })
    await changed('已按最新产品和来源重新分析。')
  })
}
function submit() {
  const lead = item.value
  if (!lead) return
  void run(async () => {
    if (mode.value === 'review') {
      await service.post(path + '/reviews', {
        version: lead.version,
        status: review.value,
        note: note.value,
      })
      await changed('已保存人工复核。')
    } else if (mode.value === 'sale') {
      const fields = {
        amount: amount.value || null,
        note: note.value,
        next_at: closed.value || !next.value ? null : next.value + ':00+08:00',
      }
      if (lead.deal) {
        await service.post('/deals/' + lead.deal.id + '/followups', {
          ...fields,
          version: lead.deal.version,
          stage: stage.value,
        })
        await changed('已保存跟进记录。')
      } else {
        await service.post('/deals', {
          ...fields,
          lead_id: lead.id,
          version: lead.version,
          ...(existing.value
            ? { customer_id: existing.value }
            : { customer: customer.value, profile: profile.value }),
        })
        touch(false)
        emit('changed', '已创建销售机会，可在待跟进中查看。')
        emit('close')
      }
    } else if (mode.value === 'model') {
      await service.post(path + '/model-jobs', {
        version: lead.version,
        endpoint: endpoint.value,
        allow_external: !!target.value?.external && allowed.value,
      })
      await changed('已提交模型复核，结果仅供判断。')
    } else if (mode.value === 'correct') {
      if (!preview.value || !batch.value) {
        batch.value = {
          kind: 'form',
          product_id: lead.product_id,
          product_version: lead.latest_product,
          rows: [compactSignal(correction.value)],
        }
        preview.value = await service.preview('/imports/preview', batch.value)
      } else {
        const receipt = await service.post<Receipt>('/imports', batch.value)
        if (!receipt.counts.updated) {
          error.value = receipt.rows[0].reason
          return
        }
        await changed('已保存新的来源修订并重新分析。')
      }
    }
  })
}
onMounted(() => void run(load))
onBeforeUnmount(() => {
  disposed = true
  window.clearTimeout(timer)
  touch(false)
})
</script>
<template>
  <Modal class="acq-dialog" :title="titles[mode]" :busy @close="leave() && emit('close')">
    <div ref="top" tabindex="-1" class="acq-top">
      <p v-if="error" role="alert" class="error">
        {{ error }}
        <button v-if="mode === 'view'" @click="run(load)">重新读取</button>
      </p>
      <p v-if="message" role="status" class="notice">{{ message }}</p>
      <p v-if="busy && !item">正在读取线索…</p>
      <Evidence v-if="item && mode === 'view'" :lead="item">
        <div class="acq-actions acq-command">
          <button
            v-if="item.deal && !['won', 'lost'].includes(item.deal.stage) && enabled['crm.deal']"
            class="primary"
            :disabled="busy"
            @click="open('sale')"
          >
            记录跟进
          </button>
          <button
            v-else-if="!item.deal && item.status === 'valid' && commerce"
            class="primary"
            :disabled="busy"
            @click="open('sale')"
          >
            创建销售机会
          </button>
          <button v-if="eligible" :disabled="busy || !enabled['kb.products']" @click="open('review')">
            人工复核
          </button>
          <button
            v-if="item.status !== 'expired'"
            :class="{ primary: item.outdated }"
            :disabled="busy || !enabled['lead.match']"
            @click="repeat"
          >
            <RefreshCw />
            重新分析
          </button>
          <button v-if="enabled['source.form']" :disabled="busy" @click="open('correct')">
            更正来源
          </button>
          <button v-if="eligible && canModel" class="text-btn" :disabled="busy" @click="open('model')">
            模型复核
          </button>
        </div>
      </Evidence>
      <form v-else-if="item" @submit.prevent="submit" @input="touch(true)">
        <fieldset :disabled="busy" class="acq-stack">
          <p>
            {{ item.customer || item.author || item.channel }} · {{ item.product }} ·
            {{ statuses[item.status] }}
          </p>
          <template v-if="mode === 'review'">
            <label>
              复核结果
              <select v-model="review">
                <template v-for="(label, key) in statuses" :key="key">
                  <option
                    v-if="key !== 'expired'"
                    :value="key"
                    :disabled="
                      key === 'valid' &&
                      (item.role !== 'buyer' || ['missing', 'excluded'].includes(item.result.status))
                    "
                  >
                    {{ label }}
                  </option>
                </template>
              </select>
            </label>
            <p v-if="item.role !== 'buyer' || ['missing', 'excluded'].includes(item.result.status)">
              核验有效前，需更正原文或产品约束并重新分析。
            </p>
            <label>
              复核原因
              <textarea v-model.trim="note" rows="3" required maxlength="300"></textarea>
            </label>
          </template>
          <template v-else-if="mode === 'sale'">
            <template v-if="!item.deal">
              <label v-if="customers.length">
                关联客户
                <select v-model="existing">
                  <option value="">新建客户</option>
                  <option v-for="c in customers" :key="c.id" :value="c.id">
                    {{ c.name }} · {{ c.deals }} 个机会 · {{ c.id.slice(0, 6) }}
                  </option>
                </select>
              </label>
              <template v-if="!existing">
                <label>
                  客户名称
                  <input maxlength="160" v-model.trim="customer" required />
                </label>
                <label>
                  客户资料
                  <textarea
                    v-model.trim="profile"
                    rows="2"
                    maxlength="600"
                    placeholder="行业、需求背景等已核实信息"
                  ></textarea>
                </label>
              </template>
            </template>
            <template v-else>
              <p v-if="item.status !== 'valid'" class="acq-warning">
                这条线索目前只能登记丢单。继续跟进前请先恢复线索有效状态。
              </p>
              <label>
                销售阶段
                <select v-model="stage" required>
                  <option
                    v-for="(title, key) in stages"
                    :key="key"
                    :value="key"
                    :disabled="item.status !== 'valid' && key !== 'lost'"
                  >
                    {{ title }}
                  </option>
                </select>
              </label>
              <p v-if="closed" class="acq-warning">保存后机会将结束，已有跟进安排将清除。</p>
            </template>
            <label>
              {{ stage === 'won' ? '成交金额' : '预计金额' }}
              <input
                type="text"
                inputmode="decimal"
                pattern="[0-9]{1,13}(\.[0-9]{1,2})?"
                :required="stage === 'won'"
                v-model.trim="amount"
                placeholder="人民币，最多两位小数"
              />
            </label>
            <label>
              跟进记录
              <textarea v-model.trim="note" rows="3" required maxlength="300"></textarea>
            </label>
            <label v-if="!closed && enabled['crm.task']">
              下次跟进（北京时间）
              <input v-model="next" type="datetime-local" />
            </label>
          </template>
          <template v-else-if="mode === 'correct'">
            <p>更正会保留原文，按当前产品重新分析，并使其他产品基于旧修订的结论转为待复核。</p>
            <BatchReport v-if="preview" :receipt="preview" />
            <SignalFields
              v-else
              v-model="correction"
              correction
              :unit="item.assessments[0]?.product.size_unit || ''"
            />
          </template>
          <template v-else-if="mode === 'model'">
            <p>复核仅提供角色、意向和引文建议。评分、跟进安排和人工结论保持不变。</p>
            <label v-if="models?.endpoints.length">
              选择模型
              <select v-model="endpoint" required @change="allowed = false">
                <option value="" disabled>请选择本次使用的服务</option>
                <option v-for="m in models.endpoints" :key="m.id" :value="m.id" :disabled="!m.enabled">
                  {{ m.id }} · {{ m.model }} · {{ m.external ? '云端' : '本机'
                  }}{{ m.enabled ? '' : ' · 未启用' }}
                </option>
              </select>
            </label>
            <p v-else>未配置可调用的模型。内置离线分类器由重新分析触发，详见模型中心。</p>
            <template v-if="target?.external">
              <p class="acq-warning">
                本次调用会发送本条原文和产品事实。程序会尝试遮盖常见联系方式，仍可能含有个人信息，服务商可能计费。
              </p>
              <label class="acq-check">
                <input type="checkbox" required v-model="allowed" />
                我已核对资料并允许本次发往 {{ target.id }}（{{ target.model }}）
              </label>
            </template>
          </template>
          <div class="acq-actions acq-end">
            <button v-if="mode === 'correct' && preview" type="button" @click="backToCorrection">
              <ArrowLeft />
              返回编辑
            </button>
            <button v-else type="button" @click="back">
              <ArrowLeft />
              返回详情
            </button>
            <button v-if="mode === 'sale'" class="primary">
              {{ item.deal ? '保存跟进' : '保存机会' }}
            </button>
            <button v-if="mode === 'review'" class="primary">保存复核</button>
            <button
              v-if="mode === 'correct'"
              class="primary"
              :disabled="preview && !preview.counts.updated"
            >
              {{ preview ? '确认更正' : '预览更正' }}
            </button>
            <button
              v-if="mode === 'model' && models?.endpoints.length"
              class="primary"
              :disabled="!target || !target.enabled || (target.external && !allowed)"
            >
              提交复核
            </button>
          </div>
        </fieldset>
      </form>
    </div>
  </Modal>
</template>
