<script setup lang="ts">
import { ref, computed, onBeforeUnmount, nextTick } from 'vue'
import { Plus, X } from '@lucide/vue'
import Modal from '../Modal.vue'
import { explain } from '../api'
import { client, grades, statuses, points, type Product, type Profile, type Status } from './data'
import { newProfile, equipment } from './equipment'

const props = defineProps<{ workspace: string; product?: Product; enabled: Record<string, boolean> }>()
const emit = defineEmits<{ close: []; saved: [{ id: string; version: number }]; dirty: [boolean] }>()
const service = client(props.workspace)
const fields = {
  terms: '匹配关键词',
  industries: '目标行业',
  roles: '决策角色',
  regions: '服务地区',
  excluded: '排除词',
}
const weights = ['产品匹配', '购买意向', '目标画像', '需求规模', '信息时效', '证据质量']
const units = [
  '台',
  '件',
  '套',
  '家',
  '间',
  '个门店',
  '座',
  '所',
  '人',
  '名',
  '个账号',
  '辆',
  '箱',
  '吨',
  '只',
  '个',
]
const current = ref<Profile>(props.product ? structuredClone(props.product.profile) : newProfile())
const terms = ref(words(current.value))
const busy = ref(false),
  error = ref(''),
  dirty = ref(false),
  heading = ref<HTMLElement>()
const editing = !!props.product
const impact = ref<{
  items: {
    id: string
    text: string
    before: number | null
    after: number | null
    previous: Status
    status: Status
  }[]
}>()
const total = computed(() => current.value.weights.reduce((n, v) => n + Number(v), 0))
function words(profile: Profile) {
  return Object.fromEntries(
    (Object.keys(fields) as (keyof typeof fields)[]).map((k) => [k, profile[k].join('、')]),
  )
}
function touch() {
  if (!dirty.value) {
    dirty.value = true
    emit('dirty', true)
  }
}
function fill() {
  if (dirty.value && !window.confirm('用设备示例替换本次尚未保存的产品资料？')) return
  current.value = equipment()
  terms.value = words(current.value)
  touch()
}
function addFact() {
  current.value.facts.push({ text: '', source: '', expires_on: null })
  touch()
}
function removeFact(index: number) {
  current.value.facts.splice(index, 1)
  touch()
}
function backFromImpact() {
  impact.value = undefined
  error.value = ''
}
function close() {
  if (!dirty.value || window.confirm('放弃尚未保存的产品资料？')) emit('close')
}
function profile() {
  const p = { ...current.value }
  for (const key of Object.keys(fields) as (keyof typeof fields)[]) {
    p[key] = Array.from(
      new Set(
        terms.value[key]
          .split(/[，,、\n]/)
          .map((s) => s.trim())
          .filter(Boolean),
      ),
    )
    if (p[key].length > 40 || p[key].some((v) => v.length > 60)) {
      error.value = fields[key] + '最多 40 项，每项最多 60 字。'
      return
    }
  }
  if (!p.name.trim() || !p.terms.length) error.value = '请填写产品名称和至少一个匹配词。'
  else if (p.minimum && p.maximum && p.minimum > p.maximum) error.value = '最小规模不能高于最大规模。'
  else if (p.facts.some((f) => !f.text.trim() || !f.source.trim()))
    error.value = '请填全事实和出处，或移除空白事实。'
  else if (total.value !== 100 || p.weights.some((x) => !Number.isInteger(x) || x < 0 || x > 100))
    error.value = '各项权重须为 0 至 100 的整数，合计应为 100。'
  else if (
    p.thresholds.some((v, i, a) => !Number.isInteger(v) || v < 0 || v > 100 || (i > 0 && v >= a[i - 1]))
  )
    error.value = '等级门槛须为 0 至 100 的整数，按 S、A、B、C 依次递减。'
  if (error.value) return
  p.minimum = p.minimum || null
  p.maximum = p.maximum || null
  p.facts = p.facts.map((f) => ({ ...f, expires_on: f.expires_on || null }))
  return p
}
async function submit() {
  if (busy.value) return
  error.value = ''
  const p = profile()
  if (!p) return
  busy.value = true
  try {
    const previous = props.product
    if (previous && !impact.value) {
      impact.value = await service.preview('/products/' + previous.id + '/preview', {
        version: previous.version,
        profile: p,
      })
      await nextTick()
      heading.value?.focus()
    } else {
      const result = await service.post<{ id: string; version: number }>(
        previous ? '/products/' + previous.id + '/versions' : '/products',
        previous ? { version: previous.version, profile: p } : p,
      )
      emit('saved', result)
    }
  } catch (e) {
    error.value = explain(e)
  } finally {
    busy.value = false
  }
}
onBeforeUnmount(() => emit('dirty', false))
</script>

<template>
  <Modal
    class="acq-dialog"
    :title="editing ? '修改产品 · v' + product?.version : '新建产品'"
    :busy
    @close="close"
  >
    <form @submit.prevent="submit" @input="touch">
      <fieldset v-if="!impact" :disabled="busy" class="acq-form">
        <div class="acq-line acq-wide" v-if="!editing">
          <p>可从设备例子开始，保存前可以修改。</p>
          <button type="button" @click="fill" :disabled="!enabled['kb.fact'] || !enabled['kb.icp']">
            填入设备示例
          </button>
        </div>
        <label>
          产品名称
          <input
            required
            maxlength="60"
            v-model.trim="current.name"
            placeholder="例如自动贴标机"
            autocomplete="off"
          />
        </label>
        <label>
          产品简介
          <input
            maxlength="1000"
            v-model.trim="current.description"
            placeholder="适用场景或解决的问题"
          />
        </label>
        <label class="acq-wide">
          匹配关键词
          <small>多项用顿号分隔</small>
          <input v-model="terms.terms" required placeholder="产品名、别名、应用场景" />
        </label>
        <div class="acq-wide acq-line acq-rule">
          <h3>产品事实与出处</h3>
          <button
            type="button"
            class="text-btn"
            :disabled="current.facts.length >= 12 || !enabled['kb.fact']"
            @click="addFact"
          >
            <Plus />
            添加事实
          </button>
        </div>
        <p v-if="!current.facts.length" class="acq-wide">
          {{
            enabled['kb.fact']
              ? '自动入池需要可核实的依据。请在事实中写明产品匹配词。'
              : '请先在功能开关中开启产品事实。'
          }}
        </p>
        <div v-for="(fact, i) in current.facts" :key="i" class="acq-wide acq-fact">
          <label>
            事实内容
            <input required maxlength="250" v-model.trim="fact.text" placeholder="支持的规格或能力" />
          </label>
          <label>
            出处
            <input required maxlength="300" v-model.trim="fact.source" placeholder="手册或文档章节" />
          </label>
          <label>
            有效期至
            <input type="date" v-model="fact.expires_on" />
          </label>
          <button type="button" class="icon" :aria-label="'移除事实 ' + (i + 1)" @click="removeFact(i)">
            <X />
          </button>
        </div>
        <h3 class="acq-wide acq-rule">目标客户与筛选条件</h3>
        <template v-if="enabled['kb.icp']">
          <label>
            目标行业
            <input v-model="terms.industries" placeholder="食品、饮料" />
          </label>
          <label>
            决策角色
            <input v-model="terms.roles" placeholder="采购、负责人" />
          </label>
          <label>
            服务地区
            <input v-model="terms.regions" placeholder="留空表示不限地区" />
          </label>
          <label>
            排除词
            <input v-model="terms.excluded" placeholder="二手、租借" />
          </label>
          <div class="acq-wide acq-units">
            <label>
              最小规模
              <input
                type="number"
                min="1"
                max="1000000000"
                v-model.number="current.minimum"
                placeholder="不限"
              />
            </label>
            <label>
              最大规模
              <input
                type="number"
                min="1"
                max="1000000000"
                v-model.number="current.maximum"
                placeholder="不限"
              />
            </label>
            <label>
              规模单位
              <select v-model="current.size_unit">
                <option value="">自动识别</option>
                <option v-for="u in units" :key="u">{{ u }}</option>
              </select>
            </label>
          </div>
          <label class="acq-check acq-wide">
            <input type="checkbox" v-model="current.size_required" />
            规模不明时标记为待补充
          </label>
        </template>
        <p v-else class="acq-wide">客户画像未启用或已暂停。</p>
        <details class="acq-wide acq-fold">
          <summary>评分权重与等级门槛 · 合计 {{ total }} 分</summary>
          <div class="acq-weights">
            <label v-for="(title, i) in weights" :key="title">
              {{ title }}
              <input type="number" min="0" max="100" v-model.number="current.weights[i]" />
            </label>
          </div>
          <p>门槛从高到低排列。低于 C 的归为 D，S 和 A 进入高意向候选。</p>
          <div class="acq-grades">
            <label v-for="(g, i) in grades.slice(0, 4)" :key="g">
              {{ g }} 级
              <input type="number" min="0" max="100" v-model.number="current.thresholds[i]" />
            </label>
          </div>
        </details>
      </fieldset>
      <div v-else>
        <h3 tabindex="-1" ref="heading">预计影响 · {{ impact.items.length }} 条</h3>
        <p>取最近更新的最多 50 条线索试算。保存新版本后，旧线索暂列待复核，需在详情中重新分析。</p>
        <div v-for="item in impact.items" :key="item.id" class="acq-compare">
          <p>{{ item.text }}</p>
          <span>
            {{ statuses[item.previous] }} {{ points(item.before) }} →
            <b>{{ statuses[item.status] }} {{ points(item.after) }}</b>
          </span>
        </div>
      </div>
      <div v-if="error" role="alert" class="error">{{ error }}</div>
      <div class="acq-actions acq-end">
        <button v-if="impact" type="button" :disabled="busy" @click="backFromImpact">返回编辑</button>
        <button v-else type="button" :disabled="busy" @click="close">取消</button>
        <button class="primary" :disabled="busy">
          {{ editing ? (impact ? '保存新版本' : '预览影响') : '保存产品' }}
        </button>
      </div>
    </form>
  </Modal>
</template>
