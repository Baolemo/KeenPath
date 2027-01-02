<script setup lang="ts">
import { computed, ref } from 'vue'
import * as api from '../api'
import type { PracticeSession, PublicQuestion, SessionAnswerResult, SessionQuestion } from '../api'

const props = defineProps<{
  /** 已从后端恢复的会话（题序冻结、只含学生可见字段） */
  session: PracticeSession
  favoriteIds: string[]
}>()

const emit = defineEmits<{
  (e: 'toggle-favorite', q: PublicQuestion): void
  (e: 'answered', progress: { answered: number; total: number; completed: boolean }): void
  (e: 'exit'): void
  (e: 'completed', sessionId: string): void
  (e: 'abandoned'): void
  (e: 'notify', text: string): void
}>()

const GRADE_NAME: Record<number, string> = { 7: '七年级', 8: '八年级', 9: '九年级' }

const questions = ref<SessionQuestion[]>(props.session.questions.map((q) => ({ ...q })))
const total = questions.value.length
const answeredCount = ref(props.session.answered)
const serverCompleted = ref(props.session.status === 'completed')

// 每道已提交题的判定结果（只用于答题卡状态，不重复展示解析）
// 缺陷 ④ 修复：续练恢复时从后端回传的 isCorrect 初始化，答题卡按对错着色而不是全灰
const outcomes = ref<Record<number, boolean>>(
  Object.fromEntries(
    props.session.questions
      .filter((x) => x.answered && typeof x.isCorrect === 'boolean')
      .map((x) => [x.seq, x.isCorrect as boolean]),
  ),
)

// 续练时定位到第一道未提交的题（与后端 currentSeq 一致）
function firstUnanswered(): number {
  const i = questions.value.findIndex((x) => !x.answered)
  return i >= 0 ? i : Math.max(0, questions.value.length - 1)
}
const idx = ref(firstUnanswered())
const selected = ref<string | null>(null)
const result = ref<SessionAnswerResult | null>(null)
const submitting = ref(false)
const abandoning = ref(false)
const errorMsg = ref('')
/** 题目被下架 / 改版 / 会话已结束：本题不能继续提交，只能放弃剩余题目 */
const conflict = ref('')
let attemptId = ''
const sheetOpen = ref(false)

const q = computed<SessionQuestion | null>(() => questions.value[idx.value] ?? null)
const isFav = computed(() => !!q.value && props.favoriteIds.includes(q.value.id))
const blocked = computed(() => !!q.value && !result.value && (!!conflict.value || !q.value.available))
const gradeLabel = computed(() => GRADE_NAME[props.session.grade] ?? props.session.grade + '年级')
const volShort = computed(() => api.volumeLabel(props.session.grade, props.session.term))
const progressPct = computed(() => (total > 0 ? Math.min(100, Math.round((answeredCount.value / total) * 100)) : 0))
const remainingToAnswer = computed(() => questions.value.filter((x) => !x.answered).length)
const submitLabel = computed(() => {
  if (submitting.value) return '提交中…'
  if (result.value) {
    if (result.value.progress.completed) return '查看本次结果 →'
    return '下一题 →'
  }
  return '提交答案 →'
})

function seqText(n: number): string {
  return String(n).padStart(2, '0')
}

function choose(id: string) {
  if (result.value || submitting.value || blocked.value) return
  selected.value = id
  errorMsg.value = ''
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

function resetQuestionState() {
  selected.value = null
  result.value = null
  errorMsg.value = ''
  conflict.value = ''
  attemptId = ''
}

function goTo(index: number) {
  idx.value = index
  resetQuestionState()
  sheetOpen.value = false
  if (typeof window !== 'undefined') window.scrollTo({ top: 0 })
}

function jump(seq: number) {
  const i = questions.value.findIndex((x) => x.seq === seq)
  if (i < 0 || i === idx.value) return
  if (questions.value[i].answered) return
  goTo(i)
}

function advance() {
  if (serverCompleted.value) {
    emit('completed', props.session.id)
    return
  }
  const list = questions.value
  let next = list.findIndex((x, i) => i > idx.value && !x.answered)
  if (next < 0) next = list.findIndex((x) => !x.answered)
  if (next < 0) {
    emit('completed', props.session.id)
    return
  }
  goTo(next)
}

async function submit() {
  const cur = q.value
  if (!cur || submitting.value || abandoning.value) return
  if (result.value) {
    advance()
    return
  }
  if (blocked.value || !selected.value) return
  submitting.value = true
  errorMsg.value = ''
  // 同一次提交（含网络失败后的重试）复用同一个提交编号，后端据此幂等，不会重复记分
  if (!attemptId) attemptId = api.newAttemptId()
  try {
    const r = await api.submitSessionAnswer(props.session.id, {
      seq: cur.seq,
      optionId: selected.value,
      contentVersion: cur.contentVersion,
      clientAttemptId: attemptId,
    })
    attemptId = ''
    result.value = r
    cur.answered = true
    outcomes.value = { ...outcomes.value, [cur.seq]: r.correct }
    answeredCount.value = Math.max(answeredCount.value, r.progress.answered)
    if (r.progress.completed) serverCompleted.value = true
    emit('answered', r.progress)
  } catch (e) {
    const err = e as api.ApiError
    if (err.status === 409 || err.status === 404) {
      if (err.status === 404) {
        conflict.value = err.message || '这道题已不在本次练习中'
      } else if (err.message.includes('已结束')) {
        serverCompleted.value = true
        conflict.value = err.message
      } else if (err.message.includes('clientAttemptId')) {
        // 提交编号冲突：换一个编号后重试本题
        attemptId = ''
        errorMsg.value = '提交编号异常，请再点一次「提交答案」'
      } else {
        // 题目下架或内容版本变更：会话状态不变，但本题不能再提交
        attemptId = ''
        conflict.value = err.message || '本题已下架或更新，本次练习无法继续'
        cur.available = false
      }
    } else {
      // 网络失败 / 服务异常：保留选择和提交编号，直接重试即可
      errorMsg.value = err.message || '提交失败，请重试'
      if (err.status && err.status !== 0) attemptId = ''
    }
  } finally {
    submitting.value = false
  }
}

async function abandon() {
  if (abandoning.value) return
  abandoning.value = true
  errorMsg.value = ''
  try {
    await api.abandonPracticeSession(props.session.id)
    emit('abandoned')
  } catch (e) {
    errorMsg.value = (e as Error).message || '放弃失败，请重试'
  } finally {
    abandoning.value = false
  }
}

/** 返回：已作答的题都已保存在后端；若本次已全部答完则直接去结果页 */
function goBack() {
  if (serverCompleted.value) emit('completed', props.session.id)
  else emit('exit')
}
</script>

<template>
  <div class="focus">
    <header class="f-top">
      <button class="f-back" type="button" aria-label="退出练习，已作答的进度会保存" @click="goBack">
        <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m15 5-7 7 7 7" /></svg>
        <span>{{ volShort }}{{ session.subject }}练习</span>
      </button>
      <div class="f-meta">
        <b aria-live="polite">{{ q ? seqText(q.seq) : '—' }} <small>/ {{ seqText(total) }} 题</small></b>
        <button class="f-sheet-btn" type="button" :aria-expanded="sheetOpen ? 'true' : 'false'" @click="sheetOpen = !sheetOpen">答题卡</button>
      </div>
    </header>

    <div class="f-progress">
      <div
        class="f-track"
        role="progressbar"
        aria-label="答题进度"
        :aria-valuenow="progressPct"
        aria-valuemin="0"
        aria-valuemax="100"
      >
        <div :style="{ width: progressPct + '%' }"></div>
      </div>
      <p class="f-progress-text">已提交 <b>{{ answeredCount }}</b> / {{ total }} 题 · 还剩 {{ remainingToAnswer }} 题未答</p>
    </div>

    <!-- 答题卡：真实会话状态，已答的题只显示对错，未答的题可跳转 -->
    <section v-if="sheetOpen" class="sheet" aria-label="答题卡">
      <div class="sheet-head">
        <b>答题卡</b>
        <span>已答 {{ answeredCount }} · 未答 {{ remainingToAnswer }}</span>
      </div>
      <div class="sheet-grid">
        <button
          v-for="(item, i) in questions"
          :key="item.seq"
          type="button"
          class="sheet-no"
          :class="{
            cur: i === idx,
            ok: item.answered && outcomes[item.seq] === true,
            bad: item.answered && outcomes[item.seq] === false,
            done: item.answered,
          }"
          :disabled="item.answered"
          :aria-label="'第 ' + item.seq + ' 题' + (i === idx ? '，当前题' : item.answered ? '，已提交' : '，未作答')"
          :aria-current="i === idx ? 'true' : undefined"
          @click="jump(item.seq)"
        >
          {{ item.seq }}
        </button>
      </div>
      <p class="sheet-note">已提交的题不能重答；未作答的题可以点题号跳过去先做。</p>
    </section>

    <Transition name="f-swap" mode="out-in">
      <article v-if="q" :key="q.seq" class="q-card">
        <div class="q-tags">
          <span class="q-type">单选题</span>
          <span class="q-topic">{{ volShort }} · {{ session.subject }} · {{ q.topic }}</span>
          <button
            class="fav"
            type="button"
            :class="{ on: isFav }"
            :aria-pressed="isFav ? 'true' : 'false'"
            :aria-label="isFav ? '取消收藏本题' : '收藏本题'"
            @click="emit('toggle-favorite', q)"
          >
            <svg width="17" height="17" viewBox="0 0 24 24" :fill="isFav ? 'currentColor' : 'none'" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m12 3.5 2.6 5.3 5.9.9-4.3 4.1 1 5.8L12 16.9l-5.2 2.7 1-5.8-4.3-4.1 5.9-.9z" /></svg>
            <span>{{ isFav ? '已收藏' : '收藏' }}</span>
          </button>
        </div>

        <h1 class="q-prompt">{{ q.prompt }}</h1>

        <!-- 题目下架 / 改版：不能继续提交，只能放弃剩余题目（已答记录保留） -->
        <div v-if="blocked" class="blocked" role="alert">
          <b>这道题暂时做不了</b>
          <p>{{ conflict || '这道题在练习开始后已下架或内容有更新，本次练习无法继续作答。' }}</p>
          <p class="blocked-sub">已提交的 {{ answeredCount }} 题已保存并计入学习记录；放弃后，本次未作答的 {{ remainingToAnswer }} 题不会计分。</p>
          <button class="btn-primary" type="button" :disabled="abandoning" @click="abandon">
            {{ abandoning ? '处理中…' : '放弃剩余题目并返回首页' }}
          </button>
          <p v-if="errorMsg" class="f-error" role="alert">{{ errorMsg }}</p>
        </div>

        <template v-else>
          <div class="opts" role="group" aria-label="选项">
            <button
              v-for="(c, i) in q.choices"
              :key="c.id"
              type="button"
              class="opt"
              :class="optClass(c.id)"
              :disabled="!!result || submitting"
              :aria-pressed="selected === c.id ? 'true' : 'false'"
              @click="choose(c.id)"
            >
              <span class="dot" aria-hidden="true">
                <svg v-if="result && c.id === result.answerOptionId" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3.2" stroke-linecap="round" stroke-linejoin="round"><path d="m5 12.5 4.5 4.5L19 7.5" /></svg>
                <svg v-else-if="result && c.id === result.chosenOptionId" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3.2" stroke-linecap="round" stroke-linejoin="round"><path d="M6 6l12 12M18 6 6 18" /></svg>
                <span v-else>{{ 'ABCD'[i] }}</span>
              </span>
              <span class="opt-text">{{ c.text }}</span>
              <span v-if="result && c.id === result.answerOptionId" class="verdict right-v">✓ 正确答案</span>
              <span v-else-if="result && c.id === result.chosenOptionId" class="verdict wrong-v">× 你的选择</span>
            </button>
          </div>
          <p v-if="!result" class="f-hint">提交前可以改选，提交后查看解析</p>

          <Transition name="f-fade">
            <div v-if="result" class="analysis" :class="result.correct ? 'is-ok' : 'is-bad'" aria-live="polite">
              <p class="analysis-title">
                <span class="a-ico" aria-hidden="true">{{ result.correct ? '✓' : '×' }}</span>
                {{ result.correct ? '回答正确' : '回答错误，已加入错题本' }}
              </p>
              <p class="analysis-text">{{ result.explanation }}</p>
              <div class="note">
                <span class="note-label">知识点速记 · {{ q.topic }}</span>
                <p>{{ result.studyNote }}</p>
              </div>
            </div>
          </Transition>

          <p v-if="errorMsg" class="f-error" role="alert">
            {{ errorMsg }}
            <span v-if="!errorMsg.includes('编号')" class="f-error-tip">已保留你的选择，再点一次即可重试。</span>
          </p>
        </template>
      </article>
    </Transition>

    <div v-if="!blocked" class="f-foot">
      <button
        class="btn-primary f-submit"
        type="button"
        :disabled="(!result && (!selected || !q)) || submitting"
        @click="submit"
      >
        {{ submitLabel }}
      </button>
    </div>
  </div>
</template>

<style scoped>
.focus { display: block; padding-top: 2px; }

.f-top { display: flex; align-items: center; justify-content: space-between; gap: 8px; padding: 8px 0 6px; }
.f-back {
  display: inline-flex; align-items: center; gap: 2px; min-height: 44px; padding: 0 8px 0 2px; border-radius: 12px;
  font-size: 15.5px; font-weight: 800; color: #142F30;
}
.f-back:hover { background: var(--green-50); }
.f-back svg { flex: none; }
.f-meta { display: flex; align-items: center; gap: 8px; }
.f-meta b { font-size: 15.5px; font-weight: 800; color: #006C58; font-variant-numeric: tabular-nums; }
.f-meta b small { font-size: 12.5px; font-weight: 600; color: var(--muted); }
.f-sheet-btn {
  min-height: 36px; padding: 0 12px; border-radius: 999px; background: #fff; border: 1px solid var(--line-strong);
  font-size: 12.5px; font-weight: 700; color: #006C58;
}
.f-sheet-btn[aria-expanded="true"] { background: #eef9f4; border-color: #006C58; }

.f-progress { margin: 2px 0 12px; }
.f-track { height: 7px; border-radius: 99px; background: #e1ebe6; overflow: hidden; }
.f-track > div { height: 100%; border-radius: 99px; background: linear-gradient(90deg, #0a8f74, #006C58); transition: width 0.3s cubic-bezier(0.3, 0.7, 0.3, 1); }
.f-progress-text { margin-top: 6px; font-size: 12px; color: var(--muted); font-variant-numeric: tabular-nums; }
.f-progress-text b { color: #006C58; }

.sheet { margin-bottom: 12px; padding: 12px; border-radius: 18px; background: #fff; border: 1px solid var(--line); box-shadow: 0 12px 26px -22px rgba(18, 51, 44, 0.45); }
.sheet-head { display: flex; align-items: baseline; justify-content: space-between; gap: 8px; }
.sheet-head b { font-size: 14px; font-weight: 800; }
.sheet-head span { font-size: 12px; color: var(--muted); font-variant-numeric: tabular-nums; }
.sheet-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(40px, 1fr)); gap: 8px; margin-top: 10px; }
.sheet-no {
  min-height: 40px; border-radius: 12px; background: #f4f8f6; border: 1.5px solid transparent;
  font-size: 14px; font-weight: 700; color: var(--ink-2); font-variant-numeric: tabular-nums;
}
.sheet-no:disabled { cursor: default; opacity: 1; }
.sheet-no.done.ok { background: #e7f8f1; color: #085a45; }
.sheet-no.done.bad { background: #fff0ea; color: #a33a22; }
.sheet-no.cur { border-color: #386BC2; background: #eef4ff; color: #1f4a9c; }
.sheet-note { margin-top: 9px; font-size: 12px; color: var(--muted); line-height: 1.55; }

.q-card { padding: 2px 0 0; }
.q-tags { display: flex; align-items: center; flex-wrap: wrap; gap: 6px; }
.q-type { display: inline-flex; align-items: center; min-height: 26px; padding: 2px 10px; border-radius: 8px; background: #142F30; color: #fff; font-size: 12px; font-weight: 700; }
.q-topic { display: inline-flex; align-items: center; min-height: 26px; padding: 2px 10px; border-radius: 8px; background: #D6F2E5; color: #085a45; font-size: 12px; font-weight: 700; }
.fav {
  margin-left: auto; display: inline-flex; align-items: center; gap: 4px; min-height: 40px; padding: 0 10px; border-radius: 999px;
  font-size: 13px; font-weight: 700; color: var(--muted); transition: background 0.16s, color 0.16s;
}
.fav:hover { background: var(--surface-2); }
.fav.on { color: #b3660a; background: var(--orange-100); }

.q-prompt { margin: 16px 2px 18px; font-size: 21px; line-height: 1.62; font-weight: 800; letter-spacing: 0.1px; color: #142F30; overflow-wrap: anywhere; }
.q-prompt :deep(sup), .q-prompt :deep(sub) { font-size: 0.72em; }

.opts { display: flex; flex-direction: column; gap: 10px; }
.opt {
  display: flex; align-items: center; gap: 12px; width: 100%; min-height: 58px; padding: 10px 13px; border-radius: 16px;
  background: #fff; border: 1.5px solid var(--line); text-align: left; font-size: 17px; line-height: 1.45; color: #142F30;
  transition: border-color 0.16s, background 0.16s, box-shadow 0.16s, transform 0.1s;
}
.opt:hover:not(:disabled) { border-color: #b9cdc5; background: #fbfdfc; }
.opt:active:not(:disabled) { transform: scale(0.992); }
.opt:disabled { cursor: default; }
.dot {
  flex: none; width: 32px; height: 32px; border-radius: 50%; background: #eef4f1; color: var(--ink-2);
  display: grid; place-items: center; font-size: 14.5px; font-weight: 800; transition: background 0.16s, color 0.16s;
}
.opt-text { flex: 1; min-width: 0; overflow-wrap: anywhere; }
.opt.selected { border-color: #386BC2; background: #eef4ff; color: #1f4a9c; box-shadow: 0 0 0 3px rgba(56, 107, 194, 0.14); }
.opt.selected .dot { background: #386BC2; color: #fff; }
.opt.right { border-color: #0a8f74; background: #e7f8f1; color: #085a45; }
.opt.right .dot { background: #006C58; color: #fff; }
.opt.wrong { border-color: #CA5036; background: #fff0ea; color: #8f2f1c; }
.opt.wrong .dot { background: #CA5036; color: #fff; }
.opt.dim { opacity: 0.58; }
.verdict { flex: none; font-size: 12.5px; font-weight: 800; white-space: nowrap; }
.right-v { color: #006C58; }
.wrong-v { color: #b23c25; }

.f-hint { margin-top: 12px; text-align: center; font-size: 12.5px; color: var(--muted); }

.analysis { margin-top: 16px; padding: 14px 15px; border-radius: 16px; background: var(--surface-2); border: 1px solid var(--line); }
.analysis.is-ok { background: #f0faf5; border-color: #c9ecd9; }
.analysis.is-bad { background: #fff7f2; border-color: #f6d9cc; }
.analysis-title { display: flex; align-items: center; gap: 8px; font-size: 15.5px; font-weight: 800; color: #006C58; }
.analysis.is-bad .analysis-title { color: #a33a22; }
.a-ico { width: 22px; height: 22px; border-radius: 50%; flex: none; display: grid; place-items: center; color: #fff; font-size: 13px; font-weight: 800; line-height: 1; }
.analysis.is-ok .a-ico { background: #006C58; }
.analysis.is-bad .a-ico { background: #CA5036; }
.analysis-text { margin-top: 8px; font-size: 15.5px; line-height: 1.72; color: #142F30; overflow-wrap: anywhere; }
.note { margin-top: 12px; padding-top: 11px; border-top: 1px dashed var(--line-strong); }
.note-label { display: inline-block; font-size: 12px; font-weight: 800; letter-spacing: 0.04em; color: #006C58; background: #D6F2E5; padding: 2px 8px; border-radius: 6px; }
.note p { margin-top: 6px; font-size: 14.5px; line-height: 1.65; color: var(--ink-2); overflow-wrap: anywhere; }

.f-error { margin-top: 12px; padding: 10px 12px; border-radius: 12px; background: var(--red-50); color: #8f2f1c; font-size: 14px; line-height: 1.55; }
.f-error-tip { display: block; font-size: 12.5px; opacity: 0.85; }

.blocked { padding: 14px 14px 15px; border-radius: 16px; background: #fff7f2; border: 1px solid #f6d9cc; }
.blocked b { display: block; font-size: 16px; font-weight: 800; color: #a33a22; }
.blocked p { margin-top: 6px; font-size: 14px; line-height: 1.65; color: #5e3a2d; overflow-wrap: anywhere; }
.blocked .blocked-sub { font-size: 12.5px; color: #7a5a4e; }
.blocked .btn-primary { margin-top: 12px; }

.f-foot {
  position: sticky; bottom: 0; z-index: 6; margin: 18px -16px 0;
  padding: 10px 16px calc(12px + env(safe-area-inset-bottom, 0px));
  background: linear-gradient(to top, var(--page) 74%, rgba(247, 250, 248, 0));
}
.f-submit { display: flex; margin: 0 auto; max-width: 420px; }

.f-swap-enter-active, .f-swap-leave-active { transition: opacity 0.15s ease, transform 0.15s ease; }
.f-swap-enter-from { opacity: 0; transform: translateY(8px); }
.f-swap-leave-to { opacity: 0; transform: translateY(-6px); }
.f-fade-enter-active { transition: opacity 0.22s ease, transform 0.22s ease; }
.f-fade-enter-from { opacity: 0; transform: translateY(6px); }
</style>
