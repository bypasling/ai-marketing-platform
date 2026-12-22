<script setup lang="ts">
import { computed, ref, shallowRef, nextTick } from 'vue'
import { Download, Plus, X, ArrowRight, ArrowLeft } from '@lucide/vue'
import { explain } from '../api'
import Modal from '../Modal.vue'
import SignalFields from './SignalFields.vue'
import BatchReport from './BatchReport.vue'
import {
  client,
  compactSignal,
  useListing,
  when,
  channels,
  type Batch,
  type Signal,
  type Receipt,
  type Counts,
  type Product,
  type Capabilities,
} from './data'
import { sampleRows } from './equipment'

const props = defineProps<{
  workspace: string
  products: Product[]
  caps: Capabilities
  initial: string
}>()
const emit = defineEmits<{ dirty: [boolean]; open: [string]; inbox: [] }>()
const service = client(props.workspace)
const options = { file: '文件导入', form: '手动录入', example: '设备询价示例' }
type Mode = keyof typeof options
const formats: Record<string, string> = { file: '文件', form: '表单', hook: '签名回调' }
const targets = {
  channel: '渠道',
  external_id: '外部编号',
  text: '需求原文',
  customer: '客户名称',
  author: '发言者',
  account: '账号标识',
  url: '来源链接',
  industry: '行业',
  role: '职务',
  size: '规模',
  region: '地区',
  revision: '修订号',
  published_at: '发布时间',
  expires_at: '截止时间',
  withdrawn: '已撤销',
}
type History = {
  id: string
  kind: string
  product: string
  product_version: number
  counts: Counts
  created_at: string
}
const history = useListing<History[]>(() => '/imports', service.get)
const { data: past, error: pastError } = history
const selected = ref(props.initial || props.products[0]?.id)
const product = computed(() => props.products.find((p) => p.id === selected.value))
const mode = ref<Mode>('file')
const file = shallowRef<File>()
const inputKey = ref(0)
const mapping = ref<{ source: string; target: string }[]>([]),
  channel = ref('手动录入')
const record = ref<Signal>({ channel: '手动录入', text: '' })
const sample = ref<Signal[]>([])
const dirty = ref(false),
  busy = ref(false),
  notice = ref(''),
  error = ref('')
const batch = shallowRef<Batch>(),
  preview = shallowRef<Receipt>(),
  receipt = shallowRef<Receipt>()
const header = ref<HTMLElement>()
const enabled = computed(
  () => props.caps.enabled[mode.value === 'file' ? 'source.file' : 'source.form'],
)
const total = (counts: Counts) => (counts.created || 0) + (counts.updated || 0)

function mark(value = true) {
  dirty.value = value
  if (value) notice.value = ''
  emit('dirty', value)
}
function reset() {
  file.value = undefined
  inputKey.value++
  record.value = { channel: '手动录入', text: '' }
  sample.value = []
  channel.value = '手动录入'
  mapping.value = []
  batch.value = preview.value = undefined
  error.value = notice.value = ''
  mark(false)
}
function choose(key: Mode) {
  if (busy.value || mode.value === key) return
  if (dirty.value && !window.confirm('切换录入方式会清空未导入的内容。继续？')) return
  reset()
  mode.value = key
  if (key === 'example' && enabled.value) {
    sample.value = sampleRows()
    mark()
  }
}
function selectFile(event: Event) {
  file.value = (event.target as HTMLInputElement).files?.[0]
  error.value = ''
  mark(!!file.value)
}
function template() {
  const blob = new Blob(['\ufeff' + Object.values(targets).join(',') + '\r\n'], {
    type: 'text/csv;charset=utf-8',
  })
  const link = document.createElement('a')
  link.href = URL.createObjectURL(blob)
  link.download = '需求导入模板.csv'
  link.click()
  window.setTimeout(() => URL.revokeObjectURL(link.href), 1000)
}
async function build(): Promise<Batch | undefined> {
  if (!product.value) return
  const header = { product_id: product.value.id, product_version: product.value.version }
  if (mode.value !== 'file')
    return {
      ...header,
      kind: 'form',
      rows: mode.value === 'form' ? [compactSignal(record.value)] : sample.value,
    }
  const source = file.value
  if (!source || source.size === 0 || source.size > 2 * 1024 * 1024) {
    error.value = '请选择非空文件，大小不能超过 2 MiB。'
    return
  }
  const pairs = Object.fromEntries(mapping.value.map((entry) => [entry.source.trim(), entry.target]))
  if (pairs[''] || Object.keys(pairs).length !== mapping.value.length) {
    error.value = '映射中的原列名不能为空或重复。'
    return
  }
  const bytes = new Uint8Array(await source.arrayBuffer())
  let value = ''
  for (let i = 0; i < bytes.length; i += 16384)
    value += String.fromCharCode(...bytes.subarray(i, i + 16384))
  return {
    ...header,
    kind: 'file',
    filename: source.name,
    content: btoa(value),
    mapping: pairs,
    channel: channel.value,
  }
}
async function analyze() {
  if (busy.value || !enabled.value) return
  busy.value = true
  error.value = notice.value = ''
  try {
    const body = await build()
    if (!body) return
    const result = await service.preview<Receipt>('/imports/preview', body)
    batch.value = body
    preview.value = result
    await nextTick()
    header.value?.focus()
  } catch (e) {
    error.value = explain(e)
  } finally {
    busy.value = false
  }
}
async function confirm() {
  if (busy.value || !batch.value || !preview.value) return
  busy.value = true
  error.value = ''
  try {
    const result = await service.post<Receipt>('/imports', batch.value)
    reset()
    mode.value = 'file'
    notice.value =
      '已导入 ' +
      total(result.counts) +
      ' 条，跳过 ' +
      (result.rows.length - total(result.counts)) +
      ' 条。可在最近批次中查看逐行结果。'
    await history.reload()
  } catch (e) {
    error.value = explain(e)
  } finally {
    busy.value = false
  }
}
async function report(id: string) {
  busy.value = true
  error.value = ''
  try {
    receipt.value = await service.get('/imports/' + id)
  } catch (e) {
    error.value = explain(e)
  } finally {
    busy.value = false
  }
}
function follow(id: string) {
  receipt.value = undefined
  emit('open', id)
}
function addMapping() {
  mapping.value.push({ source: '', target: 'text' })
  mark()
}
function backToEditor() {
  preview.value = batch.value = undefined
  error.value = ''
}
</script>
<template>
  <section v-if="preview" class="paper acq-pad">
    <div class="acq-line">
      <div>
        <h2 tabindex="-1" ref="header">预览分析 · {{ product?.profile.name }}</h2>
        <p class="muted">本次尚未写入。重复、冲突和错误行会跳过，排除项留存以便复核。</p>
      </div>
      <div class="acq-actions">
        <button :disabled="busy" @click="backToEditor">
          <ArrowLeft />
          返回编辑
        </button>
        <button class="primary" :disabled="busy || !total(preview.counts)" @click="confirm">
          确认导入
        </button>
      </div>
    </div>
    <p v-if="error" role="alert" class="error">{{ error }}</p>
    <BatchReport :receipt="preview" />
  </section>
  <div class="acq-inbox" v-else>
    <section class="paper acq-pad">
      <div class="acq-line">
        <h2>导入需求</h2>
        <button class="text-btn" @click="emit('inbox')">
          查看线索池
          <ArrowRight />
        </button>
      </div>
      <div v-if="notice" role="status" class="notice">{{ notice }}</div>
      <p v-if="error" role="alert" class="error">{{ error }}</p>
      <form @submit.prevent="analyze">
        <fieldset class="acq-stack" :disabled="busy">
          <label>
            按产品筛选
            <select v-model="selected" required>
              <option v-for="p in products" :key="p.id" :value="p.id">
                {{ p.profile.name }} · v{{ p.version }}
              </option>
            </select>
          </label>
          <div class="acq-modes" role="group" aria-label="选择录入方式">
            <button
              v-for="(label, key) in options"
              type="button"
              :key="key"
              :aria-pressed="key === mode"
              @click="choose(key)"
            >
              {{ label }}
            </button>
          </div>
          <p v-if="!enabled" class="acq-warning">
            {{ mode === 'file' ? '文件导入未启用或已暂停。' : '表单录入未启用或已暂停。' }}
          </p>
          <template v-else-if="mode === 'file'">
            <label>
              选择文件
              <input
                :key="inputKey"
                type="file"
                accept=".csv,.xlsx,.jsonl"
                required
                @change="selectFile"
              />
            </label>
            <div class="acq-line">
              <p class="muted">CSV、单表 XLSX 或 JSONL，最多 200 条、64 列、2 MiB。</p>
              <button type="button" class="text-btn" @click="template">
                <Download />
                下载 CSV 模板
              </button>
            </div>
            <label>
              缺少渠道时使用
              <input maxlength="60" list="fallback" required v-model.trim="channel" @input="mark()" />
            </label>
            <datalist id="fallback">
              <option v-for="ch in channels" :key="ch">{{ ch }}</option>
            </datalist>
            <details class="acq-fold">
              <summary>自定义列名映射</summary>
              <p>模板中的字段自动识别。仅为自有文件中名称不同的列添加映射。</p>
              <div class="acq-mapping" v-for="(entry, i) in mapping" :key="i">
                <input
                  v-model.trim="entry.source"
                  placeholder="原列名"
                  required
                  :aria-label="'原列名 ' + (i + 1)"
                />
                <select v-model="entry.target" :aria-label="'目标字段 ' + (i + 1)">
                  <option v-for="(title, key) in targets" :key="key" :value="key">{{ title }}</option>
                </select>
                <button
                  class="icon"
                  type="button"
                  :aria-label="'移除映射 ' + (i + 1)"
                  @click="mapping.splice(i, 1)"
                >
                  <X />
                </button>
              </div>
              <button
                class="text-btn"
                type="button"
                :disabled="mapping.length >= 15"
                @click="addMapping"
              >
                <Plus />
                添加映射
              </button>
            </details>
          </template>
          <SignalFields
            v-else-if="mode === 'form'"
            :unit="product?.profile.size_unit || ''"
            v-model="record"
            @input="mark()"
          />
          <template v-else>
            <p>
              以下 {{ sample.length }} 条均为虚构的 B2B
              设备需求和对照样本，确认后会进入当前工作区的统计。建议在独立工作区体验。
            </p>
            <p v-if="product?.profile.name !== '自动贴标机'" class="acq-warning">
              示例对应自动贴标机。当前产品不同，可能出现大量排除项。
            </p>
            <details class="acq-fold">
              <summary>查看示例原文</summary>
              <p v-for="s in sample" :key="s.external_id">{{ s.customer }} · {{ s.text }}</p>
            </details>
          </template>
          <div class="acq-line">
            <small>仅导入获准使用的资料。预览使用本机分析，不发送消息。</small>
            <button class="primary" :disabled="!enabled || !product || busy">
              {{ busy ? '处理中…' : '预览分析' }}
            </button>
          </div>
        </fieldset>
      </form>
    </section>
    <div class="acq-stack">
      <section class="paper">
        <div class="acq-block">
          <h2>最近批次</h2>
          <p class="muted">查看每条需求的处理结果。</p>
        </div>
        <p v-if="pastError" role="alert" class="error">{{ pastError }}</p>
        <p v-else-if="!past?.length" class="empty">暂无导入记录</p>
        <button class="acq-task" v-for="b in past" :key="b.id" :disabled="busy" @click="report(b.id)">
          <span class="acq-line">
            <b>{{ b.product }} · v{{ b.product_version }}</b>
            <small>{{ formats[b.kind] }}</small>
          </span>
          <span class="acq-line">
            <small>{{ when(b.created_at) }}</small>
            <span>写入 {{ total(b.counts) }} 条</span>
          </span>
        </button>
      </section>
      <details class="paper acq-pad">
        <summary>授权回调接入</summary>
        <p>
          {{ caps.enabled['source.hook'] ? '工作区已启用回调。' : '工作区回调尚未开启。' }}
          仅接收服务端已配置的签名来源。
        </p>
        <small>工作区 ID {{ workspace }}</small>
        <p v-for="s in caps.sources" :key="s.name">
          {{ s.channel }} · /hooks/v1/{{ s.name }} · 产品 {{ s.product_id }}
        </p>
        <p v-if="!caps.sources.length">尚未配置来源。详见使用指南中的 AMP_HOOK_SOURCES。</p>
      </details>
    </div>
  </div>
  <Modal v-if="receipt" class="acq-dialog" title="导入回执" @close="receipt = undefined">
    <BatchReport :receipt @open="follow" />
  </Modal>
</template>
