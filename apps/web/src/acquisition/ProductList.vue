<script setup lang="ts">
import { ref, shallowRef } from 'vue'
import { ArrowRight, History } from '@lucide/vue'
import Modal from '../Modal.vue'
import { explain } from '../api'
import { client, when, type Product, type ProductVersion } from './data'
defineEmits<{ edit: [Product]; intake: [string] }>()
const props = defineProps<{ workspace: string; products: Product[]; canCreate: boolean }>()
const versions = shallowRef<ProductVersion[]>([]),
  error = ref(''),
  busy = ref(false)
async function history(p: Product) {
  if (busy.value) return
  busy.value = true
  error.value = ''
  try {
    versions.value = await client(props.workspace).get('/products/' + p.id + '/versions')
  } catch (e) {
    error.value = explain(e)
  } finally {
    busy.value = false
  }
}
</script>
<template>
  <div class="paper">
    <div v-if="error" role="alert" class="error">{{ error }}</div>
    <div v-for="p in products" :key="p.id" class="acq-block">
      <div class="acq-line">
        <div class="acq-actions">
          <h2>{{ p.profile.name }}</h2>
          <span class="version">v{{ p.version }}</span>
        </div>
        <div class="acq-actions">
          <button class="text-btn" :disabled="busy" @click="history(p)">
            <History />
            版本记录
          </button>
          <button :disabled="!canCreate" @click="$emit('edit', p)">修改产品</button>
          <button @click="$emit('intake', p.id)">
            用此产品筛选
            <ArrowRight />
          </button>
        </div>
      </div>
      <p class="muted" v-if="p.profile.description">{{ p.profile.description }}</p>
      <dl class="acq-info">
        <dt>匹配词</dt>
        <dd>{{ p.profile.terms.join('、') }}</dd>
        <dt>目标客户</dt>
        <dd>
          {{
            [...p.profile.industries, ...p.profile.roles, ...p.profile.regions].join('、') || '未限定'
          }}
        </dd>
        <dt>采购规模</dt>
        <dd>
          {{ p.profile.minimum ?? '不限' }} 至 {{ p.profile.maximum ?? '不限' }}
          {{ p.profile.size_unit }} {{ p.profile.size_required ? ' · 未知时需补充' : '' }}
        </dd>
        <dt>排除词</dt>
        <dd>{{ p.profile.excluded.join('、') || '无' }}</dd>
        <dt>产品事实</dt>
        <dd>
          <p v-for="(fact, i) in p.profile.facts" :key="i">
            {{ fact.text }} · {{ fact.source
            }}{{ fact.expires_on ? ' · 有效至 ' + fact.expires_on : '' }}
          </p>
          <span v-if="!p.profile.facts.length">未填写，自动入池前需人工核实。</span>
        </dd>
      </dl>
      <small>更新于 {{ when(p.created_at) }} · 产品 ID {{ p.id }}</small>
    </div>
  </div>
  <Modal v-if="versions.length" class="acq-dialog" title="版本记录" @close="versions = []">
    <details v-for="v in versions" :key="v.version" :open="v === versions[0]" class="acq-fold">
      <summary>v{{ v.version }} · {{ v.profile.name }} · {{ when(v.created_at) }}</summary>
      <p>{{ v.profile.description }}</p>
      <p>关键词 {{ v.profile.terms.join('、') }}</p>
      <p>
        画像
        {{ [...v.profile.industries, ...v.profile.roles, ...v.profile.regions].join('、') || '未限定' }}
        · 排除 {{ v.profile.excluded.join('、') || '无' }}
      </p>
      <p>
        规模 {{ v.profile.minimum ?? '不限' }} 至 {{ v.profile.maximum ?? '不限' }}
        {{ v.profile.size_unit }} · {{ v.profile.size_required ? '必填' : '可选' }}
      </p>
      <p>
        评分权重 {{ v.profile.weights.join(' / ') }} · 等级门槛 {{ v.profile.thresholds.join(' / ') }}
      </p>
      <p v-for="(f, i) in v.profile.facts" :key="i">{{ f.text }} · {{ f.source }} {{ f.expires_on }}</p>
    </details>
  </Modal>
</template>
