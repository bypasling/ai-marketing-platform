<script setup lang="ts">
import { channels, type Signal } from './data'
const record = defineModel<Signal>({ required: true })
defineProps<{ correction?: boolean; unit: string }>()
</script>
<template>
  <div class="acq-form">
    <label class="acq-wide">
      需求原文
      <textarea
        v-model="record.text"
        rows="4"
        :required="!record.withdrawn"
        maxlength="3000"
        placeholder="保留客户原话，例如饮料厂采购 6 台自动贴标机，请报价。"
      ></textarea>
    </label>
    <label>
      客户名称
      <input v-model.trim="record.customer" maxlength="160" placeholder="未确认可以留空" />
    </label>
    <label>
      渠道
      <input
        v-model.trim="record.channel"
        :readonly="correction"
        maxlength="60"
        list="signal-channels"
        required
      />
    </label>
    <datalist id="signal-channels">
      <option v-for="ch in channels" :key="ch">{{ ch }}</option>
    </datalist>
    <label>
      采购规模{{ unit ? '（' + unit + '）' : '' }}
      <input
        type="number"
        min="1"
        max="1000000000"
        v-model.number="record.size"
        placeholder="可从原文提取"
      />
    </label>
    <label>
      地区
      <input maxlength="60" v-model.trim="record.region" placeholder="按原始资料填写" />
    </label>
    <label>
      行业
      <input maxlength="60" v-model.trim="record.industry" />
    </label>
    <label>
      职务
      <input maxlength="60" v-model.trim="record.role" />
    </label>
    <label v-if="!correction">
      发布日期
      <input type="date" v-model="record.published_at" />
    </label>
    <label v-if="!correction">
      截止日期（含当天）
      <input type="date" v-model="record.expires_at" />
    </label>
    <template v-else>
      <label>
        发布时间
        <input v-model.trim="record.published_at" placeholder="带时区的时间或日期" />
      </label>
      <label>
        截止时间
        <input v-model.trim="record.expires_at" placeholder="带时区的时间或日期" />
      </label>
    </template>
    <details class="acq-wide acq-fold" :open="correction">
      <summary>原文链接、来源编号与修订</summary>
      <div class="acq-form">
        <label>
          发言者
          <input v-model.trim="record.author" maxlength="300" />
        </label>
        <label>
          来源链接
          <input type="url" maxlength="1000" v-model.trim="record.url" placeholder="https://" />
        </label>
        <label>
          来源账号标识
          <input :readonly="correction" maxlength="96" v-model.trim="record.account" />
        </label>
        <label>
          外部编号
          <input
            v-model.trim="record.external_id"
            :readonly="correction"
            maxlength="160"
            placeholder="首次留空自动生成"
          />
        </label>
        <label>
          修订号
          <input
            type="number"
            v-model.number="record.revision"
            :readonly="correction"
            min="1"
            max="2147483647"
            placeholder="1"
          />
        </label>
        <label class="acq-check">
          <input type="checkbox" v-model="record.withdrawn" />
          原需求已撤销
        </label>
      </div>
      <p>更正或撤销请保留原渠道、账号和外部编号，并递增修订号。原始记录会保留。</p>
    </details>
  </div>
</template>
