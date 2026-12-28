<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import * as api from '../api'
import type { MetaResponse, Overview, PublicQuestion, Stats } from '../api'
import QuizSession from './QuizSession.vue'
import GradeSelect from './GradeSelect.vue'

type SizeKey = '10' | '20' | 'all'

interface PracticeSession {
  questions: PublicQuestion[]
  label: string
  orderLabel: string
}

interface PracticePreset {
  grade: number
  subject: string
  topic: string
  nonce: number
}

const props = defineProps<{
  meta: MetaResponse | null
  favoriteIds: string[]
  stats: Stats | null
  overview: Overview | null
  /** 首页/复习入口传入的预选（nonce 变化即重新应用） */
  preset: PracticePreset | null
}>()

const emit = defineEmits<{
  (e: 'toggle-favorite', q: PublicQuestion): void
  (e: 'refresh'): void
  (e: 'activity'): void
}>()

const gradeLabels: Record<number, string> = { 7: '七', 8: '八', 9: '九' }

// ---------- 配置项
const grade = ref(7)
const subject = ref('数学')
const selectedTopics = ref<string[]>([])
const sizeChoice = ref<SizeKey>('10')
const order = ref<'random' | 'order'>('random')

// ---------- 题目池（一次取该年级+学科全部已上架题目，前端按知识点过滤）
const allQuestions = ref<PublicQuestion[]>([])
const loading = ref(false)
const loadError = ref('')
let loadSeq = 0
let loadedKey = ''
let pendingTopic = ''
let sizeAuto = false
let loadedSig = ''

const session = ref<PracticeSession | null>(null)

const grades = computed(() => (props.meta?.grades ?? []).filter((g) => g.subjects.length > 0))
const currentGrade = computed(() => grades.value.find((g) => g.grade === grade.value) ?? null)
// 各年级已练题数（overview 未加载时不提供，下拉菜单只显示学科/题数）
const attemptedByGrade = computed<((g: number) => number) | undefined>(() => {
  if (!props.overview) return undefined
  const map = new Map<number, number>()
  for (const s of props.overview.subjects) map.set(s.grade, (map.get(s.grade) ?? 0) + s.attempted)
  return (g: number) => map.get(g) ?? 0
})
const subjects = computed(() => currentGrade.value?.subjects ?? [])
const currentSubject = computed(() => subjects.value.find((s) => s.subject === subject.value) ?? null)

const topicOptions = computed(() => {
  const map = new Map<string, number>()
  for (const q of allQuestions.value) map.set(q.topic, (map.get(q.topic) || 0) + 1)
  return [...map.entries()]
    .map(([topic, count]) => ({ topic, count }))
    .sort((a, b) => b.count - a.count || (a.topic < b.topic ? -1 : a.topic > b.topic ? 1 : 0))
})

const allCount = computed(() => allQuestions.value.length)
const filtered = computed(() =>
  selectedTopics.value.length ? allQuestions.value.filter((q) => selectedTopics.value.includes(q.topic)) : allQuestions.value,
)
const availableCount = computed(() => filtered.value.length)
const selectedCount = computed(() => (selectedTopics.value.length || (allQuestions.value.length ? 1 : 0)))

// 题量选项：10 题 / 20 题 / 全部 N；可用题目不足时只保留合法选项并自动收敛
const sizeOptions = computed<{ key: SizeKey; label: string }[]>(() => {
  const n = availableCount.value
  const out: { key: SizeKey; label: string }[] = []
  if (n > 10) out.push({ key: '10', label: '10 题' })
  if (n > 20) out.push({ key: '20', label: '20 题' })
  out.push({ key: 'all', label: '全部 ' + n })
  return out
})
watch(
  sizeOptions,
  (opts) => {
    if (!opts.length) return
    if (!opts.some((o) => o.key === sizeChoice.value)) {
      sizeChoice.value = opts.some((o) => o.key === '10') ? '10' : 'all'
      sizeAuto = true
    } else if (sizeAuto && opts.some((o) => o.key === '10')) {
      sizeChoice.value = '10'
      sizeAuto = false
    }
  },
  { immediate: true },
)
function pickSize(k: SizeKey) {
  sizeChoice.value = k
  sizeAuto = false
}

const queueSize = computed(() => {
  const n = availableCount.value
  if (sizeChoice.value === 'all') return n
  return Math.min(Number(sizeChoice.value), n)
})
const minutes = computed(() => Math.max(1, queueSize.value))
const topicText = computed(() => (selectedTopics.value.length ? selectedTopics.value.join('、') : '全部知识点'))
const canStart = computed(() => !loading.value && !loadError.value && availableCount.value > 0)

// 今日进度提示
const tip = computed(() => {
  const t = props.overview?.today
  if (!t) return { lead: '建议每天完成 15 题', body: '：每天练一组，进步看得见；完成情况会自动记录在首页。' }
  if (t.attempts >= t.goal) {
    return { lead: '今日目标已完成 ' + t.attempts + ' / ' + t.goal + ' 题', body: '：太棒了，今天的目标已经达成，可以再练几题巩固，或去首页看看错题和收藏。' }
  }
  const left = t.goal - t.attempts
  return { lead: '今日进度 ' + t.attempts + ' / ' + t.goal + ' 题', body: '：再练 ' + left + ' 题就完成今天的目标啦，完成后首页会自动更新连续学习天数。' }
})

// ---------- 选择与加载
function normalizeSelection() {
  const list = grades.value
  if (!list.length) return
  if (!list.some((g) => g.grade === grade.value)) {
    grade.value = list.some((g) => g.grade === 7) ? 7 : list[0].grade
  }
  const g = list.find((x) => x.grade === grade.value)
  if (g && !g.subjects.some((s) => s.subject === subject.value)) {
    subject.value = (g.subjects.find((s) => s.subject === '数学') ?? g.subjects[0]).subject
  }
}

function finishPendingTopic() {
  const t = pendingTopic
  pendingTopic = ''
  if (t && allQuestions.value.some((q) => q.topic === t)) selectedTopics.value = [t]
}

async function load() {
  const seq = ++loadSeq
  const sub = currentSubject.value
  if (!sub) {
    allQuestions.value = []
    loadedKey = ''
    loading.value = false
    loadError.value = ''
    return
  }
  loading.value = true
  loadError.value = ''
  try {
    // topic 传空：一次取该年级+学科全部已上架题目，切换知识点不重新请求
    const res = await api.getQuestions(grade.value, subject.value, '')
    if (seq !== loadSeq) return
    allQuestions.value = res.items
    loadedKey = grade.value + '|' + subject.value
    finishPendingTopic()
  } catch (e) {
    if (seq === loadSeq) {
      allQuestions.value = []
      loadError.value = (e as Error).message || '加载失败'
    }
  } finally {
    if (seq === loadSeq) loading.value = false
  }
}

function setSelection(g: number, s: string, topic: string) {
  const changed = grade.value !== g || subject.value !== s
  grade.value = g
  subject.value = s
  selectedTopics.value = []
  pendingTopic = topic
  if (changed || loadedKey !== g + '|' + s || loadError.value || !allQuestions.value.length) load()
  else finishPendingTopic()
}

function pickGrade(g: number) {
  if (g === grade.value) return
  grade.value = g
  normalizeSelection()
  selectedTopics.value = []
  pendingTopic = ''
  load()
}

function pickSubject(s: string) {
  if (s === subject.value) return
  subject.value = s
  selectedTopics.value = []
  pendingTopic = ''
  load()
}

function toggleTopic(t: string) {
  if (selectedTopics.value.includes(t)) selectedTopics.value = selectedTopics.value.filter((x) => x !== t)
  else selectedTopics.value = [...selectedTopics.value, t]
}
function selectAllTopics() {
  selectedTopics.value = []
}

// 预选（首页「继续练习」/ 学科卡）；题库元数据还没到时先记下，等 meta 到了再应用
let pendingPreset: PracticePreset | null = null

function applyPreset(p: PracticePreset) {
  session.value = null
  let g = p.grade
  let s = p.subject
  const list = grades.value
  if (list.length) {
    const gi = list.find((x) => x.grade === p.grade) ?? list.find((x) => x.grade === 7) ?? list[0]
    g = gi.grade
    s = gi.subjects.some((x) => x.subject === p.subject)
      ? p.subject
      : (gi.subjects.find((x) => x.subject === '数学') ?? gi.subjects[0]).subject
  }
  // 不在知识点列表里的（如已下架）→ 重置为全部
  setSelection(g, s, p.topic || '')
}

watch(
  () => props.preset,
  (p) => {
    if (!p) return
    if (!grades.value.length) {
      pendingPreset = p
      return
    }
    pendingPreset = null
    applyPreset(p)
  },
  { immediate: true },
)

// 题库「可选题范围」变化（如后台上下架）时：保留当前选择并重拉题目；正在答题时不打断
const metaSignature = computed(() => {
  const m = props.meta
  if (!m) return ''
  return m.grades
    .map((g) => g.grade + ':' + g.subjects.map((s) => s.subject + '=' + s.topics.map((t) => t.topic + ':' + t.count).join(',')).join('|'))
    .join(';')
})
watch(
  metaSignature,
  (sig) => {
    if (!sig || sig === loadedSig) return
    const first = loadedSig === ''
    loadedSig = sig
    if (session.value) return
    if (first && pendingPreset) {
      const p = pendingPreset
      pendingPreset = null
      applyPreset(p)
      return
    }
    normalizeSelection()
    if (!first) {
      const names = new Set(topicOptions.value.map((t) => t.topic))
      const subTopics = new Set((currentSubject.value?.topics ?? []).map((t) => t.topic))
      selectedTopics.value = selectedTopics.value.filter((t) => subTopics.has(t) || names.has(t))
      load()
    } else {
      load()
    }
  },
  { immediate: true },
)

// ---------- 开始 / 退出
function startPractice() {
  if (!canStart.value) return
  const pool = [...filtered.value]
  if (order.value === 'random') {
    // Fisher–Yates 洗牌后取前 K 题
    for (let i = pool.length - 1; i > 0; i--) {
      const j = Math.floor(Math.random() * (i + 1))
      const tmp = pool[i]
      pool[i] = pool[j]
      pool[j] = tmp
    }
  }
  // 按顺序：直接取前 K 题
  const queue = pool.slice(0, queueSize.value)
  if (!queue.length) return
  session.value = {
    questions: queue,
    label: '本次练习 · ' + (gradeLabels[grade.value] ?? grade.value) + '年级' + subject.value,
    orderLabel: order.value === 'random' ? '随机打乱' : '按顺序',
  }
  if (typeof window !== 'undefined') window.scrollTo({ top: 0 })
}

function exitSession() {
  session.value = null
  emit('refresh')
  load()
}

function onAnswered() {
  emit('activity')
}

function reloadAll() {
  emit('refresh')
  session.value = null
  load()
}
</script>

<template>
  <div class="practice">
    <section v-if="!meta" class="loading"><span class="spinner"></span>正在加载题库…</section>

    <section v-else-if="!grades.length" class="state">
      <div class="ico warm" aria-hidden="true">
        <svg width="28" height="28" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M4 5.5A2.5 2.5 0 0 1 6.5 3H20v15H6.5A2.5 2.5 0 0 0 4 20.5z" /><path d="M4 20.5A2.5 2.5 0 0 1 6.5 18H20v3H6.5A2.5 2.5 0 0 1 4 20.5z" /></svg>
      </div>
      <h3>题库还没有上架的题目</h3>
      <p>管理员在后台审核通过并上架后，这里会自动出现可以练习的题目。</p>
      <div class="actions"><button class="btn-secondary" @click="reloadAll">刷新看看</button></div>
    </section>

    <!-- 答题中 -->
    <template v-else-if="session">
      <div class="session-head">
        <button class="back" type="button" @click="exitSession">← 退出练习</button>
        <span class="tag warm">{{ session.orderLabel }} · 共 {{ session.questions.length }} 题</span>
      </div>
      <QuizSession
        :questions="session.questions"
        :favorite-ids="favoriteIds"
        mode="practice"
        :label="session.label"
        @toggle-favorite="emit('toggle-favorite', $event)"
        @answered="onAnswered"
        @finished="onAnswered"
        @exit="exitSession"
        @refresh="exitSession"
      />
    </template>

    <!-- 练习配置 -->
    <template v-else>
      <div class="page-head">
        <div>
          <h2>练习</h2>
          <p>选好学科、知识点和题量，再开始</p>
        </div>
        <span class="badge">测试版</span>
      </div>

      <GradeSelect :model-value="grade" :grades="grades" :attempted="attemptedByGrade" @update:model-value="pickGrade" />

      <div class="chips subject-chips" role="tablist" aria-label="学科">
        <button
          v-for="s in subjects"
          :key="s.subject"
          role="tab"
          :aria-selected="subject === s.subject"
          class="chip"
          :class="{ active: subject === s.subject }"
          @click="pickSubject(s.subject)"
        >
          {{ s.subject }}<span class="n">{{ s.count }}</span>
        </button>
      </div>

      <div class="lab">
        <span class="lab-title">知识点</span>
        <span>可多选 · 已选 {{ selectedCount }} 个</span>
      </div>
      <div class="chips topics" role="group" aria-label="知识点">
        <button class="chip" :class="{ active: !selectedTopics.length }" :aria-pressed="!selectedTopics.length" @click="selectAllTopics">
          全部<span class="n">{{ allCount }}</span>
        </button>
        <button
          v-for="t in topicOptions"
          :key="t.topic"
          class="chip"
          :class="{ active: selectedTopics.includes(t.topic) }"
          :aria-pressed="selectedTopics.includes(t.topic)"
          @click="toggleTopic(t.topic)"
        >
          {{ t.topic }}<span class="n">{{ t.count }}</span>
        </button>
      </div>

      <section v-if="loading" class="loading pool-state"><span class="spinner"></span>正在加载题目…</section>

      <section v-else-if="loadError" class="state pool-state">
        <div class="ico warm" aria-hidden="true">!</div>
        <h3>题目加载失败</h3>
        <p>{{ loadError }}</p>
        <div class="actions"><button class="btn-secondary" @click="load">重试</button></div>
      </section>

      <section v-else-if="!allQuestions.length" class="state pool-state">
        <div class="ico" aria-hidden="true">
          <svg width="28" height="28" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><circle cx="11" cy="11" r="6.5" /><path d="m20 20-4.2-4.2" /></svg>
        </div>
        <h3>这个学科暂时没有题目</h3>
        <p>换一个学科或年级看看。</p>
      </section>

      <template v-else>
        <section class="cfg" aria-label="本次练习">
          <div class="cfg-head">
            <h3>本次练习</h3>
            <span class="pill">约 {{ minutes }} 分钟</span>
          </div>
          <div class="row">
            <span class="row-label">题量</span>
            <div class="seg cfg-seg" role="group" aria-label="题量">
              <button
                v-for="o in sizeOptions"
                :key="o.key"
                type="button"
                :class="{ active: sizeChoice === o.key }"
                :aria-pressed="sizeChoice === o.key"
                @click="pickSize(o.key)"
              >
                {{ o.label }}
              </button>
            </div>
          </div>
          <div class="row">
            <span class="row-label">出题顺序</span>
            <div class="two" role="group" aria-label="出题顺序">
              <button type="button" class="opt" :class="{ on: order === 'random' }" :aria-pressed="order === 'random'" @click="order = 'random'">随机打乱</button>
              <button type="button" class="opt" :class="{ on: order === 'order' }" :aria-pressed="order === 'order'" @click="order = 'order'">按顺序</button>
            </div>
          </div>
          <div class="summary">
            将练习 <b>{{ gradeLabels[grade] }}年级{{ subject }} · {{ topicText }}</b>，共 <b>{{ queueSize }} 题</b>。每题提交后立即显示对错与解析，结束后可一键重练错题。
          </div>
          <button class="btn-primary start-btn" type="button" :disabled="!canStart" @click="startPractice">开始练习</button>
          <p class="cfg-tip">中途可以退出，已作答的题目会自动保存</p>
        </section>

        <div class="tipcard">
          <span class="dt" aria-hidden="true"></span>
          <p><b>{{ tip.lead }}</b>{{ tip.body }}</p>
        </div>
      </template>
    </template>
  </div>
</template>

<style scoped>
.practice { display: block; }

.page-head { display: flex; align-items: flex-start; justify-content: space-between; gap: 10px; padding: 4px 2px 12px; }
.page-head h2 { font-size: 21px; font-weight: 800; line-height: 1.25; }
.page-head p { font-size: 12.5px; color: var(--muted); margin-top: 3px; }
.badge { flex: none; margin-top: 4px; font-size: 12px; font-weight: 700; color: #9a5a08; background: var(--orange-100); padding: 4px 10px; border-radius: 999px; }

.subject-chips { margin-top: 10px; }
.lab { font-size: 12.5px; font-weight: 700; color: var(--ink-2); margin: 12px 2px 7px; display: flex; align-items: center; justify-content: space-between; }
.lab-title { font-size: 12.5px; font-weight: 700; color: var(--ink-2); }
.lab > span:last-child { font-weight: 500; color: var(--muted); font-size: 12px; }
.topics { flex-wrap: wrap; overflow: visible; }

.pool-state { margin-top: 12px; }

.cfg {
  background: #fff;
  border: 1px solid var(--line);
  border-radius: 22px;
  padding: 14px 14px 15px;
  margin-top: 12px;
  box-shadow: 0 18px 40px -28px rgba(18, 51, 44, 0.4);
}
.cfg-head { display: flex; align-items: center; justify-content: space-between; }
.cfg-head h3 { font-size: 16px; font-weight: 800; }
.pill { font-size: 11.5px; font-weight: 700; color: var(--green-700); background: var(--green-50); padding: 3px 9px; border-radius: 999px; }
.cfg .row { display: flex; align-items: center; gap: 10px; margin-top: 12px; }
.row-label { width: 62px; flex: none; font-size: 13px; font-weight: 700; color: var(--ink-2); }
.cfg-seg { flex: 1; }
.cfg-seg button { min-height: 38px; font-size: 13.5px; }
.two { flex: 1; display: grid; grid-template-columns: 1fr 1fr; gap: 8px; }
.opt { min-height: 40px; border-radius: 12px; border: 1px solid var(--line-strong); background: #fff; display: grid; place-items: center; font-size: 13.5px; font-weight: 700; color: var(--ink-2); transition: border-color 0.16s, background 0.16s, color 0.16s; }
.opt.on { border-color: var(--green-600); background: var(--green-50); color: var(--green-800); box-shadow: inset 0 0 0 1px var(--green-600); }
.summary { margin-top: 14px; padding: 10px 12px; border-radius: 14px; background: var(--surface-2); border: 1px dashed var(--line-strong); font-size: 12.5px; line-height: 1.7; color: var(--ink-2); }
.summary b { color: var(--ink); }
.start-btn { margin-top: 12px; }
.cfg-tip { margin-top: 9px; font-size: 12px; line-height: 1.65; color: var(--muted); text-align: center; }

.tipcard { margin-top: 12px; display: flex; gap: 10px; align-items: flex-start; background: var(--orange-100); border-radius: 16px; padding: 11px 12px; }
.tipcard .dt { width: 8px; height: 8px; border-radius: 50%; background: #ee8614; margin-top: 6px; flex: none; }
.tipcard p { font-size: 12px; line-height: 1.6; color: #7a5214; }
.tipcard b { color: #5f3d08; }

.session-head { display: flex; align-items: center; justify-content: space-between; gap: 10px; margin: 2px 2px 12px; }
.back { min-height: 40px; padding: 0 10px 0 4px; border-radius: 10px; font-size: 14.5px; font-weight: 600; color: var(--green-800); }
.back:hover { background: var(--green-50); }
</style>
