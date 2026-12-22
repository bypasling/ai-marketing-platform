<script setup lang="ts">
import { computed } from 'vue'
import { ExternalLink } from '@lucide/vue'
import { date } from '../api'
import {
  points,
  money,
  stages,
  when,
  statuses,
  intents,
  identities,
  nameOf,
  type Detail,
  type Job,
} from './data'
const props = defineProps<{ lead: Detail }>()
const factList = computed(() => props.lead.assessments[0]?.product?.facts || [])
const jobs: Record<string, string> = {
  queued: '等待中',
  running: '复核中',
  done: '已完成',
  failed: '未完成',
  stale: '已过期',
}
const kinds: Record<string, string> = { review: '人工复核', followup: '跟进', opened: '创建销售机会' }
function obsolete(job: Job) {
  return (
    job.lead_version !== props.lead.version || props.lead.outdated || props.lead.status === 'expired'
  )
}
</script>
<template>
  <div class="acq-line">
    <div>
      <h3>{{ nameOf(lead) }}</h3>
      <p>
        {{ lead.channel }} · {{ lead.product }} v{{ lead.product_version }} ·
        {{ statuses[lead.status] }}
      </p>
    </div>
    <div class="acq-rating" v-if="lead.score != null">
      <b>{{ lead.grade }}</b>
      <span>{{ points(lead.score) }}</span>
    </div>
  </div>
  <div v-if="lead.deal" class="acq-summary">
    <span>{{ lead.deal.customer }}</span>
    <b>{{ stages[lead.deal.stage] }}</b>
    <span>{{ money(lead.deal.amount) }}</span>
    <span v-if="lead.deal.next_at">下次 {{ when(lead.deal.next_at) }}</span>
  </div>
  <div class="acq-quote">
    <span class="acq-line">
      <b>需求原文 · 修订 {{ lead.latest_revision }}</b>
      <small>{{ lead.published_at ? when(lead.published_at) : '发布日期未知' }}</small>
    </span>
    <p>{{ lead.signal.text }}</p>
    <div v-if="lead.signal.url || lead.signal.author || lead.signal.expires_at" class="acq-meta">
      <span v-if="lead.signal.author">{{ lead.signal.author }}</span>
      <span v-if="lead.signal.expires_at">失效时间 {{ date(lead.signal.expires_at) }}</span>
      <a
        v-if="lead.signal.url"
        :href="lead.signal.url"
        target="_blank"
        rel="noreferrer noopener nofollow"
      >
        查看原文
        <ExternalLink />
      </a>
    </div>
  </div>
  <p :class="lead.status === 'valid' ? 'acq-positive' : 'acq-warning'">{{ lead.reason }}</p>
  <template v-if="!lead.outdated && lead.status !== 'expired'">
    <div class="acq-summary">
      <b>{{ identities[lead.role] }}</b>
      <span>
        {{ intents[lead.intent] }}
        <template v-if="lead.result.quote">· “{{ lead.result.quote }}”</template>
      </span>
      <span v-if="lead.result.size">
        规模 {{ lead.result.size }}{{ lead.assessments[0]?.product.size_unit }}
      </span>
      <span v-if="lead.reviewed">
        系统初判 {{ statuses[lead.result.status] }} · {{ lead.result.reason }}
      </span>
    </div>
    <div v-if="lead.result.dimensions.length" class="acq-dimensions">
      <div v-for="dim in lead.result.dimensions" :key="dim.title">
        <span>{{ dim.title }}</span>
        <meter :min="0" :max="Math.max(dim.max, 1)" :value="dim.points" :aria-label="dim.title" />
        <b>{{ dim.points }} / {{ dim.max }}</b>
        <small>{{ dim.evidence }}</small>
      </div>
    </div>
    <div v-if="lead.result.fact_ids.length" class="acq-facts">
      <h3>产品依据</h3>
      <div v-for="id in lead.result.fact_ids" :key="id" class="acq-line">
        <span>{{ id }} · {{ factList[Number(id.slice(1)) - 1]?.text }}</span>
        <small>{{ factList[Number(id.slice(1)) - 1]?.source }}</small>
      </div>
    </div>
    <p v-if="lead.result.unknown.length">尚待核实 · {{ lead.result.unknown.join('、') }}</p>
    <p v-if="lead.result.suggestion" class="acq-advice">
      离线模型建议 ·
      {{ lead.result.suggestion.reason || identities[lead.result.suggestion.role || 'unknown'] }}
      <template v-if="lead.result.suggestion.quote">· “{{ lead.result.suggestion.quote }}”</template>
    </p>
  </template>
  <slot />
  <div v-if="lead.events.length" class="acq-log">
    <h3>复核与跟进</h3>
    <div v-for="e in lead.events" :key="e.id">
      <div class="acq-line">
        <b>
          {{ kinds[e.kind] || e.kind }} {{ e.details.status ? statuses[e.details.status] : '' }}
          {{ e.details.stage ? stages[e.details.stage] : '' }}
        </b>
        <small>{{ e.username }} · {{ when(e.created_at) }}</small>
      </div>
      <p>{{ e.details.note }}</p>
      <span class="small" v-if="e.details.amount || e.details.next_at">
        {{ e.details.amount ? money(e.details.amount) : '' }}
        {{ e.details.next_at ? '跟进安排 ' + when(e.details.next_at) : '' }}
      </span>
    </div>
  </div>
  <div v-if="lead.jobs.length" class="acq-log">
    <h3>模型复核记录</h3>
    <div v-for="job in lead.jobs" :key="job.id">
      <div class="acq-line">
        <span>{{ job.model }} · {{ jobs[job.state] }} {{ obsolete(job) ? ' · 历史版本' : '' }}</span>
        <small>{{ when(job.created_at) }}</small>
      </div>
      <p v-if="job.reason">{{ job.reason }}</p>
      <p v-else-if="job.output">
        {{ identities[job.output.role] }} · {{ intents[job.output.intent] }} {{ job.output.quote }}
        {{ job.output.fact_ids.join('、') }}
      </p>
    </div>
  </div>
  <details class="acq-fold">
    <summary>来源记录 · {{ lead.revisions.length }} 次修订</summary>
    <p>
      来源编号 {{ lead.external_id }} {{ lead.signal.account ? ' · 账号 ' + lead.signal.account : '' }}
    </p>
    <div class="acq-compare" v-for="r in lead.revisions" :key="r.revision">
      <b>修订 {{ r.revision }} · {{ date(r.created_at) }} {{ r.body.withdrawn ? ' · 已撤销' : '' }}</b>
      <p>{{ r.body.text }}</p>
      <p>
        {{
          [r.body.customer, r.body.author, r.body.industry, r.body.region, r.body.role, r.body.size]
            .filter(Boolean)
            .join(' · ')
        }}
      </p>
      <small>批次 {{ r.batch_id }}</small>
    </div>
  </details>
  <details class="acq-fold">
    <summary>分析记录 · {{ lead.assessments.length }} 次分析</summary>
    <div class="acq-compare" v-for="a in lead.assessments" :key="a.version">
      <b>
        {{ a.product.name }} v{{ a.product_version }} · 修订 {{ a.revision }} · 开关 v{{
          a.feature_version
        }}
      </b>
      <p>{{ points(a.result.score) }} · {{ statuses[a.result.status] }} · {{ a.result.reason }}</p>
      <p v-for="f in a.result.fact_ids" :key="f">
        {{ f }} · {{ a.product.facts[Number(f.slice(1)) - 1]?.text }} ·
        {{ a.product.facts[Number(f.slice(1)) - 1]?.source }}
      </p>
      <small>
        {{ date(a.result.evaluated_at) }} · {{ a.result.rule }} {{ a.result.suggestion?.model }}
      </small>
    </div>
  </details>
</template>
