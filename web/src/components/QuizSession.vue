<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'
import * as api from '../api'
import type { AttemptResult, PublicQuestion } from '../api'

const props = defineProps<{
  questions: PublicQuestion[]
  favoriteIds: string[]
  mode: 'practice' | 'mistakes' | 'favorites'
  /** 顶部信息前缀（如「本次练习 · 七年级数学」）；不传则沿用默认标题 */
  label?: string
}>()

const emit = defineEmits<{
  (e: 'toggle-favorite', q: PublicQuestion): void
  (e: 'answered', q: PublicQuestion, correct: boolean): void
  (e: 'finished', summary: { total: number; correct: number }): void
  (e: 'exit'): void
  (e: 'refresh'): void
}>()

const queue = ref<PublicQuestion[]>([])
const idx = ref(0)
const selected = ref<string | null>(null)
const result = ref<AttemptResult | null>(null)
const submitting = ref(false)
const errorMsg = ref('')
const stale = ref(false)
const retrying = ref(false)
const wrongIds = ref<string[]>([])
const overall = reactive({ total: 0, correct: 0 })
const round = reactive({ total: 0, correct: 0 })
let attemptId = ''

function resetRound(list: PublicQuestion[], isRetry: boolean) {
  queue.value = list
  idx.value = 0
  selected.value = null
  result.value = null
  errorMsg.value = ''
  stale.value = false
  retrying.value = isRetry
  attemptId = ''
  round.total = 0
  round.correct = 0
}

function startFresh() {
  overall.total = 0
  overall.correct = 0
  wrongIds.value = []
  resetRound([...props.questions], false)
}

watch(
  () => props.questions,
  () => startFresh(),
  { immediate: true },
)

const q = computed<PublicQuestion | null>(() => queue.value[idx.value] ?? null)
const finished = computed(() => queue.value.length > 0 && idx.value >= queue.value.length)
const isFav = computed(() => !!q.value && props.favoriteIds.includes(q.value.id))
const progress = computed(() => {
  if (!queue.value.length) return 100
  return Math.min(100, ((idx.value + (result.value ? 1 : 0)) / queue.value.length) * 100)
})
const roundAccuracy = computed(() => (round.total ? Math.round((round.correct / round.total) * 100) : 0))
const modeLabel = computed(() => (props.mode === 'mistakes' ? '错题重练' : props.mode === 'favorites' ? '收藏练习' : '单选'))
const countText = computed(() => {
  if (finished.value) return '本组已完成'
  const pos = idx.value + 1
  if (retrying.value) return '错题重练 ' + pos + ' / ' + queue.value.length
  if (props.label) return props.label + ' · 第 ' + pos + ' / ' + queue.value.length + ' 题'
  return modeLabel.value + ' ' + pos + ' / ' + queue.value.length
})
const remainingWrong = computed(() => props.questions.filter((x) => wrongIds.value.includes(x.id)))

function choose(id: string) {
  if (result.value || submitting.value) return
  selected.value = id
  errorMsg.value = ''
  stale.value = false
}

function optClass(id: string) {
  const chosen = selected.value === id
  if (!result.value) return { selected: chosen }
  return {
    right: id === result.value.answerOptionId,
    wrong: id === result.value.chosenOptionId && id !== result.value.answerOptionId,
    dim: id !== result.value.answerOptionId && id !== result.value.chosenOptionId,
  }
}

async function submit() {
  const cur = q.value
  if (!cur || submitting.value) return
  if (result.value) {
    next()
    return
  }
  if (!selected.value) return
  submitting.value = true
  errorMsg.value = ''
  stale.value = false
  if (!attemptId) attemptId = api.newAttemptId()
  try {
    const r = await api.submitAttempt({
      questionId: cur.id,
      optionId: selected.value,
      contentVersion: cur.contentVersion,
      clientAttemptId: attemptId,
    })
    attemptId = ''
    result.value = r
    overall.total += 1
    round.total += 1
    if (r.correct) {
      overall.correct += 1
      round.correct += 1
      wrongIds.value = wrongIds.value.filter((id) => id !== cur.id)
    } else if (!wrongIds.value.includes(cur.id)) {
      wrongIds.value = [...wrongIds.value, cur.id]
    }
    emit('answered', cur, r.correct)
  } catch (e) {
    const err = e as api.ApiError
    if (err.status === 409 || err.status === 404) {
      stale.value = true
      attemptId = ''
      errorMsg.value = err.status === 409 ? '题目已更新或下架，请刷新题目后重做' : err.message
    } else {
      errorMsg.value = err.message || '提交失败，请重试'
      if (err.status && err.status !== 0) attemptId = ''
    }
  } finally {
    submitting.value = false
  }
}

function moveNext() {
  idx.value += 1
  selected.value = null
  result.value = null
  errorMsg.value = ''
  stale.value = false
  attemptId = ''
}

function next() {
  if (idx.value + 1 >= queue.value.length) {
    const summary = { total: round.total, correct: round.correct }
    idx.value = queue.value.length
    selected.value = null
    result.value = null
    errorMsg.value = ''
    emit('finished', summary)
    return
  }
  moveNext()
}

function retryWrong() {
  const list = remainingWrong.value
  if (!list.length) return
  resetRound(list, true)
}

function handleRefresh() {
  if (stale.value) {
    emit('refresh')
    return
  }
  emit('refresh')
}
</script>

<template>
  <section class="quiz" aria-label="答题区">
    <div class="quiz-top">
      <b class="quiz-count">{{ countText }}</b>
      <small class="quiz-stat">本次答对 {{ overall.correct }} / {{ overall.total }}</small>
    </div>
    <div class="track" role="progressbar" aria-label="答题进度" :aria-valuenow="Math.round(progress)" aria-valuemin="0" aria-valuemax="100">
      <div :style="{ width: progress + '%' }"></div>
    </div>

    <Transition name="swap" mode="out-in">
      <!-- 答题卡 -->
      <article v-if="q" :key="q.id" class="card q-card">
        <div class="q-head">
          <span class="tag">{{ q.topic }}</span>
          <button class="fav" :class="{ on: isFav }" :aria-pressed="isFav" @click="emit('toggle-favorite', q)">
            {{ isFav ? '★ 已收藏' : '☆ 收藏' }}
          </button>
        </div>
        <h2 class="q-prompt">{{ q.prompt }}</h2>
        <div class="opts" role="group" aria-label="选项">
          <button
            v-for="(c, i) in q.choices"
            :key="c.id"
            class="opt"
            :class="optClass(c.id)"
            :disabled="!!result || submitting"
            :aria-pressed="selected === c.id"
            @click="choose(c.id)"
          >
            <span class="letter">{{ 'ABCD'[i] }}</span>
            <span class="opt-text">{{ c.text }}</span>
            <span v-if="result && c.id === result.answerOptionId" class="verdict right-v">✓ 正确</span>
            <span v-else-if="result && c.id === result.chosenOptionId" class="verdict wrong-v">× 误选</span>
          </button>
        </div>

        <Transition name="fade">
          <div v-if="result" class="analysis" :class="result.correct ? 'is-ok' : 'is-bad'" aria-live="polite">
            <p class="analysis-title">
              <span class="dot" aria-hidden="true"></span>
              {{ result.correct ? '答对了' : mode === 'mistakes' ? '又答错了，这道题继续留在错题本' : '答错了，已加入错题本' }}
            </p>
            <p class="analysis-text">{{ result.explanation }}</p>
            <div class="note">
              <span class="note-label">知识点速记</span>
              <p>{{ result.studyNote }}</p>
            </div>
          </div>
        </Transition>

        <p v-if="errorMsg" class="error" role="alert">
          {{ errorMsg }}
          <button v-if="stale" class="btn-text" @click="handleRefresh">刷新题目</button>
        </p>

        <button class="btn-primary submit-btn" :disabled="!selected || submitting" @click="submit">
          {{ submitting ? '提交中…' : result ? (idx + 1 >= queue.length ? '完成本组' : '下一题') : '提交答案' }}
        </button>
        <p v-if="!result && !selected" class="hint">先选一个答案，再点「提交答案」</p>
      </article>

      <!-- 完成卡 -->
      <article v-else-if="finished" key="done" class="card done-card" aria-live="polite">
        <div class="score-ring" :style="{ '--p': roundAccuracy + '%' }">
          <div class="score-inner">
            <b>{{ roundAccuracy }}<small>%</small></b>
            <span>本组正确率</span>
          </div>
        </div>
        <h2>{{ round.total > 0 && round.correct === round.total ? '太棒了，全部答对！' : '本组完成' }}</h2>
        <p class="done-line">
          本组答对 <b>{{ round.correct }}</b> / {{ round.total }} 题
          <template v-if="overall.total > round.total"> · 累计 {{ overall.correct }} / {{ overall.total }}</template>
        </p>
        <p v-if="mode === 'mistakes' && round.total > 0" class="done-sub">答对的题已自动移出错题本，答错的题继续保留。</p>
        <div class="done-actions">
          <button v-if="remainingWrong.length && !retrying" class="btn-primary" @click="retryWrong">
            重练本次错题（{{ remainingWrong.length }}）
          </button>
          <button v-if="!retrying" class="btn-secondary" @click="startFresh">再练一组</button>
          <button v-if="mode === 'practice'" class="btn-secondary" @click="emit('exit')">返回练习配置</button>
          <button v-else class="btn-secondary" @click="emit('exit')">{{ mode === 'mistakes' ? '返回错题本' : '返回收藏' }}</button>
          <button class="btn-text" @click="emit('refresh')">刷新题目列表</button>
        </div>
      </article>
    </Transition>
  </section>
</template>

<style scoped>
.quiz { display: block; }
.quiz-top { display: flex; align-items: baseline; justify-content: space-between; gap: 10px; margin: 2px 2px 8px; }
.quiz-count { font-size: 15.5px; font-weight: 700; color: var(--green-800); font-variant-numeric: tabular-nums; }
.quiz-stat { font-size: 13px; color: var(--muted); font-variant-numeric: tabular-nums; }
.track { height: 6px; border-radius: 99px; background: #e1ebe6; overflow: hidden; margin-bottom: 16px; }
.track > div { height: 100%; border-radius: 99px; background: linear-gradient(90deg, var(--green-600), var(--green-700)); transition: width 0.28s cubic-bezier(0.3, 0.7, 0.3, 1); }

.q-card { padding: 18px 18px 16px; }
.q-head { display: flex; align-items: center; justify-content: space-between; gap: 10px; }
.fav { min-height: 36px; padding: 0 10px; border-radius: 999px; font-size: 13.5px; font-weight: 600; color: var(--muted); transition: background 0.16s, color 0.16s; }
.fav:hover { background: var(--surface-2); }
.fav.on { color: #b3660a; background: var(--orange-100); }
.q-prompt { margin: 14px 0 18px; font-size: 20px; line-height: 1.6; font-weight: 700; letter-spacing: 0.1px; overflow-wrap: anywhere; }
.q-prompt :deep(sup), .q-prompt :deep(sub) { font-size: 0.72em; }

.opts { display: flex; flex-direction: column; gap: 10px; }
.opt { display: flex; align-items: center; gap: 12px; width: 100%; min-height: 56px; padding: 10px 13px; border-radius: 15px; background: #fff; border: 1.5px solid var(--line); text-align: left; font-size: 17px; line-height: 1.45; color: var(--ink); transition: border-color 0.16s, background 0.16s, box-shadow 0.16s, transform 0.1s; }
.opt:hover:not(:disabled) { border-color: #b9cdc5; background: #fbfdfc; }
.opt:active:not(:disabled) { transform: scale(0.992); }
.opt:disabled { cursor: default; }
.letter { flex: none; width: 32px; height: 32px; border-radius: 10px; background: #eef4f1; color: var(--ink-2); display: grid; place-items: center; font-size: 15px; font-weight: 700; transition: background 0.16s, color 0.16s; }
.opt-text { flex: 1; min-width: 0; overflow-wrap: anywhere; }
.opt.selected { border-color: var(--blue-600); background: var(--blue-50); color: #1f4a9c; box-shadow: 0 0 0 3px rgba(58, 110, 214, 0.12); }
.opt.selected .letter { background: var(--blue-600); color: #fff; }
.opt.right { border-color: var(--green-600); background: var(--ok-bg); color: #085a45; }
.opt.right .letter { background: var(--green-600); color: #fff; }
.opt.wrong { border-color: var(--red-600); background: var(--red-50); color: #8f2f1c; }
.opt.wrong .letter { background: var(--red-600); color: #fff; }
.opt.dim { opacity: 0.6; }
.verdict { flex: none; font-size: 13px; font-weight: 700; white-space: nowrap; }
.right-v { color: var(--ok); }
.wrong-v { color: var(--red-600); }

.analysis { margin-top: 16px; padding: 14px 15px; border-radius: 15px; background: var(--surface-2); border: 1px solid var(--line); }
.analysis.is-ok { background: #f0faf5; border-color: #c9ecd9; }
.analysis.is-bad { background: #fff7f2; border-color: #f6d9cc; }
.analysis-title { display: flex; align-items: center; gap: 8px; font-size: 15.5px; font-weight: 700; color: var(--green-800); }
.analysis.is-bad .analysis-title { color: #a33a22; }
.analysis-title .dot { width: 9px; height: 9px; border-radius: 50%; background: currentColor; flex: none; }
.analysis-text { margin-top: 7px; font-size: 15.5px; line-height: 1.7; color: var(--ink); overflow-wrap: anywhere; }
.note { margin-top: 12px; padding-top: 11px; border-top: 1px dashed var(--line-strong); }
.note-label { display: inline-block; font-size: 12px; font-weight: 700; letter-spacing: 0.06em; color: var(--green-700); background: var(--green-50); padding: 2px 8px; border-radius: 6px; }
.note p { margin-top: 6px; font-size: 14.5px; line-height: 1.65; color: var(--ink-2); overflow-wrap: anywhere; }

.error { margin-top: 12px; display: flex; flex-wrap: wrap; align-items: center; gap: 4px; padding: 10px 12px; border-radius: 12px; background: var(--red-50); color: #8f2f1c; font-size: 14.5px; }
.submit-btn { margin-top: 16px; }
.hint { margin-top: 8px; text-align: center; font-size: 13px; color: var(--muted); }

.done-card { padding: 28px 20px 22px; text-align: center; }
.score-ring { --p: 0%; width: 132px; height: 132px; margin: 0 auto 16px; border-radius: 50%; display: grid; place-items: center; background: conic-gradient(var(--orange-500) var(--p), #e8efeb 0); }
.score-inner { width: 108px; height: 108px; border-radius: 50%; background: #fff; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 1px; box-shadow: inset 0 0 0 1px var(--line); }
.score-inner b { font-size: 32px; line-height: 1.1; font-weight: 800; color: var(--ink); font-variant-numeric: tabular-nums; }
.score-inner b small { font-size: 15px; font-weight: 700; margin-left: 1px; color: var(--muted); }
.score-inner span { font-size: 12px; color: var(--muted); }
.done-card h2 { font-size: 21px; font-weight: 800; }
.done-line { margin-top: 8px; font-size: 15.5px; color: var(--ink-2); }
.done-line b { color: var(--green-800); font-size: 17px; }
.done-sub { margin-top: 4px; font-size: 13.5px; color: var(--muted); }
.done-actions { display: flex; flex-direction: column; gap: 10px; margin-top: 20px; }

.swap-enter-active, .swap-leave-active { transition: opacity 0.16s ease, transform 0.16s ease; }
.swap-enter-from { opacity: 0; transform: translateY(8px); }
.swap-leave-to { opacity: 0; transform: translateY(-6px); }
.fade-enter-active { transition: opacity 0.22s ease, transform 0.22s ease; }
.fade-enter-from { opacity: 0; transform: translateY(6px); }
</style>
