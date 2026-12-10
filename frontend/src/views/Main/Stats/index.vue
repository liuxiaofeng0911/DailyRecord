<template>
  <div class="page stats-page">
    <div class="row-between page-head">
      <div>
        <h2 class="page-title">统计</h2>
        <p class="page-subtitle">记录密度、连续天数，以及加班、调休与影视的独立视角。</p>
      </div>
      <div class="head-actions">
        <RefreshButton :last-updated="lastUpdated" :loading="refreshing" @refresh="run(false)" />
        <a-select v-model:value="year" :options="yearOptions" style="width: 120px" @change="run(false)" />
      </div>
    </div>

    <div class="surface category-bar">
      <a-radio-group
        v-model:value="activeCategory"
        button-style="solid"
        class="category-switch"
        @change="run(false)"
      >
        <a-radio-button
          v-for="item in CATEGORY_OPTIONS"
          :key="item.value"
          :value="item.value"
          :title="item.hint"
        >
          {{ item.label }}
        </a-radio-button>
      </a-radio-group>
      <span class="muted category-tip">{{ activeCategoryHint }}</span>
    </div>

    <a-spin :spinning="loading">
      <div v-if="activeCategory === 'OVERVIEW'" class="page-sections">
        <div class="metric-grid">
          <div class="surface metric">
            <span>记录天数</span>
            <strong>{{ overview.totals.days }}</strong>
          </div>
          <div class="surface metric">
            <span>照片数量</span>
            <strong>{{ overview.totals.photos }}</strong>
          </div>
          <div class="surface metric">
            <span>当前连续</span>
            <strong>{{ overview.totals.currentStreak }} 天</strong>
          </div>
          <div class="surface metric">
            <span>最长连续</span>
            <strong>{{ overview.totals.longestStreak }} 天</strong>
          </div>
        </div>

        <section class="surface">
          <div class="row-between section-head">
            <strong>{{ year }} 年记录热力图</strong>
            <span class="muted">点击方块进入当天</span>
          </div>
          <Heatmap :year="year" :days="overview.days" @select="openDay" />
        </section>

        <section class="surface">
          <div class="row-between section-head">
            <strong>月度签到率</strong>
          </div>
          <BaseChart
            :option="monthOption"
            :height="280"
            aria-label="月度签到率柱状图，纵轴为 0 到 100%"
            @chart-click="onMonthClick"
          />
          <a-table
            class="month-table"
            size="small"
            :columns="monthColumns"
            :data-source="monthRows"
            :pagination="false"
            row-key="month"
            :scroll="{ x: 420 }"
          />
        </section>

        <div class="chart-grid">
          <section class="surface">
            <div class="row-between section-head">
              <strong>情绪分布</strong>
              <span class="muted">按记录天数</span>
            </div>
            <BaseChart
              v-if="overview.moods.length"
              :option="moodOption"
              :height="280"
              aria-label="情绪分布环形图"
            />
            <a-empty v-else description="这一年还没有记录情绪" />
          </section>

          <section class="surface">
            <div class="row-between section-head">
              <strong>常用标签</strong>
              <span class="muted">Top 12</span>
            </div>
            <BaseChart
              v-if="overview.topTags.length"
              :option="tagOption"
              :height="280"
              aria-label="常用标签横向条形图"
            />
            <a-empty v-else description="这一年还没有标签" />
          </section>
        </div>

        <section class="surface">
          <div class="row-between section-head">
            <strong>近 30 天记录</strong>
            <span class="muted">有记录即打卡</span>
          </div>
          <BaseChart :option="recentOption" :height="220" aria-label="近 30 天记录折线图" />
        </section>
      </div>

      <div v-else class="page-sections">
        <div class="metric-grid">
          <div v-for="card in categoryMetricCards" :key="card.label" class="surface metric">
            <span>{{ card.label }}</span>
            <strong>{{ card.value }}</strong>
            <em v-if="card.hint" class="metric-hint">{{ card.hint }}</em>
          </div>
        </div>

        <section v-if="showBalance" class="surface balance-card">
          <div>
            <strong>调休余额（参考）</strong>
            <p class="muted balance-tip">
              全量已录入的加班天数减去调休天数，不受年份筛选影响；不含系统启用前的历史，仅作参考。
            </p>
          </div>
          <span class="balance-value" :class="{ negative: categoryData.totals.compLeaveBalance < 0 }">
            {{ formatDays(categoryData.totals.compLeaveBalance) }} 天
          </span>
        </section>

        <section class="surface">
          <div class="row-between section-head">
            <strong>{{ year }} 年{{ categoryName }}热力图</strong>
            <span class="muted">颜色越深，当天{{ categoryUnit }}越多；点击进入当天</span>
          </div>
          <Heatmap
            :year="year"
            :days="categoryData.days"
            value-key="amount"
            :value-unit="categoryUnit"
            :empty-label="`${categoryName}记录`"
            @select="openDay"
          />
        </section>

        <section class="surface">
          <div class="row-between section-head">
            <strong>{{ categoryName }}月度分布</strong>
            <span class="muted">每月合计{{ categoryUnit }}</span>
          </div>
          <BaseChart
            :option="categoryMonthOption"
            :height="280"
            :aria-label="`${categoryName}月度分布图`"
          />
          <a-table
            class="month-table"
            size="small"
            :columns="categoryMonthColumns"
            :data-source="categoryMonthRows"
            :pagination="false"
            row-key="month"
            :scroll="{ x: 440 }"
          />
        </section>

        <div v-if="isMedia" class="chart-grid">
          <section class="surface">
            <div class="row-between section-head">
              <strong>类型分布</strong>
              <span class="muted">按作品数</span>
            </div>
            <BaseChart
              v-if="categoryData.breakdown.length"
              :option="mediaTypeOption"
              :height="280"
              aria-label="影视类型分布环形图"
            />
            <a-empty v-else description="这一年还没有影视记录" />
          </section>

          <section class="surface">
            <div class="row-between section-head">
              <strong>评分分布</strong>
              <span class="muted">1-5 星</span>
            </div>
            <BaseChart
              v-if="ratedCount"
              :option="mediaRatingOption"
              :height="280"
              aria-label="影视评分分布柱状图"
            />
            <a-empty v-else description="还没有填写评分" />
          </section>
        </div>

        <section v-else class="surface">
          <div class="row-between section-head">
            <strong>近 30 天{{ categoryName }}</strong>
            <span class="muted">按天合计</span>
          </div>
          <BaseChart
            :option="categoryRecentOption"
            :height="220"
            :aria-label="`近 30 天${categoryName}趋势`"
          />
        </section>

        <section class="surface">
          <div class="row-between section-head">
            <strong>最近明细</strong>
            <span class="muted">点击日期回到当天记录</span>
          </div>
          <div v-if="categoryData.recentItems.length" class="record-list">
            <button
              v-for="item in categoryData.recentItems"
              :key="item.id"
              type="button"
              class="record-row"
              :title="`打开 ${item.date} 的当天记录`"
              @click="openDay(item.date)"
            >
              <span class="record-date">{{ item.date.slice(5) }}</span>
              <span class="record-main">{{ recordTitle(item) }}</span>
              <span class="record-meta">{{ recordMeta(item) }}</span>
            </button>
          </div>
          <a-empty v-else :description="`这一年还没有${categoryName}记录`" />
        </section>
      </div>
    </a-spin>
  </div>
</template>

<script setup>
import dayjs from 'dayjs'
import { computed, onActivated, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { useStore } from 'vuex'

import { statsApi } from '@/api/api'
import BaseChart from '@/components/BaseChart.vue'
import Heatmap from '@/components/Heatmap.vue'
import RefreshButton from '@/components/RefreshButton.vue'
import { useAutoRefresh } from '@/utils'

defineOptions({ name: 'Stats' })

const CATEGORY_OPTIONS = [
  { value: 'OVERVIEW', label: '记录总览', hint: '查看记录天数、照片、情绪与标签' },
  { value: 'OVERTIME', label: '加班', hint: '查看加班天数、月度分布与调休余额' },
  { value: 'COMP_LEAVE', label: '调休', hint: '查看调休天数、月度分布与调休余额' },
  { value: 'MEDIA', label: '影视', hint: '查看看过的影视作品、类型、评分与影评' },
]

const CATEGORY_META = {
  OVERTIME: { name: '加班', unit: '天', media: false },
  COMP_LEAVE: { name: '调休', unit: '天', media: false },
  MEDIA: { name: '影视', unit: '部', media: true },
}

const MEDIA_LABELS = {
  MOVIE: '电影',
  TV: '剧集',
  ANIME: '动画',
  DOCUMENTARY: '纪录片',
}

const router = useRouter()
const store = useStore()
const nowYear = dayjs().year()
const year = ref(nowYear)
const activeCategory = ref('OVERVIEW')
const loading = ref(false)
const renderedVersion = ref(-1)
const overview = ref({
  totals: { days: 0, photos: 0, currentStreak: 0, longestStreak: 0 },
  months: [],
  days: [],
  topTags: [],
  moods: [],
  recentDays: [],
})
const categoryData = ref({
  category: '',
  unit: 'd',
  totals: { days: 0, items: 0, amount: 0, compLeaveBalance: null },
  months: [],
  breakdown: [],
  days: [],
  recent: [],
  recentItems: [],
  topTitles: [],
  ratings: [],
})

const yearOptions = Array.from({ length: 8 }, (_, index) => {
  const value = nowYear - index
  return { label: `${value} 年`, value }
})

const PALETTE = ['#2090ff', '#7e57ff', '#46b37c', '#f5a524', '#e5484d', '#00b8d9', '#ff8fa3', '#8f9aab']

function cssVar(name, fallback) {
  const value = getComputedStyle(document.documentElement).getPropertyValue(name).trim()
  return value || fallback
}

const themeTick = computed(() => (store.state.app.dark ? 'dark' : 'light'))

const axisStyle = computed(() => {
  themeTick.value
  return {
    text: cssVar('--app-text-2', '#8b93a3'),
    line: cssVar('--app-border', '#e3e7ef'),
    split: cssVar('--app-border', '#e3e7ef'),
    surface: cssVar('--app-bg-container', '#ffffff'),
  }
})

const categoryMeta = computed(() => CATEGORY_META[activeCategory.value] || {})
const categoryName = computed(() => categoryMeta.value.name || '')
const categoryUnit = computed(() => categoryMeta.value.unit || '天')
const isMedia = computed(() => Boolean(categoryMeta.value.media))
const showBalance = computed(() =>
  ['OVERTIME', 'COMP_LEAVE'].includes(activeCategory.value),
)
const activeCategoryHint = computed(
  () => CATEGORY_OPTIONS.find((item) => item.value === activeCategory.value)?.hint || '',
)

function formatDays(value) {
  const number = Number(value || 0)
  return Number.isInteger(number) ? String(number) : number.toFixed(1)
}

const monthRows = computed(() =>
  (overview.value.months || []).map((item) => ({
    key: item.month,
    month: `${item.month} 月`,
    days: item.days,
    daysInMonth: item.daysInMonth,
    rate: `${Math.round((item.rate || 0) * 100)}%`,
  })),
)

const monthColumns = [
  { title: '月份', dataIndex: 'month', key: 'month', width: 90 },
  { title: '记录天数', dataIndex: 'days', key: 'days', width: 100 },
  { title: '自然天数', dataIndex: 'daysInMonth', key: 'daysInMonth', width: 100 },
  { title: '签到率', dataIndex: 'rate', key: 'rate', width: 90 },
]

const monthOption = computed(() => {
  const style = axisStyle.value
  const months = overview.value.months || []
  return {
    grid: { left: 44, right: 16, top: 36, bottom: 32 },
    tooltip: {
      trigger: 'axis',
      formatter: (params) => {
        const item = months[params[0]?.dataIndex ?? 0]
        if (!item) return ''
        return `${item.month} 月<br/>记录 ${item.days} 天 / ${item.daysInMonth} 天<br/>签到率 ${Math.round(item.rate * 100)}%`
      },
    },
    xAxis: {
      type: 'category',
      data: months.map((item) => `${item.month}月`),
      axisLine: { lineStyle: { color: style.line } },
      axisLabel: { color: style.text, fontSize: 11 },
      axisTick: { show: false },
    },
    yAxis: {
      type: 'value',
      min: 0,
      max: 100,
      interval: 25,
      axisLabel: { color: style.text, fontSize: 11, formatter: '{value}%' },
      splitLine: { lineStyle: { color: style.split, type: 'dashed' } },
    },
    series: [
      {
        type: 'bar',
        barMaxWidth: 26,
        data: months.map((item) => Math.round((item.rate || 0) * 1000) / 10),
        itemStyle: {
          borderRadius: [6, 6, 0, 0],
          color: {
            type: 'linear',
            x: 0,
            y: 0,
            x2: 0,
            y2: 1,
            colorStops: [
              { offset: 0, color: PALETTE[0] },
              { offset: 1, color: PALETTE[1] },
            ],
          },
        },
        label: {
          show: true,
          position: 'top',
          color: style.text,
          fontSize: 10,
          formatter: (params) => {
            const item = months[params.dataIndex]
            return item ? `${item.days} 天 · ${Math.round(item.rate * 100)}%` : ''
          },
        },
      },
    ],
  }
})

const moodOption = computed(() => {
  const style = axisStyle.value
  const moods = overview.value.moods || []
  return {
    color: PALETTE,
    tooltip: { trigger: 'item', formatter: '{b}<br/>{c} 天（{d}%）' },
    legend: { bottom: 0, textStyle: { color: style.text, fontSize: 11 }, type: 'scroll' },
    series: [
      {
        type: 'pie',
        radius: ['42%', '68%'],
        center: ['50%', '44%'],
        avoidLabelOverlap: true,
        itemStyle: { borderColor: style.surface, borderWidth: 2 },
        label: { color: style.text, fontSize: 11, formatter: '{b} {c} 天' },
        data: moods.map((item) => ({ name: item.name, value: item.count })),
      },
    ],
  }
})

const tagOption = computed(() => {
  const style = axisStyle.value
  const tags = [...(overview.value.topTags || [])].reverse()
  return {
    grid: { left: 82, right: 40, top: 12, bottom: 24 },
    tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' } },
    xAxis: {
      type: 'value',
      axisLabel: { color: style.text, fontSize: 11 },
      splitLine: { lineStyle: { color: style.split, type: 'dashed' } },
    },
    yAxis: {
      type: 'category',
      data: tags.map((item) => item.name),
      axisLine: { lineStyle: { color: style.line } },
      axisLabel: { color: style.text, fontSize: 11 },
      axisTick: { show: false },
    },
    series: [
      {
        type: 'bar',
        barMaxWidth: 14,
        data: tags.map((item) => item.count),
        itemStyle: { borderRadius: [0, 6, 6, 0], color: PALETTE[0] },
        label: {
          show: true,
          position: 'right',
          color: style.text,
          fontSize: 11,
          formatter: '{c}',
        },
      },
    ],
  }
})

const recentOption = computed(() => {
  const style = axisStyle.value
  const days = overview.value.recentDays || []
  return {
    grid: { left: 56, right: 16, top: 24, bottom: 32 },
    tooltip: {
      trigger: 'axis',
      formatter: (params) => {
        const index = params[0]?.dataIndex ?? 0
        const item = days[index]
        if (!item) return ''
        return `${item.date}<br/>${item.recorded ? '已记录' : '未记录'}`
      },
    },
    xAxis: {
      type: 'category',
      data: days.map((item) => item.date.slice(5)),
      axisLine: { lineStyle: { color: style.line } },
      axisLabel: { color: style.text, fontSize: 10, interval: 4 },
      axisTick: { show: false },
    },
    yAxis: {
      type: 'value',
      min: 0,
      max: 1,
      interval: 1,
      axisLabel: {
        color: style.text,
        fontSize: 11,
        formatter: (value) => (value === 1 ? '记录' : '未记'),
      },
      splitLine: { lineStyle: { color: style.split, type: 'dashed' } },
    },
    series: [
      {
        type: 'line',
        smooth: false,
        symbolSize: 6,
        data: days.map((item) => (item.recorded ? 1 : 0)),
        lineStyle: { width: 2, color: PALETTE[0] },
        itemStyle: { color: PALETTE[0] },
        areaStyle: { color: 'rgba(32, 144, 255, 0.12)' },
        label: {
          show: true,
          color: style.text,
          fontSize: 10,
          formatter: (params) => (params.value === 1 ? '✓' : ''),
        },
      },
    ],
  }
})

const ratedCount = computed(() =>
  (categoryData.value.ratings || []).reduce((sum, item) => sum + item.count, 0),
)

const averageRating = computed(() => {
  const rows = categoryData.value.ratings || []
  const count = rows.reduce((sum, item) => sum + item.count, 0)
  if (!count) return null
  const total = rows.reduce((sum, item) => sum + item.score * item.count, 0)
  return Math.round((total / count) * 10) / 10
})

const categoryMetricCards = computed(() => {
  const totals = categoryData.value.totals || {}
  if (isMedia.value) {
    return [
      { label: '作品数', value: `${totals.amount || 0} 部` },
      { label: '涉及天数', value: `${totals.days || 0} 天` },
      { label: '评分作品', value: `${ratedCount.value} 部` },
      { label: '平均评分', value: averageRating.value === null ? '—' : `${averageRating.value} 星` },
    ]
  }
  return [
    { label: `${categoryName.value}天数`, value: `${formatDays(totals.amount)} 天` },
    { label: '记录条目', value: `${totals.items || 0} 条` },
    { label: '涉及天数', value: `${totals.days || 0} 天` },
    {
      label: '调休余额（参考）',
      value: `${formatDays(totals.compLeaveBalance)} 天`,
      hint: '全量已录入数据',
    },
  ]
})

const categoryMonthRows = computed(() =>
  (categoryData.value.months || []).map((item) => ({
    key: item.month,
    month: `${item.month} 月`,
    amount: isMedia.value ? item.count : formatDays(item.amount),
    days: item.days,
  })),
)

const categoryMonthColumns = computed(() => [
  { title: '月份', dataIndex: 'month', key: 'month', width: 90 },
  {
    title: isMedia.value ? '作品数' : '天数合计',
    dataIndex: 'amount',
    key: 'amount',
    width: 110,
  },
  { title: '有记录天数', dataIndex: 'days', key: 'days', width: 120 },
])

const categoryMonthOption = computed(() => {
  const style = axisStyle.value
  const months = categoryData.value.months || []
  const unit = categoryUnit.value
  return {
    grid: { left: 44, right: 16, top: 36, bottom: 32 },
    tooltip: {
      trigger: 'axis',
      formatter: (params) => {
        const item = months[params[0]?.dataIndex ?? 0]
        if (!item) return ''
        const value = isMedia.value ? item.count : formatDays(item.amount)
        return `${item.month} 月<br/>${value} ${unit}<br/>有记录 ${item.days} 天`
      },
    },
    xAxis: {
      type: 'category',
      data: months.map((item) => `${item.month}月`),
      axisLine: { lineStyle: { color: style.line } },
      axisLabel: { color: style.text, fontSize: 11 },
      axisTick: { show: false },
    },
    yAxis: {
      type: 'value',
      min: 0,
      axisLabel: { color: style.text, fontSize: 11 },
      splitLine: { lineStyle: { color: style.split, type: 'dashed' } },
    },
    series: [
      {
        type: 'bar',
        barMaxWidth: 26,
        data: months.map((item) => (isMedia.value ? item.count : item.amount)),
        itemStyle: { borderRadius: [6, 6, 0, 0], color: PALETTE[0] },
        label: {
          show: true,
          position: 'top',
          color: style.text,
          fontSize: 10,
          formatter: (params) => (Number(params.value) ? `${params.value} ${unit}` : ''),
        },
      },
    ],
  }
})

const categoryRecentOption = computed(() => {
  const style = axisStyle.value
  const days = categoryData.value.recent || []
  return {
    grid: { left: 44, right: 16, top: 20, bottom: 32 },
    tooltip: {
      trigger: 'axis',
      formatter: (params) => {
        const item = days[params[0]?.dataIndex ?? 0]
        if (!item) return ''
        return `${item.date}<br/>${formatDays(item.amount)} ${categoryUnit.value} · ${item.count} 条`
      },
    },
    xAxis: {
      type: 'category',
      data: days.map((item) => item.date.slice(5)),
      axisLine: { lineStyle: { color: style.line } },
      axisLabel: { color: style.text, fontSize: 10, interval: 4 },
      axisTick: { show: false },
    },
    yAxis: {
      type: 'value',
      min: 0,
      axisLabel: { color: style.text, fontSize: 11 },
      splitLine: { lineStyle: { color: style.split, type: 'dashed' } },
    },
    series: [
      {
        type: 'line',
        smooth: false,
        symbolSize: 6,
        data: days.map((item) => item.amount),
        lineStyle: { width: 2, color: PALETTE[0] },
        itemStyle: { color: PALETTE[0] },
        areaStyle: { color: 'rgba(32, 144, 255, 0.12)' },
      },
    ],
  }
})

const mediaTypeOption = computed(() => {
  const style = axisStyle.value
  return {
    color: PALETTE,
    tooltip: { trigger: 'item', formatter: '{b}<br/>{c} 部（{d}%）' },
    legend: { bottom: 0, textStyle: { color: style.text, fontSize: 11 }, type: 'scroll' },
    series: [
      {
        type: 'pie',
        radius: ['42%', '68%'],
        center: ['50%', '44%'],
        itemStyle: { borderColor: style.surface, borderWidth: 2 },
        label: { color: style.text, fontSize: 11, formatter: '{b} {c} 部' },
        data: (categoryData.value.breakdown || []).map((item) => ({
          name: item.name,
          value: item.count,
        })),
      },
    ],
  }
})

const mediaRatingOption = computed(() => {
  const style = axisStyle.value
  const ratings = categoryData.value.ratings || []
  return {
    grid: { left: 36, right: 16, top: 28, bottom: 28 },
    tooltip: { trigger: 'axis', formatter: '{b} 星<br/>{c} 部' },
    xAxis: {
      type: 'category',
      data: ratings.map((item) => `${item.score} 星`),
      axisLine: { lineStyle: { color: style.line } },
      axisLabel: { color: style.text, fontSize: 11 },
      axisTick: { show: false },
    },
    yAxis: {
      type: 'value',
      min: 0,
      axisLabel: { color: style.text, fontSize: 11 },
      splitLine: { lineStyle: { color: style.split, type: 'dashed' } },
    },
    series: [
      {
        type: 'bar',
        barMaxWidth: 36,
        data: ratings.map((item) => item.count),
        itemStyle: { borderRadius: [6, 6, 0, 0], color: PALETTE[2] },
        label: { show: true, position: 'top', color: style.text, fontSize: 11 },
      },
    ],
  }
})

function openDay(date) {
  router.push({ path: '/Main/Today', query: { date } })
}

function onMonthClick(params) {
  const month = Number(params?.dataIndex) + 1
  if (!month) return
  const value = `${year.value}-${String(month).padStart(2, '0')}`
  router.push({ path: '/Main/Timeline', query: { month: value } })
}

function recordTitle(item) {
  if (item.category === 'MEDIA') return item.title || '未命名影视'
  if (item.category === 'COMP_LEAVE') return item.title || '调休'
  return item.note || '加班'
}

function recordMeta(item) {
  if (item.category === 'MEDIA') {
    const type = MEDIA_LABELS[item.subType] || '影视'
    return item.rating ? `${type} · ${item.rating} 星` : type
  }
  return `${formatDays(item.amount)} 天`
}

async function load({ silent = false } = {}) {
  if (!silent) loading.value = true
  try {
    if (activeCategory.value === 'OVERVIEW') {
      overview.value = await statsApi.overview(year.value)
    } else {
      categoryData.value = await statsApi.category({
        year: year.value,
        category: activeCategory.value,
      })
    }
    renderedVersion.value = store.state.app.dataVersion.stats
  } finally {
    if (!silent) loading.value = false
  }
}

const { lastUpdated, refreshing, run } = useAutoRefresh(load)

onMounted(() => run(false))

onActivated(() => {
  if (renderedVersion.value !== store.state.app.dataVersion.stats) run(true)
})
</script>

<style scoped lang="less">
.stats-page {
  display: flex;
  flex-direction: column;
  gap: var(--space-7);
}

.head-actions {
  display: flex;
  align-items: center;
  gap: var(--space-2);
}

.category-bar {
  display: flex;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
  padding: 12px 16px;
}

.category-switch {
  overflow-x: auto;
  max-width: 100%;
}

.category-tip {
  font-size: 12px;
}

.metric-grid {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  gap: 16px;
}

.metric {
  display: flex;
  flex-direction: column;
  gap: 6px;

  span {
    font-size: 12px;
    color: var(--app-text-3);
  }

  strong {
    font-size: 24px;
    color: var(--app-text-1);
  }
}

.metric-hint {
  font-style: normal;
  font-size: 11px;
  color: var(--app-text-3);
}

.balance-card {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  flex-wrap: wrap;
}

.balance-tip {
  margin: 6px 0 0;
  font-size: 12px;
  line-height: 1.7;
}

.balance-value {
  font-size: 28px;
  font-weight: 600;
  color: var(--app-primary);

  &.negative {
    color: var(--app-danger);
  }
}

.section-head {
  margin-bottom: 14px;
}

.month-table {
  margin-top: var(--space-3);
}

.chart-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 20px;
}

.record-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.record-row {
  display: flex;
  align-items: center;
  gap: 10px;
  width: 100%;
  padding: 9px 12px;
  border: 1px solid var(--app-border);
  border-radius: 10px;
  background: var(--app-bg-elevated);
  color: var(--app-text-1);
  text-align: left;
  cursor: pointer;

  &:hover {
    border-color: var(--app-primary);
  }
}

.record-date {
  flex: none;
  font-size: 12px;
  color: var(--app-text-3);
  font-variant-numeric: tabular-nums;
}

.record-main {
  min-width: 0;
  flex: 1;
  font-size: 13px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.record-meta {
  flex: none;
  font-size: 12px;
  color: var(--app-primary);
}

@media (max-width: 768px) {
  .category-bar {
    align-items: flex-start;
    flex-direction: column;
  }

  .category-switch {
    width: 100%;
  }

  .metric-grid {
    grid-template-columns: repeat(2, 1fr);
  }

  .chart-grid {
    grid-template-columns: 1fr;
  }

  .record-row {
    align-items: flex-start;
    flex-wrap: wrap;
  }

  .record-main {
    flex-basis: calc(100% - 60px);
    white-space: normal;
  }

  .record-meta {
    margin-left: auto;
  }
}
</style>
