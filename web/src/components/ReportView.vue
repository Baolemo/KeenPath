<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import * as api from '../api'
import type { ReportData, Term } from '../api'

const props = defineProps<{
  /** 当前册别（成绩单口径） */
  term: Term
  /** 当前册的年级（过滤分学科正确率与最近练习） */
  grade: number
  /** 册别简称（如「七上」），用于标题 */
  volumeLabel: string
}>()

const emit = defineEmits<{
  (e: 'back'): void
  (e: 'start'): void
}>()

const data = ref<ReportData | null>(null)
const loading = ref(false)
const loadError = ref('')
let loadSeq = 0

async function load() {
  const seq = ++loadSeq
  loading.value = true
  loadError.value = ''
  try {
    const r = await api.getReport(props.term)
    if (seq !== loadSeq) return
    data.value = r
  } catch (e) {
    if (seq === loadSeq) loadError.value = (e as Error).message || '成绩单加载失败'
  } finally {
    if (seq === loadSeq) loading.value = false
  }
}

onMounted(load)
watch(() => props.term, load)

const accuracyPct = computed(() => {
  const a = data.value?.totals.accuracy ?? 0
  return a ? Math.round(a * 100) + '%' : '—'
})
const subjects = computed(() => (data.value?.subjects ?? []).filter((s) => s.grade === props.grade))
const sessions = computed(() => (data.value?.recentSessions ?? []).filter((s) => s.grade === props.grade))
const hasRecords = computed(() => (data.value?.totals.attempts ?? 0) > 0)

function pctOf(s: { attemptsCount: number; correctCount: number }): number {
  return s.attemptsCount ? Math.round((s.correctCount / s.attemptsCount) * 100) : 0
}

function fmtTime(iso: string | null): string {
  if (!iso) return '—'
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return iso.slice(0, 10)
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${d.getMonth() + 1}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`
}

const statusText: Record<string, string> = { completed: '已完成', abandoned: '中途退出' }
</script>

<template>
  <div class="report">
    <header class="rp-top">
      <button class="rp-back" type="button" @click="emit('back')">← 返回</button>
      <span class="rp-vol">{{ volumeLabel }} · 成绩单</span>
    </header>

    <section v-if="loading && !data" class="loading"><span class="spinner"></span>正在生成成绩单…</section>

    <section v-else-if="loadError" class="state">
      <div class="ico warm" aria-hidden="true">!</div>
      <h3>成绩单加载失败</h3>
      <p>{{ loadError }}</p>
      <div class="actions"><button class="btn-secondary" type="button" @click="load">重试</button></div>
    </section>

    <template v-else-if="data">
      <section v-if="!hasRecords" class="state">
        <div class="ico" aria-hidden="true">
          <svg width="28" height="28" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M4 5.5h16v14H4z" /><path d="M8 9.5h8M8 13h5" /></svg>
        </div>
        <h3>本册还没有练习记录</h3>
        <p>去练一组试试，完成后这里会生成学科正确率与最近练习。</p>
        <div class="actions"><button class="btn-primary" type="button" @click="emit('start')">去练一组 →</button></div>
      </section>

      <template v-else>
        <div class="rp-cards">
          <div class="rp-card"><small>已练题数</small><b>{{ data.totals.attempts }}</b></div>
          <div class="rp-card"><small>正确率</small><b class="ok">{{ accuracyPct }}</b></div>
          <div class="rp-card"><small>学习天数</small><b>{{ data.studyDays }}<small class="unit"> 天</small></b></div>
        </div>

        <div class="sec-head">
          <h2>分学科正确率</h2>
          <span>{{ subjects.length }} 科有练习记录</span>
        </div>
        <section v-if="!subjects.length" class="rp-empty">本册还没有分学科记录</section>
        <ul v-else class="rp-subjects">
          <li v-for="s in subjects" :key="s.grade + s.subject" class="rp-subject">
            <div class="rs-top">
              <b>{{ s.subject }}</b>
              <span>已练 {{ s.attemptsCount }} 题 · 答对 {{ s.correctCount }}</span>
            </div>
            <div class="rs-bar" role="img" :aria-label="s.subject + '正确率 ' + pctOf(s) + '%'">
              <i :class="pctOf(s) >= 60 ? 'good' : 'weak'" :style="{ width: pctOf(s) + '%' }"></i>
              <em>{{ pctOf(s) }}%</em>
            </div>
          </li>
        </ul>

        <div class="sec-head">
          <h2>最近 5 次练习</h2>
          <span>{{ sessions.length ? '按时间倒序' : '暂无' }}</span>
        </div>
        <section v-if="!sessions.length" class="rp-empty">本册还没有练习记录</section>
        <ul v-else class="rp-sessions">
          <li v-for="s in sessions" :key="s.sessionId" class="rp-session">
            <div class="rps-main">
              <b>{{ s.subject }}</b>
              <small>{{ fmtTime(s.completedAt || s.startedAt) }} · {{ s.answered }}/{{ s.total }} 题</small>
            </div>
            <span class="rps-acc" :class="{ good: s.accuracy >= 0.6 }">{{ s.answered ? Math.round(s.accuracy * 100) + '%' : '—' }}</span>
            <span class="rps-status" :class="s.status">{{ statusText[s.status] ?? s.status }}</span>
          </li>
        </ul>
      </template>
    </template>
  </div>
</template>

<style scoped>
.report { display: block; padding-top: 2px; }
.rp-top { display: flex; align-items: center; justify-content: space-between; gap: 10px; margin-bottom: 10px; }
.rp-back { min-height: 40px; padding: 0 10px 0 4px; border-radius: 10px; font-size: 14.5px; font-weight: 700; color: var(--green-800); }
.rp-back:hover { background: var(--green-50); }
.rp-vol { font-size: 13px; font-weight: 800; color: #b3660a; background: var(--orange-100); padding: 4px 12px; border-radius: 999px; }

.rp-cards { display: grid; grid-template-columns: repeat(3, 1fr); gap: 9px; }
.rp-card { background: #fff; border: 1px solid var(--line); border-radius: 16px; padding: 12px 10px 11px; text-align: center; }
.rp-card small { display: block; font-size: 11.5px; color: var(--muted); }
.rp-card b { display: block; margin-top: 3px; font-size: 21px; font-weight: 800; color: #142F30; font-variant-numeric: tabular-nums; }
.rp-card b.ok { color: #0a8f74; }
.rp-card b .unit { font-size: 12px; font-weight: 700; color: var(--muted); }

.sec-head { display: flex; align-items: baseline; justify-content: space-between; gap: 10px; margin: 18px 2px 9px; }
.sec-head h2 { font-size: 16px; font-weight: 800; color: #142F30; }
.sec-head span { font-size: 12px; color: var(--muted); font-variant-numeric: tabular-nums; }

.rp-empty { padding: 14px; border-radius: 14px; background: #f4f7f5; color: var(--muted); font-size: 13px; }
.rp-subjects { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 9px; }
.rp-subject { background: #fff; border: 1px solid var(--line); border-radius: 15px; padding: 11px 13px 12px; }
.rs-top { display: flex; align-items: baseline; justify-content: space-between; gap: 8px; }
.rs-top b { font-size: 14.5px; font-weight: 800; color: #142F30; }
.rs-top span { font-size: 11.5px; color: var(--muted); font-variant-numeric: tabular-nums; }
.rs-bar { position: relative; display: flex; align-items: center; height: 8px; margin-top: 9px; border-radius: 99px; background: #e9f0ec; overflow: hidden; }
.rs-bar i { display: block; height: 100%; border-radius: 99px; }
.rs-bar i.good { background: linear-gradient(90deg, #0a8f74, #12a583); }
.rs-bar i.weak { background: linear-gradient(90deg, #f5a623, #ee8614); }
.rs-bar em { position: absolute; right: 0; top: -16px; font-style: normal; font-size: 11.5px; font-weight: 800; color: var(--ink-2); font-variant-numeric: tabular-nums; }

.rp-sessions { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 8px; }
.rp-session { display: flex; align-items: center; gap: 9px; background: #fff; border: 1px solid var(--line); border-radius: 15px; padding: 10px 12px; }
.rps-main { flex: 1; min-width: 0; }
.rps-main b { display: block; font-size: 14px; font-weight: 800; color: #142F30; }
.rps-main small { display: block; margin-top: 1px; font-size: 11.5px; color: var(--muted); font-variant-numeric: tabular-nums; }
.rps-acc { flex: none; font-size: 14.5px; font-weight: 800; color: #b3660a; font-variant-numeric: tabular-nums; }
.rps-acc.good { color: #0a8f74; }
.rps-status { flex: none; font-size: 11.5px; font-weight: 700; padding: 2px 8px; border-radius: 999px; }
.rps-status.completed { background: #e7f8f1; color: #085a45; }
.rps-status.abandoned { background: #eef2f0; color: var(--ink-2); }
</style>
