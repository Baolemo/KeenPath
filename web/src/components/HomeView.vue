<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import type { MetaResponse, Overview, User } from '../api'
import GradeSelect from './GradeSelect.vue'

const props = defineProps<{
  user: User
  meta: MetaResponse | null
  overview: Overview | null
  overviewError: string
  overviewLoading: boolean
  notesTotal: number | null
}>()

const emit = defineEmits<{
  (e: 'start', payload: { grade: number; subject: string; topic: string }): void
  (e: 'open-mistakes'): void
  (e: 'open-favorites'): void
  (e: 'open-notes'): void
  (e: 'retry-overview'): void
  (e: 'refresh-meta'): void
}>()

// 问候语按当前小时切换
const hour = new Date().getHours()
const greeting = hour < 5 ? '晚上好' : hour < 9 ? '早上好' : hour < 12 ? '上午好' : hour < 18 ? '下午好' : '晚上好'
const now = new Date()
const dateText = (now.getMonth() + 1) + ' 月 ' + now.getDate() + ' 日 周' + '日一二三四五六'[now.getDay()]

// 只显示有已上架题目的年级
const grades = computed(() => (props.meta?.grades ?? []).filter((g) => g.subjects.length > 0))
const grade = ref(7)
watch(
  grades,
  (list) => {
    if (list.length && !list.some((g) => g.grade === grade.value)) {
      grade.value = list.some((g) => g.grade === 7) ? 7 : list[0].grade
    }
  },
  { immediate: true },
)
const currentGrade = computed(() => grades.value.find((g) => g.grade === grade.value) ?? null)
// 各年级已练题数（overview 未加载时不提供，下拉菜单只显示学科/题数）
const homeAttempted = computed<((g: number) => number) | undefined>(() => {
  if (!props.overview) return undefined
  const map = new Map<number, number>()
  for (const s of props.overview.subjects) map.set(s.grade, (map.get(s.grade) ?? 0) + s.attempted)
  return (g: number) => map.get(g) ?? 0
})
// 主学科卡 = 题量最多的学科；其余学科保持题库顺序 2 列排列
const primary = computed(() => {
  let best: { subject: string; count: number; topics: { topic: string; count: number }[] } | null = null
  for (const s of currentGrade.value?.subjects ?? []) {
    if (!best || s.count > best.count) best = s
  }
  return best
})
const others = computed(() => (currentGrade.value?.subjects ?? []).filter((s) => s.subject !== primary.value?.subject))
const totalSubjects = computed(() => (props.meta?.grades ?? []).reduce((n, g) => n + g.subjects.length, 0))
const totalQuestions = computed(() => props.meta?.totalPublished ?? 0)

function attemptedOf(g: number, subject: string): number | null {
  if (!props.overview) return null
  return props.overview.subjects.find((s) => s.grade === g && s.subject === subject)?.attempted ?? 0
}
function subText(g: number, subject: string, total: number): string {
  const a = attemptedOf(g, subject)
  if (a === null) return total + ' 题 · 已练 — 题'
  return a > 0 ? total + ' 题 · 已练 ' + a + ' 题' : total + ' 题 · 未开始'
}
function barWidth(g: number, subject: string, total: number): string {
  const a = attemptedOf(g, subject) ?? 0
  const pct = total > 0 ? Math.min(100, Math.round((a / total) * 100)) : 0
  return pct + '%'
}

// 今日学习
const goal = computed(() => props.overview?.today.goal ?? 15)
const streakText = computed(() => {
  const n = props.overview?.streakDays ?? 0
  return n > 0 ? '已连续学习 ' + n + ' 天' : '开始今天的第一练吧'
})
const todayAttempts = computed(() => props.overview?.today.attempts ?? null)
const todayCorrect = computed(() => props.overview?.today.correct ?? 0)
const todayRate = computed(() => {
  const t = props.overview?.today
  if (!t || !t.attempts) return '—'
  return Math.round((t.correct / t.attempts) * 100) + '%'
})
const ringRatio = computed(() => Math.min(1, (props.overview?.today.attempts ?? 0) / goal.value))
const ringPct = computed(() => Math.round(ringRatio.value * 100))
const RING_C = 2 * Math.PI * 27

const last = computed(() => props.overview?.recent[0] ?? null)
const lastText = computed(() =>
  last.value ? '上次：' + last.value.grade + '年级' + last.value.subject + ' · ' + last.value.topic : '还没有练习记录，从第一题开始吧',
)

function continuePractice() {
  const r = last.value
  if (r) {
    emit('start', { grade: r.grade, subject: r.subject, topic: r.topic })
    return
  }
  // 没有历史记录：默认七年级数学
  const g = grades.value.find((x) => x.grade === 7) ?? grades.value[0]
  const s = g?.subjects.find((x) => x.subject === '数学') ?? g?.subjects[0]
  if (g && s) emit('start', { grade: g.grade, subject: s.subject, topic: '' })
}

function pickSubject(subject: string) {
  if (!currentGrade.value) return
  emit('start', { grade: currentGrade.value.grade, subject, topic: '' })
}

const quick = computed(() => [
  {
    key: 'mistakes',
    label: '错题重练',
    sub: (props.overview ? props.overview.mistakeCount : '—') + ' 道待巩固',
    tone: 'ic-red',
    paths: ['M6 4.5A1.5 1.5 0 0 1 7.5 3h9A1.5 1.5 0 0 1 18 4.5V21l-6-3.5L6 21z', 'm10 9 4 4M14 9l-4 4'],
  },
  {
    key: 'favorites',
    label: '我的收藏',
    sub: (props.overview ? props.overview.favoriteCount : '—') + ' 道题目',
    tone: 'ic-orange',
    paths: ['m12 3.5 2.6 5.3 5.9.9-4.3 4.1 1 5.8L12 16.9l-5.2 2.7 1-5.8-4.3-4.1 5.9-.9z'],
  },
  {
    key: 'notes',
    label: '速记本',
    sub: (props.notesTotal === null ? '—' : props.notesTotal) + ' 条速记',
    tone: 'ic-green',
    paths: ['M5 4.5h9a3 3 0 0 1 3 3V21H8a3 3 0 0 1-3-3z', 'M17 7.5h2a2 2 0 0 1 2 2V21', 'M9 9.5h5M9 13h5'],
  },
])

function openQuick(key: string) {
  if (key === 'mistakes') emit('open-mistakes')
  else if (key === 'favorites') emit('open-favorites')
  else emit('open-notes')
}
</script>

<template>
  <div class="home">
    <section v-if="!meta" class="loading"><span class="spinner"></span>正在加载题库…</section>

    <section v-else-if="!grades.length" class="state">
      <div class="ico warm" aria-hidden="true">
        <svg width="28" height="28" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M4 5.5A2.5 2.5 0 0 1 6.5 3H20v15H6.5A2.5 2.5 0 0 0 4 20.5z" /><path d="M4 20.5A2.5 2.5 0 0 1 6.5 18H20v3H6.5A2.5 2.5 0 0 1 4 20.5z" /></svg>
      </div>
      <h3>题库还没有上架的题目</h3>
      <p>管理员在后台审核通过并上架后，这里会自动出现可以练习的题目。</p>
      <div class="actions"><button class="btn-secondary" @click="emit('refresh-meta')">刷新看看</button></div>
    </section>

    <template v-else>
      <!-- 问候栏 -->
      <div class="hello">
        <span class="mark" aria-hidden="true"></span>
        <div class="hello-text">
          <h1>{{ greeting }}，{{ user.username }}</h1>
          <p>今天也要加油呀 · {{ streakText }}</p>
        </div>
        <span class="badge">测试版</span>
      </div>

      <div v-if="overviewError" class="ov-err" role="alert">
        <span>首页数据加载失败：{{ overviewError }}</span>
        <button class="btn-text" :disabled="overviewLoading" @click="emit('retry-overview')">{{ overviewLoading ? '重试中…' : '重试' }}</button>
      </div>

      <!-- 今日学习卡 -->
      <section class="today" aria-label="今日学习">
        <div class="today-top">
          <span>今日目标 · <b>{{ goal }} 题</b></span>
          <span>{{ dateText }}</span>
        </div>
        <div class="today-mid">
          <div>
            <div class="today-num">
              <b>{{ todayAttempts === null ? '—' : todayAttempts }}</b>
              <span>/ {{ goal }} 题</span>
            </div>
            <div class="today-meta">今日正确率 <b>{{ todayRate }}</b> · 答对 {{ todayCorrect }} 题</div>
          </div>
          <div class="ring" role="img" :aria-label="'今日目标完成 ' + (todayAttempts === null ? '—' : ringPct + '%')">
            <svg width="68" height="68" viewBox="0 0 68 68" aria-hidden="true">
              <circle cx="34" cy="34" r="27" fill="none" stroke="rgba(255,255,255,.18)" stroke-width="7" />
              <circle
                cx="34" cy="34" r="27" fill="none" stroke="#ffb04a" stroke-width="7" stroke-linecap="round"
                :stroke-dasharray="(RING_C * ringRatio).toFixed(1) + ' ' + RING_C.toFixed(1)"
              />
            </svg>
            <span>{{ todayAttempts === null ? '—' : ringPct + '%' }}</span>
          </div>
        </div>
        <div class="today-bottom">
          <p>{{ lastText }}</p>
          <button class="btn-light" type="button" @click="continuePractice">
            {{ last ? '继续练习' : '开始练习' }}
            <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M5 12h14M13 6l6 6-6 6" /></svg>
          </button>
        </div>
      </section>

      <!-- 选择学科 -->
      <div class="sec-head">
        <h2>选择学科</h2>
        <span>共 {{ totalSubjects }} 个学科 · {{ totalQuestions }} 题</span>
      </div>
      <GradeSelect :model-value="grade" :grades="grades" :attempted="homeAttempted" @update:model-value="grade = $event" />

      <template v-if="primary">
        <button class="subj-main" type="button" @click="pickSubject(primary.subject)">
          <span class="subj-ico" aria-hidden="true">{{ primary.subject.slice(0, 1) }}</span>
          <span class="body">
            <span class="row">
              <h3>{{ primary.subject }}</h3>
              <span>{{ subText(grade, primary.subject, primary.count) }}</span>
            </span>
            <span class="bar"><i :style="{ width: barWidth(grade, primary.subject, primary.count) }"></i></span>
          </span>
          <span class="chev" aria-hidden="true">›</span>
        </button>
        <div v-if="others.length" class="grid2">
          <button v-for="s in others" :key="s.subject" class="subj" type="button" @click="pickSubject(s.subject)">
            <span class="subj-text">
              <b>{{ s.subject }}</b>
              <small>{{ subText(grade, s.subject, s.count) }}</small>
            </span>
            <span class="chev" aria-hidden="true">›</span>
          </button>
        </div>
      </template>

      <!-- 快捷入口 -->
      <div class="sec-head quick-head"><h2>快捷入口</h2></div>
      <div class="quick">
        <button v-for="q in quick" :key="q.key" class="q" type="button" @click="openQuick(q.key)">
          <span class="ico" :class="q.tone" aria-hidden="true">
            <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path v-for="(d, i) in q.paths" :key="i" :d="d" /></svg>
          </span>
          <b>{{ q.label }}</b>
          <small>{{ q.sub }}</small>
        </button>
      </div>
    </template>
  </div>
</template>

<style scoped>
.home { display: block; }

.hello { display: flex; align-items: center; gap: 10px; padding: 4px 2px 12px; }
.mark {
  position: relative;
  width: 40px;
  height: 40px;
  flex: none;
  border-radius: 50%;
  background: radial-gradient(circle at 34% 30%, #ffc56b, #ff9a1f 72%);
  box-shadow: 0 6px 14px -8px rgba(238, 134, 20, 0.85);
}
.mark::after {
  content: "";
  position: absolute;
  top: -4px;
  right: 3px;
  width: 17px;
  height: 10px;
  border-radius: 100% 0 100% 0;
  background: linear-gradient(135deg, #2aa06c, #167a52);
  transform: rotate(12deg);
}
.hello-text { flex: 1; min-width: 0; }
.hello h1 { font-size: 16.5px; font-weight: 800; line-height: 1.35; overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
.hello p { font-size: 12px; color: var(--muted); margin-top: 1px; }
.badge { flex: none; font-size: 12px; font-weight: 700; color: #9a5a08; background: var(--orange-100); padding: 4px 10px; border-radius: 999px; }

.ov-err { display: flex; align-items: center; justify-content: space-between; gap: 8px; margin-bottom: 10px; padding: 6px 6px 6px 12px; border-radius: 14px; background: var(--red-50); color: #8f2f1c; font-size: 12.5px; line-height: 1.5; }
.ov-err .btn-text { flex: none; color: #8f2f1c; text-decoration: underline; }

.today {
  position: relative;
  border-radius: 22px;
  padding: 16px 16px 14px;
  color: #fff;
  overflow: hidden;
  background: linear-gradient(135deg, #0c8468 0%, #07604f 62%, #064b3f 100%);
  box-shadow: 0 16px 30px -18px rgba(6, 90, 73, 0.75);
}
.today::before { content: ""; position: absolute; right: -40px; top: -56px; width: 170px; height: 170px; border-radius: 50%; background: rgba(255, 255, 255, 0.07); }
.today::after { content: ""; position: absolute; right: 36px; bottom: -70px; width: 120px; height: 120px; border-radius: 50%; background: rgba(255, 157, 46, 0.16); }
.today-top { position: relative; z-index: 1; display: flex; align-items: center; justify-content: space-between; font-size: 12.5px; color: rgba(255, 255, 255, 0.82); }
.today-top b { font-weight: 700; color: #fff; letter-spacing: 0.3px; }
.today-mid { display: flex; align-items: center; justify-content: space-between; margin-top: 8px; position: relative; z-index: 1; }
.today-num { display: flex; align-items: baseline; gap: 6px; }
.today-num b { font-size: 36px; font-weight: 800; line-height: 1.1; font-variant-numeric: tabular-nums; letter-spacing: -0.5px; }
.today-num span { font-size: 13px; color: rgba(255, 255, 255, 0.78); }
.today-meta { margin-top: 5px; font-size: 12px; color: rgba(255, 255, 255, 0.8); font-variant-numeric: tabular-nums; }
.today-meta b { color: #ffd08a; font-weight: 700; }
.ring { position: relative; width: 68px; height: 68px; flex: none; }
.ring svg { display: block; transform: rotate(-90deg); }
.ring span { position: absolute; inset: 0; display: grid; place-items: center; font-size: 13px; font-weight: 800; color: #ffd08a; font-variant-numeric: tabular-nums; }
.today-bottom { position: relative; z-index: 1; display: flex; align-items: center; justify-content: space-between; gap: 8px; margin-top: 12px; padding-top: 11px; border-top: 1px solid rgba(255, 255, 255, 0.14); }
.today-bottom p { min-width: 0; font-size: 12px; color: rgba(255, 255, 255, 0.82); line-height: 1.45; overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
.btn-light { flex: none; height: 34px; padding: 0 15px; border-radius: 999px; background: #fff; color: var(--green-800); font-size: 13.5px; font-weight: 800; display: inline-flex; align-items: center; gap: 4px; box-shadow: 0 8px 16px -10px rgba(0, 0, 0, 0.4); }
.btn-light:active { transform: scale(0.97); }

.sec-head { display: flex; align-items: baseline; justify-content: space-between; gap: 10px; margin: 16px 2px 9px; }
.sec-head h2 { font-size: 16px; font-weight: 800; }
.sec-head span { font-size: 12px; color: var(--muted); font-variant-numeric: tabular-nums; }
.quick-head { margin-top: 14px; }

.subj-main { display: flex; align-items: center; gap: 12px; width: 100%; margin-top: 10px; background: #fff; border: 1px solid var(--line); border-radius: 18px; padding: 12px 13px; text-align: left; box-shadow: 0 10px 24px -20px rgba(18, 51, 44, 0.35); transition: transform 0.12s, border-color 0.16s; }
.subj-main:active { transform: scale(0.985); }
.subj-ico { width: 46px; height: 46px; border-radius: 14px; flex: none; display: grid; place-items: center; font-size: 19px; font-weight: 800; color: #fff; background: linear-gradient(135deg, #ffb04a, #ee8614); box-shadow: 0 8px 16px -10px rgba(238, 134, 20, 0.9); }
.subj-main .body { flex: 1; min-width: 0; display: block; }
.subj-main .row { display: flex; align-items: baseline; justify-content: space-between; gap: 8px; }
.subj-main h3 { font-size: 15.5px; font-weight: 800; color: var(--ink); }
.subj-main .row span { flex: none; font-size: 12px; color: var(--muted); font-variant-numeric: tabular-nums; }
.bar { display: block; height: 5px; border-radius: 99px; background: #e9f0ec; margin-top: 7px; overflow: hidden; }
.bar i { display: block; height: 100%; border-radius: 99px; background: linear-gradient(90deg, #0a8f74, #38b894); transition: width 0.3s ease; }
.chev { color: #9db0aa; font-size: 18px; flex: none; line-height: 1; }

.grid2 { display: grid; grid-template-columns: 1fr 1fr; gap: 9px; margin-top: 9px; }
.subj { display: flex; align-items: center; justify-content: space-between; gap: 6px; width: 100%; background: #fff; border: 1px solid var(--line); border-radius: 15px; padding: 10px 12px; min-height: 54px; text-align: left; transition: transform 0.12s, border-color 0.16s; }
.subj:active { transform: scale(0.98); }
.subj-text { min-width: 0; }
.subj b { display: block; font-size: 14px; font-weight: 700; line-height: 1.3; color: var(--ink); overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
.subj small { display: block; font-size: 11.5px; color: var(--muted); margin-top: 1px; font-variant-numeric: tabular-nums; }

.quick { display: grid; grid-template-columns: repeat(3, 1fr); gap: 9px; }
.q { background: #fff; border: 1px solid var(--line); border-radius: 16px; padding: 11px 8px 10px; text-align: center; transition: transform 0.12s, border-color 0.16s; }
.q:active { transform: scale(0.97); }
.q .ico { width: 34px; height: 34px; border-radius: 11px; margin: 0 auto 6px; display: grid; place-items: center; }
.q b { display: block; font-size: 12.5px; font-weight: 700; color: var(--ink); }
.q small { display: block; font-size: 11px; color: var(--muted); margin-top: 1px; font-variant-numeric: tabular-nums; }
.ic-red { background: var(--red-50); color: var(--red-600); }
.ic-orange { background: var(--orange-100); color: #c66f0b; }
.ic-green { background: var(--green-50); color: var(--green-700); }
</style>
