<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import * as api from '../api'
import type { HomeData, MetaResponse, PracticeSession, SubjectInfo } from '../api'

type CountMode = '5' | '10' | '20' | 'all' | 'custom'

interface PracticePreset {
  grade: number
  subject: string
  topic: string
  topics?: string[]
  count?: number
  nonce: number
}

const props = defineProps<{
  meta: MetaResponse | null
  /** 首页传入的预选（nonce 变化即重新应用；只预填设置，不直接开始） */
  preset: PracticePreset | null
  /** 首页摘要：用于今日进度提示与已练统计（只读） */
  home?: HomeData | null
}>()

const emit = defineEmits<{
  (e: 'started', session: PracticeSession): void
  (e: 'refresh'): void
  (e: 'open-volume-sheet'): void
}>()

const GRADE_NAME: Record<number, string> = { 7: '七年级', 8: '八年级', 9: '九年级' }
const gradeLabel = (g: number) => GRADE_NAME[g] ?? g + '年级'

/** 当前册别卷标（P4-A）：来自首页已保存偏好 */
const volShort = computed(() => {
  const p = props.home?.prefs
  return p ? api.volumeLabel(p.grade, p.term) : ''
})
const sessionTerm = computed(() => props.home?.prefs?.term)

// ---------- 配置项
const grade = ref(7)
const subject = ref('')
const selectedTopics = ref<string[]>([])
const countMode = ref<CountMode>('10')
const customRaw = ref('')
const order = ref<'random' | 'order'>('random')
const subjectsExpanded = ref(false)
const starting = ref(false)
const startError = ref('')

const grades = computed(() => (props.meta?.grades ?? []).filter((g) => g.subjects.length > 0))
const currentGrade = computed(() => grades.value.find((g) => g.grade === grade.value) ?? null)
const subjects = computed<SubjectInfo[]>(() => currentGrade.value?.subjects ?? [])
const currentSubject = computed(() => subjects.value.find((s) => s.subject === subject.value) ?? null)
const totalPublished = computed(() => props.meta?.totalPublished ?? 0)

/** 折叠时只显示前 4 个学科；当前选中的学科一定要露出来 */
const COLLAPSED = 4
const visibleSubjects = computed(() => {
  const list = subjects.value
  if (subjectsExpanded.value || list.length <= COLLAPSED) return list
  const head = list.slice(0, COLLAPSED)
  const cur = currentSubject.value
  if (cur && !head.some((s) => s.subject === cur.subject)) return [...head.slice(0, COLLAPSED - 1), cur]
  return head
})

const topicOptions = computed(() => currentSubject.value?.topics ?? [])
const allCount = computed(() => currentSubject.value?.count ?? 0)

// 已选知识点只保留当前学科仍上架的（切换年级/学科后失效项自动清掉）
const validTopics = computed(() => selectedTopics.value.filter((t) => topicOptions.value.some((x) => x.topic === t)))
const topicCount = computed(() => validTopics.value.length)
const hasTopic = (t: string) => validTopics.value.includes(t)

const availableCount = computed(() => {
  if (topicCount.value === 0) return allCount.value
  return topicOptions.value.filter((t) => validTopics.value.includes(t.topic)).reduce((n, t) => n + t.count, 0)
})

/** 各题量选项：可用题量不足的固定档位置灰 */
const countOptions = computed<{ key: CountMode; label: string; disabled: boolean }[]>(() => [
  { key: '5', label: '5 题', disabled: availableCount.value < 5 },
  { key: '10', label: '10 题', disabled: availableCount.value < 10 },
  { key: '20', label: '20 题', disabled: availableCount.value < 20 },
  { key: 'all', label: '全部 ' + availableCount.value + ' 题', disabled: availableCount.value < 1 },
  { key: 'custom', label: '自定义', disabled: availableCount.value < 1 },
])

const customCount = computed(() => {
  const n = parseInt(customRaw.value, 10)
  if (!Number.isFinite(n)) return 0
  return n
})

/** 实际会练的题量：任何情况下不超过当前可用题量 */
const effectiveCount = computed(() => {
  const avail = availableCount.value
  if (avail <= 0) return 0
  if (countMode.value === 'all') return avail
  if (countMode.value === 'custom') return Math.min(avail, Math.max(1, customCount.value || 1))
  return Math.min(Number(countMode.value), avail)
})

const estimatedMinutes = computed(() => Math.max(1, Math.ceil((effectiveCount.value * 40) / 60)))
const topicText = computed(() => (topicCount.value ? validTopics.value.join('、') : '全部知识点'))
const canStart = computed(() => !starting.value && availableCount.value > 0 && effectiveCount.value > 0)

// 可用题量变化（切学科/知识点）时：不合法档位自动收敛，自定义题量夹到范围内
watch(availableCount, (avail) => {
  if (avail <= 0) return
  if (countMode.value === 'custom') {
    const n = parseInt(customRaw.value, 10)
    if (!Number.isFinite(n) || n < 1) customRaw.value = String(Math.min(10, avail))
    else if (n > avail) customRaw.value = String(avail)
  } else if (countMode.value !== 'all' && Number(countMode.value) > avail) {
    countMode.value = 'all'
  }
})

function pickCount(key: CountMode) {
  const opt = countOptions.value.find((o) => o.key === key)
  if (!opt || opt.disabled) return
  countMode.value = key
  if (key === 'custom') {
    const cur = parseInt(customRaw.value, 10)
    if (!Number.isFinite(cur) || cur < 1 || cur > availableCount.value) {
      customRaw.value = String(Math.min(10, Math.max(1, availableCount.value)))
    }
  }
}

function onCustomInput(e: Event) {
  const raw = (e.target as HTMLInputElement).value.replace(/[^0-9]/g, '').slice(0, 4)
  const n = parseInt(raw, 10)
  const avail = Math.max(1, availableCount.value)
  if (!raw) customRaw.value = ''
  else if (Number.isFinite(n) && n > avail) customRaw.value = String(avail)
  else customRaw.value = raw
  ;(e.target as HTMLInputElement).value = customRaw.value
}

function onCustomBlur() {
  const n = parseInt(customRaw.value, 10)
  const avail = Math.max(1, availableCount.value)
  if (!Number.isFinite(n) || n < 1) customRaw.value = String(Math.min(10, avail))
  else if (n > avail) customRaw.value = String(avail)
}

function applyCount(count?: number) {
  if (count == null) return
  const avail = Math.max(1, availableCount.value)
  const n = Math.max(1, Math.min(avail, Math.floor(count)))
  if (n >= avail && avail > 20) {
    // 到顶但题量很大时不强制全部，按 20 / 自定义处理
  }
  if (n === 5 || n === 10 || n === 20) countMode.value = String(n) as CountMode
  else if (n >= avail) countMode.value = 'all'
  else {
    countMode.value = 'custom'
    customRaw.value = String(n)
  }
}

// ---------- 年级 / 学科 / 知识点
function normalizeSelection() {
  const list = grades.value
  if (!list.length) return
  if (!list.some((g) => g.grade === grade.value)) {
    grade.value = (list.find((g) => g.grade === 7) ?? list[0]).grade
  }
  const g = list.find((x) => x.grade === grade.value)
  if (g && !g.subjects.some((s) => s.subject === subject.value)) {
    subject.value = g.subjects[0]?.subject ?? ''
  }
}

function pickGrade(g: number) {
  if (g === grade.value) return
  grade.value = g
  normalizeSelection()
  selectedTopics.value = []
  startError.value = ''
}

function pickSubject(s: string) {
  if (s === subject.value) return
  subject.value = s
  selectedTopics.value = []
  startError.value = ''
}

function toggleTopic(t: string) {
  if (hasTopic(t)) selectedTopics.value = validTopics.value.filter((x) => x !== t)
  else selectedTopics.value = [...validTopics.value, t]
  startError.value = ''
}

function selectAllTopics() {
  selectedTopics.value = []
  startError.value = ''
}

// ---------- 预选（首页入口传入）；meta 还没到时先记下，等 meta 到了再应用
let pendingPreset: PracticePreset | null = null
let appliedNonce = 0

function applyPreset(p: PracticePreset) {
  const list = grades.value
  if (!list.length) return
  const gi = list.find((x) => x.grade === p.grade) ?? list.find((x) => x.grade === 7) ?? list[0]
  grade.value = gi.grade
  subject.value = gi.subjects.some((x) => x.subject === p.subject)
    ? p.subject
    : gi.subjects[0]?.subject ?? ''
  subjectsExpanded.value = false
  startError.value = ''
  const sub = currentGrade.value?.subjects.find((x) => x.subject === subject.value)
  const valid = new Set((sub?.topics ?? []).map((t) => t.topic))
  const wanted = [...(p.topics ?? []), ...(p.topic ? [p.topic] : [])].filter((t) => valid.has(t))
  selectedTopics.value = [...new Set(wanted)]
  if (p.count != null) applyCount(p.count)
  else if (countMode.value !== 'custom') countMode.value = availableCount.value >= 10 ? '10' : 'all'
}

watch(
  () => props.preset,
  (p) => {
    if (!p || p.nonce === appliedNonce) return
    appliedNonce = p.nonce
    if (!grades.value.length) {
      pendingPreset = p
      return
    }
    pendingPreset = null
    applyPreset(p)
  },
  { immediate: true },
)

// 题库可选题范围变化（如后台上下架）：保留/修正当前选择
watch(
  () => props.meta,
  () => {
    if (!grades.value.length) return
    normalizeSelection()
    selectedTopics.value = validTopics.value
    if (pendingPreset) {
      const p = pendingPreset
      pendingPreset = null
      applyPreset(p)
    } else if (!props.preset) {
      if (availableCount.value >= 10 && countMode.value === 'all' && allCount.value >= 10) countMode.value = '10'
    }
  },
  { immediate: true },
)

// ---------- 今日进度提示（只读，来自首页概览）
const tip = computed(() => {
  const t = props.home?.overview.today
  if (!t) return { lead: '建议每天完成 15 题', body: '：每天练一组，进步看得见；完成情况会自动记录在首页。' }
  if (t.attempts >= t.goal) {
    return { lead: '今日目标已完成 ' + t.attempts + ' / ' + t.goal + ' 题', body: '：太棒了，今天的目标已经达成，可以再练几题巩固，或去首页看看错题和收藏。' }
  }
  const left = t.goal - t.attempts
  return { lead: '今日进度 ' + t.attempts + ' / ' + t.goal + ' 题', body: '：再练 ' + Math.min(left, effectiveCount.value) + ' 题就完成今天的目标啦。' }
})

// ---------- 开始练习：只有点这里才会在后端创建会话并冻结题序
async function start() {
  if (!canStart.value) return
  starting.value = true
  startError.value = ''
  try {
    const session = await api.createPracticeSession({
      grade: grade.value,
      subject: subject.value,
      topics: validTopics.value,
      count: effectiveCount.value,
      order: order.value,
      term: sessionTerm.value,
    })
    emit('started', session)
  } catch (e) {
    startError.value = (e as Error).message || '创建练习失败，请重试'
    emit('refresh')
  } finally {
    starting.value = false
  }
}
</script>

<template>
  <div class="practice">
    <section v-if="!meta" class="loading"><span class="spinner"></span>正在加载题库…</section>

    <section v-else-if="!grades.length" class="state">
      <div class="ico warm" aria-hidden="true">!</div>
      <h3>题库还没有上架的题目</h3>
      <p>管理员在后台审核通过并上架后，这里会自动出现可以练习的题目。</p>
      <div class="actions"><button class="btn-secondary" type="button" @click="emit('refresh')">刷新看看</button></div>
    </section>

    <template v-else>
      <div class="page-head">
        <div>
          <h2>练习设置</h2>
          <p>选好学科、知识点和题量，再开始计时</p>
        </div>
        <button v-if="volShort" class="vol-chip" type="button" :aria-label="'当前册别 ' + volShort + '，点击切换'" @click="emit('open-volume-sheet')">
          {{ volShort }} ▾
        </button>
        <span v-else class="badge">测试版</span>
      </div>

      <!-- 年级 -->
      <section class="card" aria-label="年级">
        <div class="lab"><b>年级</b><span>已上架 {{ totalPublished }} 题</span></div>
        <div class="seg grades" role="group" aria-label="选择年级">
          <button
            v-for="g in grades"
            :key="g.grade"
            type="button"
            :class="{ active: grade === g.grade }"
            :aria-pressed="grade === g.grade"
            @click="pickGrade(g.grade)"
          >
            {{ gradeLabel(g.grade) }}
            <small>{{ g.subjects.length }} 科</small>
          </button>
        </div>
      </section>

      <!-- 学科 -->
      <div class="lab">
        <b>学科</b>
        <span>{{ gradeLabel(grade) }} · 共 {{ subjects.length }} 科</span>
      </div>
      <div class="subjects" role="group" aria-label="选择学科">
        <button
          v-for="s in visibleSubjects"
          :key="s.subject"
          type="button"
          class="subj"
          :class="{ active: subject === s.subject }"
          :aria-pressed="subject === s.subject"
          :aria-label="gradeLabel(grade) + s.subject + '，' + s.count + ' 题'"
          @click="pickSubject(s.subject)"
        >
          <b>{{ s.subject }}</b>
          <small>{{ s.count }} 题</small>
        </button>
        <button
          v-if="subjects.length > COLLAPSED"
          type="button"
          class="subj more"
          :aria-expanded="subjectsExpanded"
          @click="subjectsExpanded = !subjectsExpanded"
        >
          <b>{{ subjectsExpanded ? '收起' : '共 ' + subjects.length + ' 科' }}</b>
          <small>{{ subjectsExpanded ? '▲' : '▼' }}</small>
        </button>
      </div>

      <!-- 知识点 -->
      <div class="lab">
        <b>知识点</b>
        <span>可多选 · {{ topicCount ? '已选 ' + topicCount + ' 个' : '全部' }}</span>
      </div>
      <div class="topics" role="group" aria-label="选择知识点">
        <button
          type="button"
          class="chip"
          :class="{ active: topicCount === 0 }"
          :aria-pressed="topicCount === 0"
          @click="selectAllTopics"
        >
          全部<span class="n">{{ allCount }}</span>
        </button>
        <button
          v-for="t in topicOptions"
          :key="t.topic"
          type="button"
          class="chip"
          :class="{ active: hasTopic(t.topic) }"
          :aria-pressed="hasTopic(t.topic)"
          @click="toggleTopic(t.topic)"
        >
          {{ t.topic }}<span class="n">{{ t.count }}</span>
        </button>
      </div>

      <!-- 题量 / 顺序 -->
      <section class="cfg" aria-label="本次练习">
        <div class="cfg-pool">
          <span class="dot" aria-hidden="true"></span>
          <p v-if="availableCount > 0">
            {{ gradeLabel(grade) }}{{ subject }} · {{ topicText }}，当前可用 <b>{{ availableCount }} 题</b>
          </p>
          <p v-else>当前选择的知识点没有可用题目，换一个知识点或学科试试。</p>
        </div>

        <div class="row">
          <span class="row-label">题量</span>
          <div class="counts" role="group" aria-label="题量">
            <button
              v-for="o in countOptions"
              :key="o.key"
              type="button"
              class="count-btn"
              :class="{ active: countMode === o.key, 'is-custom': o.key === 'custom' }"
              :aria-pressed="countMode === o.key"
              :disabled="o.disabled"
              @click="pickCount(o.key)"
            >
              {{ o.label }}
            </button>
          </div>
        </div>

        <div v-if="countMode === 'custom'" class="row custom-row">
          <label class="row-label" for="custom-count">自定义</label>
          <div class="custom-box">
            <button type="button" class="step" aria-label="减少 1 题" @click="customRaw = String(Math.max(1, effectiveCount - 1)); countMode = 'custom'">−</button>
            <input
              id="custom-count"
              type="number"
              inputmode="numeric"
              pattern="[0-9]*"
              :min="1"
              :max="Math.max(1, availableCount)"
              :value="customRaw"
              @input="onCustomInput"
              @blur="onCustomBlur"
            />
            <button type="button" class="step" aria-label="增加 1 题" @click="customRaw = String(Math.min(Math.max(1, availableCount), effectiveCount + 1)); countMode = 'custom'">+</button>
            <span class="custom-range">题（1–{{ Math.max(1, availableCount) }}）</span>
          </div>
        </div>

        <div class="row">
          <span class="row-label">出题顺序</span>
          <div class="two" role="group" aria-label="出题顺序">
            <button type="button" class="opt" :class="{ on: order === 'random' }" :aria-pressed="order === 'random'" @click="order = 'random'">
              随机打乱
            </button>
            <button type="button" class="opt" :class="{ on: order === 'order' }" :aria-pressed="order === 'order'" @click="order = 'order'">
              按顺序
            </button>
          </div>
        </div>

        <div class="summary">
          <div>
            <span>本次练习</span>
            <b>{{ gradeLabel(grade) }}{{ subject }} · {{ topicText }}</b>
          </div>
          <div class="sum-nums">
            <div><b>{{ effectiveCount }}</b><span>题</span></div>
            <div><b>约 {{ estimatedMinutes }}</b><span>分钟</span></div>
          </div>
        </div>
        <p class="cfg-tip">点下方「开始练习」才会创建本次练习并冻结题序；中途退出后可在首页继续，已提交的题不会重复计分。</p>
      </section>

      <div v-if="startError" class="err" role="alert">
        <span aria-hidden="true">!</span>
        <p>{{ startError }}</p>
      </div>

      <div class="tipcard">
        <span class="dt" aria-hidden="true"></span>
        <p><b>{{ tip.lead }}</b>{{ tip.body }}</p>
      </div>

      <!-- 吸底操作区：位于底部导航上方，滚动时不被遮挡 -->
      <div class="foot">
        <div class="foot-info">
          <small>当前可用</small>
          <b>{{ availableCount }} 题</b>
        </div>
        <button class="btn-primary foot-btn" type="button" :disabled="!canStart" @click="start">
          {{ starting ? '正在准备题目…' : '开始练习 · ' + effectiveCount + ' 题 →' }}
        </button>
      </div>
    </template>
  </div>
</template>

<style scoped>
.practice { display: block; }

.page-head { display: flex; align-items: flex-start; justify-content: space-between; gap: 10px; padding: 4px 2px 12px; }
.page-head h2 { font-size: 21px; font-weight: 800; line-height: 1.25; color: #142F30; }
.page-head p { font-size: 12.5px; color: var(--muted); margin-top: 3px; }
.badge { flex: none; margin-top: 4px; font-size: 12px; font-weight: 700; color: #9a5a08; background: var(--orange-100); padding: 4px 10px; border-radius: 999px; }
.vol-chip {
  flex: none; margin-top: 2px; min-height: 34px; padding: 0 12px; border-radius: 999px;
  background: #0b5c46; color: #fff; font-size: 13px; font-weight: 800; font-variant-numeric: tabular-nums;
}

.card { background: #fff; border: 1px solid var(--line); border-radius: 18px; padding: 12px 12px 13px; }
.lab { display: flex; align-items: baseline; justify-content: space-between; gap: 8px; margin: 14px 2px 8px; }
.card .lab { margin-top: 0; }
.lab b { font-size: 14px; font-weight: 800; color: #142F30; }
.lab span { font-size: 12px; color: var(--muted); font-variant-numeric: tabular-nums; }

.seg { display: flex; gap: 6px; padding: 4px; border-radius: 14px; background: var(--surface-2); border: 1px solid var(--line); }
.seg button {
  flex: 1; min-width: 0; min-height: 44px; border-radius: 11px; display: flex; align-items: center; justify-content: center; gap: 5px;
  font-size: 14px; font-weight: 700; color: var(--ink-2); transition: background 0.16s, color 0.16s;
}
.seg button small { font-size: 11px; font-weight: 600; color: var(--muted); }
.seg button.active { background: #fff; color: #386BC2; box-shadow: 0 2px 8px -3px rgba(18, 51, 44, 0.25), inset 0 0 0 1.5px #386BC2; }
.seg button.active small { color: #386BC2; }

.subjects { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px; }
.subj {
  display: flex; align-items: center; justify-content: space-between; gap: 6px; min-height: 46px; padding: 8px 12px;
  border-radius: 13px; background: #fff; border: 1.5px solid var(--line); text-align: left; transition: border-color 0.16s, background 0.16s;
}
.subj b { font-size: 14px; font-weight: 800; color: #142F30; overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
.subj small { flex: none; font-size: 11.5px; color: var(--muted); font-variant-numeric: tabular-nums; }
.subj.active { border-color: #386BC2; background: #eef4ff; }
.subj.active b, .subj.active small { color: #2b57a6; }
.subj.more { background: var(--surface-2); border-style: dashed; justify-content: center; }
.subj.more b { color: var(--green-800); font-size: 13px; }
.subj:active { transform: scale(0.98); }

.topics { display: flex; flex-wrap: wrap; gap: 8px; }
.chip {
  display: inline-flex; align-items: center; gap: 6px; min-height: 44px; max-width: 100%; padding: 8px 12px; border-radius: 12px;
  background: #fff; border: 1.5px solid var(--line); font-size: 13.5px; font-weight: 700; color: var(--ink-2); line-height: 1.35; text-align: left;
  transition: border-color 0.16s, background 0.16s, color 0.16s;
}
.chip .n { flex: none; font-size: 11.5px; font-weight: 600; color: var(--muted); font-variant-numeric: tabular-nums; }
.chip.active { border-color: #386BC2; background: #eef4ff; color: #2b57a6; }
.chip.active .n { color: #386BC2; }
.chip:active { transform: scale(0.98); }

.cfg {
  background: #fff; border: 1px solid var(--line); border-radius: 22px; padding: 13px 14px 14px; margin-top: 14px;
  box-shadow: 0 18px 40px -28px rgba(18, 51, 44, 0.4);
}
.cfg-pool { display: flex; gap: 8px; align-items: flex-start; padding: 9px 11px; border-radius: 13px; background: #f0faf5; border: 1px solid #c9ecd9; }
.cfg-pool .dot { width: 8px; height: 8px; border-radius: 50%; background: #0a8f74; margin-top: 6px; flex: none; }
.cfg-pool p { font-size: 12.5px; line-height: 1.6; color: #2d4a43; overflow-wrap: anywhere; }
.cfg-pool b { color: #006C58; }
.cfg .row { display: flex; align-items: flex-start; gap: 10px; margin-top: 13px; }
.row-label { width: 62px; flex: none; font-size: 13px; font-weight: 700; color: var(--ink-2); line-height: 44px; }
.counts { flex: 1; min-width: 0; display: flex; flex-wrap: wrap; gap: 7px; }
.count-btn {
  min-height: 44px; min-width: 62px; padding: 0 12px; border-radius: 12px; border: 1.5px solid var(--line-strong); background: #fff;
  font-size: 13.5px; font-weight: 700; color: var(--ink-2); transition: border-color 0.16s, background 0.16s, color 0.16s;
}
.count-btn.active { border-color: #386BC2; background: #eef4ff; color: #2b57a6; box-shadow: inset 0 0 0 1px #386BC2; }
.count-btn:disabled { opacity: 0.42; cursor: not-allowed; }
.custom-row { align-items: center; }
.custom-box { flex: 1; min-width: 0; display: flex; align-items: center; gap: 6px; flex-wrap: wrap; }
.step { width: 44px; height: 44px; flex: none; border-radius: 12px; border: 1.5px solid var(--line-strong); background: #fff; font-size: 20px; font-weight: 700; color: var(--green-800); line-height: 1; }
.step:active { background: var(--green-50); }
.custom-box input {
  width: 72px; height: 44px; flex: none; text-align: center; border-radius: 12px; border: 1.5px solid #386BC2; background: #fff;
  font-size: 16px; font-weight: 800; color: #142F30; font-variant-numeric: tabular-nums;
}
.custom-range { font-size: 12px; color: var(--muted); font-variant-numeric: tabular-nums; }

.two { flex: 1; display: grid; grid-template-columns: 1fr 1fr; gap: 8px; }
.opt { min-height: 44px; border-radius: 12px; border: 1.5px solid var(--line-strong); background: #fff; display: grid; place-items: center; font-size: 13.5px; font-weight: 700; color: var(--ink-2); transition: border-color 0.16s, background 0.16s, color 0.16s; }
.opt.on { border-color: #386BC2; background: #eef4ff; color: #2b57a6; box-shadow: inset 0 0 0 1px #386BC2; }

.summary { display: flex; align-items: center; justify-content: space-between; gap: 10px; margin-top: 14px; padding: 11px 12px; border-radius: 14px; background: var(--surface-2); border: 1px dashed var(--line-strong); }
.summary > div:first-child { min-width: 0; }
.summary span { display: block; font-size: 11.5px; color: var(--muted); }
.summary > div:first-child b { display: block; margin-top: 2px; font-size: 13.5px; font-weight: 800; color: #142F30; line-height: 1.5; overflow-wrap: anywhere; }
.sum-nums { flex: none; display: flex; gap: 12px; text-align: right; }
.sum-nums div { text-align: center; }
.sum-nums b { display: block; font-size: 20px; font-weight: 800; line-height: 1.15; color: #006C58; font-variant-numeric: tabular-nums; white-space: nowrap; }
.sum-nums span { margin-top: 1px; }
.cfg-tip { margin-top: 9px; font-size: 12px; line-height: 1.65; color: var(--muted); }

.err { display: flex; gap: 9px; align-items: flex-start; margin-top: 12px; padding: 10px 12px; border-radius: 14px; background: var(--red-50); border: 1px solid #f3cfc3; }
.err span { width: 20px; height: 20px; border-radius: 50%; flex: none; display: grid; place-items: center; background: #CA5036; color: #fff; font-size: 12px; font-weight: 800; margin-top: 1px; }
.err p { font-size: 13px; line-height: 1.6; color: #8f2f1c; overflow-wrap: anywhere; }

.tipcard { margin-top: 12px; display: flex; gap: 10px; align-items: flex-start; background: var(--orange-100); border-radius: 16px; padding: 11px 12px; }
.tipcard .dt { width: 8px; height: 8px; border-radius: 50%; background: #ee8614; margin-top: 6px; flex: none; }
.tipcard p { font-size: 12px; line-height: 1.6; color: #7a5214; }
.tipcard b { color: #5f3d08; }

.foot {
  position: sticky; bottom: calc(var(--tabbar-h) + env(safe-area-inset-bottom, 0px)); z-index: 6;
  display: flex; align-items: center; gap: 12px; margin: 14px -16px 0; padding: 10px 16px 12px;
  background: linear-gradient(180deg, rgba(247, 250, 248, 0) 0%, rgba(247, 250, 248, 0.96) 26%, #f7faf8 100%);
}
.foot-info { flex: none; display: flex; flex-direction: column; line-height: 1.25; }
.foot-info small { font-size: 11px; color: var(--muted); }
.foot-info b { font-size: 15px; font-weight: 800; color: #006C58; font-variant-numeric: tabular-nums; white-space: nowrap; }
.foot-btn { flex: 1; min-width: 0; min-height: 48px; font-size: 15.5px; }
.loading { padding: 40px 0; }
</style>
