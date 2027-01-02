<script setup lang="ts">
import { computed } from 'vue'
import * as api from '../api'
import type { PublicQuestion, SessionResult, SessionWrongItem } from '../api'

const props = defineProps<{
  result: SessionResult
}>()

const emit = defineEmits<{
  (e: 'retry-wrong', questions: PublicQuestion[]): void
  (e: 'retry-group', payload: { grade: number; subject: string; topics: string[]; count: number }): void
  (e: 'home'): void
}>()

const GRADE_NAME: Record<number, string> = { 7: '七年级', 8: '八年级', 9: '九年级' }
const gradeLabel = computed(() => GRADE_NAME[props.result.grade] ?? props.result.grade + '年级')
const volShort = computed(() => api.volumeLabel(props.result.grade, (props.result as { term?: string }).term ?? 'up'))
const accuracyPct = computed(() => Math.round(props.result.accuracy * 100))
const incomplete = computed(() => props.result.answered < props.result.total)
const elapsedText = computed(() => {
  const s = Math.max(0, props.result.elapsedSeconds)
  if (s < 60) return s + ' 秒'
  const m = Math.floor(s / 60)
  const r = s % 60
  return r ? m + ' 分 ' + r + ' 秒' : m + ' 分钟'
})
const headline = computed(() => {
  if (!props.result.answered) return '本次练习没有作答记录'
  if (props.result.accuracy >= 1) return '全部答对，太棒了！'
  if (props.result.accuracy >= 0.8) return '完成得不错，继续保持'
  if (props.result.accuracy >= 0.6) return '基础还可以，错题再巩固一下'
  return '别着急，先把错题弄懂'
})
const topicText = computed(() => {
  const t = props.result.topics
  return t.length ? t.join('、') : '全部知识点'
})

function topicState(t: { total: number; correct: number; wrong: number; unanswered: number }): { text: string; tone: 'ok' | 'warn' | 'bad' | 'idle' } {
  if (!t.correct && !t.wrong && t.unanswered) return { text: '未作答', tone: 'idle' }
  if (t.wrong > 0) return { text: '错 ' + t.wrong + ' 题待巩固', tone: 'bad' }
  if (t.unanswered > 0) return { text: t.unanswered + ' 题未作答', tone: 'warn' }
  return { text: '已掌握', tone: 'ok' }
}

/** 错题重练：用错题列表进入原有单题练习流程（/api/attempts，逐题提交、答对自动移出错题本） */
function retryWrong() {
  const list: PublicQuestion[] = props.result.wrongItems.map((w) => ({
    id: w.questionId,
    grade: props.result.grade,
    subject: props.result.subject,
    topic: w.topic,
    prompt: w.prompt,
    choices: w.choices,
    contentVersion: w.contentVersion,
  }))
  if (list.length) emit('retry-wrong', list)
}

function choiceLetter(item: SessionWrongItem, i: number): string {
  return 'ABCD'[i] ?? String(i + 1)
}
</script>

<template>
  <div class="result">
    <header class="r-head">
      <span class="r-tag">练习结果</span>
      <h1>{{ headline }}</h1>
      <p>{{ volShort }} · {{ result.subject }} · {{ topicText }}</p>
    </header>

    <div v-if="incomplete" class="r-banner" role="status">
      本次练习没有全部完成：已答 {{ result.answered }} 题，未答 {{ result.unanswered }} 题（未作答的题不计入对错）。
    </div>

    <section class="r-hero" aria-label="本次练习概况">
      <div class="r-ring" role="img" :aria-label="'正确率 ' + (result.answered ? accuracyPct + '%' : '暂无')">
        <svg viewBox="0 0 92 92" aria-hidden="true">
          <circle cx="46" cy="46" r="38" fill="none" stroke="rgba(255,255,255,.2)" stroke-width="9" />
          <circle
            cx="46" cy="46" r="38" fill="none" stroke="#FFAB43" stroke-width="9" stroke-linecap="round"
            :stroke-dasharray="(2 * Math.PI * 38 * (result.answered ? result.accuracy : 0)).toFixed(1) + ' 238.8'"
            transform="rotate(-90 46 46)"
          />
        </svg>
        <span>
          <b>{{ result.answered ? accuracyPct : '—' }}<small v-if="result.answered">%</small></b>
          <i>正确率</i>
        </span>
      </div>
      <div class="r-nums">
        <div><b>{{ result.total }}</b><span>本次题量</span></div>
        <div><b class="ok">{{ result.correct }}</b><span>答对</span></div>
        <div><b class="bad">{{ result.wrong }}</b><span>答错</span></div>
        <div><b>{{ elapsedText }}</b><span>实际用时</span></div>
      </div>
    </section>

    <div class="sec-head">
      <h2>各知识点掌握情况</h2>
      <span>{{ result.topicStats.length }} 个知识点</span>
    </div>
    <section class="r-topics" aria-label="各知识点掌握情况">
      <div v-for="t in result.topicStats" :key="t.topic" class="t-row">
        <div class="t-top">
          <b>{{ t.topic }}</b>
          <span class="t-state" :class="'tone-' + topicState(t).tone">{{ topicState(t).text }}</span>
        </div>
        <div class="t-bar" role="img" :aria-label="t.topic + '：共 ' + t.total + ' 题，答对 ' + t.correct + ' 题，答错 ' + t.wrong + ' 题，未答 ' + t.unanswered + ' 题'">
          <i class="t-ok" :style="{ width: (t.total ? (t.correct / t.total) * 100 : 0) + '%' }"></i>
          <i class="t-bad" :style="{ width: (t.total ? (t.wrong / t.total) * 100 : 0) + '%' }"></i>
        </div>
        <p class="t-meta">
          答对 {{ t.correct }} · 答错 {{ t.wrong }} · 未答 {{ t.unanswered }} · 共 {{ t.total }} 题
        </p>
      </div>
    </section>

    <div class="sec-head">
      <h2>错题列表</h2>
      <span>{{ result.wrongItems.length }} 道</span>
    </div>
    <section v-if="!result.wrongItems.length" class="r-nowrong" aria-label="错题列表">
      <span class="r-ok-ico" aria-hidden="true">✓</span>
      <div>
        <b>{{ result.answered ? '本次没有错题' : '还没有作答记录' }}</b>
        <p>{{ result.answered ? '答错的题会自动进入错题本，这里会列出你的答案、正确答案和解析。' : '提交答案后，答错的题会在这里显示题干、你的答案、正确答案和解析。' }}</p>
      </div>
    </section>
    <ol v-else class="r-wrongs" aria-label="错题列表">
      <li v-for="w in result.wrongItems" :key="w.seq" class="w-card">
        <div class="w-head">
          <span class="w-no">第 {{ w.seq }} 题</span>
          <span class="w-topic">{{ w.topic }}</span>
        </div>
        <h3 class="w-prompt">{{ w.prompt }}</h3>
        <div class="w-opts" role="list">
          <div
            v-for="(c, i) in w.choices"
            :key="c.id"
            role="listitem"
            class="w-opt"
            :class="{ right: c.id === w.answerOptionId, wrong: c.id === w.chosenOptionId && c.id !== w.answerOptionId }"
          >
            <span class="w-letter">{{ choiceLetter(w, i) }}</span>
            <span class="w-text">{{ c.text }}</span>
            <span v-if="c.id === w.answerOptionId" class="w-verdict right-v">✓ 正确答案</span>
            <span v-else-if="c.id === w.chosenOptionId" class="w-verdict wrong-v">× 你的答案</span>
          </div>
        </div>
        <div class="w-analysis">
          <p><b>解析</b>{{ w.explanation }}</p>
          <p><b>速记</b>{{ w.studyNote }}</p>
        </div>
      </li>
    </ol>

    <div class="r-actions">
      <button v-if="result.wrongItems.length" class="btn-primary" type="button" @click="retryWrong">
        错题重练 · {{ result.wrongItems.length }} 题
      </button>
      <button class="btn-secondary" type="button" @click="emit('retry-group', { grade: result.grade, subject: result.subject, topics: result.topics, count: result.total })">
        再练一组 · {{ gradeLabel }}{{ result.subject }}
      </button>
      <button class="btn-secondary" type="button" @click="emit('home')">返回首页</button>
    </div>
  </div>
</template>

<style scoped>
.result { display: block; padding-top: 4px; }

.r-head { padding: 6px 2px 12px; }
.r-tag { display: inline-flex; align-items: center; min-height: 26px; padding: 2px 10px; border-radius: 8px; background: #D6F2E5; color: #085a45; font-size: 12px; font-weight: 800; }
.r-head h1 { margin-top: 8px; font-size: 23px; font-weight: 800; line-height: 1.3; color: #142F30; }
.r-head p { margin-top: 4px; font-size: 13px; color: var(--muted); overflow-wrap: anywhere; }

.r-banner { margin-bottom: 10px; padding: 10px 12px; border-radius: 14px; background: var(--orange-100); color: #7a5214; font-size: 13px; line-height: 1.6; }

.r-hero {
  display: flex; align-items: center; gap: 14px; padding: 16px 16px 16px 14px; border-radius: 22px; color: #fff;
  background: linear-gradient(135deg, #0c8468 0%, #07604f 62%, #064b3f 100%);
  box-shadow: 0 16px 30px -18px rgba(6, 90, 73, 0.75);
}
.r-ring { position: relative; width: 96px; height: 96px; flex: none; }
.r-ring svg { display: block; width: 96px; height: 96px; }
.r-ring > span { position: absolute; inset: 0; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 0; }
.r-ring b { font-size: 25px; font-weight: 800; line-height: 1.1; color: #fff; font-variant-numeric: tabular-nums; }
.r-ring b small { font-size: 13px; font-weight: 700; margin-left: 1px; color: #ffd08a; }
.r-ring i { font-style: normal; font-size: 11.5px; color: rgba(255, 255, 255, 0.78); }
.r-nums { flex: 1; min-width: 0; display: grid; grid-template-columns: 1fr 1fr; gap: 10px 8px; }
.r-nums div { min-width: 0; }
.r-nums b { display: block; font-size: 19px; font-weight: 800; line-height: 1.2; color: #fff; font-variant-numeric: tabular-nums; white-space: nowrap; }
.r-nums b.ok { color: #9ff0d2; }
.r-nums b.bad { color: #ffb8a6; }
.r-nums span { display: block; margin-top: 1px; font-size: 11.5px; color: rgba(255, 255, 255, 0.74); }

.sec-head { display: flex; align-items: baseline; justify-content: space-between; gap: 10px; margin: 18px 2px 9px; }
.sec-head h2 { font-size: 16px; font-weight: 800; color: #142F30; }
.sec-head span { font-size: 12px; color: var(--muted); font-variant-numeric: tabular-nums; }

.r-topics { display: flex; flex-direction: column; gap: 8px; }
.t-row { background: #fff; border: 1px solid var(--line); border-radius: 16px; padding: 12px 13px; }
.t-top { display: flex; align-items: center; justify-content: space-between; gap: 8px; }
.t-top b { font-size: 14.5px; font-weight: 800; color: #142F30; overflow-wrap: anywhere; }
.t-state { flex: none; font-size: 12px; font-weight: 700; padding: 2px 8px; border-radius: 999px; white-space: nowrap; }
.tone-ok { background: #e7f8f1; color: #085a45; }
.tone-bad { background: #fff0ea; color: #a33a22; }
.tone-warn { background: var(--orange-100); color: #8a5408; }
.tone-idle { background: #eef2f0; color: var(--ink-2); }
.t-bar { display: flex; height: 7px; margin-top: 9px; border-radius: 99px; background: #e9f0ec; overflow: hidden; }
.t-bar i { display: block; height: 100%; }
.t-ok { background: #0a8f74; }
.t-bad { background: #CA5036; }
.t-meta { margin-top: 6px; font-size: 12px; color: var(--muted); font-variant-numeric: tabular-nums; }

.r-nowrong { display: flex; gap: 12px; align-items: flex-start; padding: 14px; border-radius: 16px; background: #f0faf5; border: 1px solid #c9ecd9; }
.r-ok-ico { width: 34px; height: 34px; border-radius: 50%; flex: none; display: grid; place-items: center; background: #006C58; color: #fff; font-weight: 800; font-size: 16px; }
.r-nowrong b { display: block; font-size: 15px; font-weight: 800; color: #085a45; }
.r-nowrong p { margin-top: 3px; font-size: 12.5px; line-height: 1.6; color: #3d5750; }

.r-wrongs { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 10px; }
.w-card { background: #fff; border: 1px solid var(--line); border-radius: 18px; padding: 13px 13px 14px; }
.w-head { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; }
.w-no { display: inline-flex; align-items: center; min-height: 24px; padding: 1px 9px; border-radius: 8px; background: #142F30; color: #fff; font-size: 12px; font-weight: 700; font-variant-numeric: tabular-nums; }
.w-topic { display: inline-flex; align-items: center; min-height: 24px; padding: 1px 9px; border-radius: 8px; background: #D6F2E5; color: #085a45; font-size: 12px; font-weight: 700; }
.w-prompt { margin: 10px 0 10px; font-size: 16px; line-height: 1.6; font-weight: 700; color: #142F30; overflow-wrap: anywhere; }
.w-opts { display: flex; flex-direction: column; gap: 7px; }
.w-opt { display: flex; align-items: center; gap: 9px; padding: 8px 10px; border-radius: 12px; background: #f7faf8; border: 1px solid transparent; font-size: 14.5px; line-height: 1.5; color: var(--ink-2); }
.w-opt.right { background: #e7f8f1; border-color: #b7e5d2; color: #085a45; }
.w-opt.wrong { background: #fff0ea; border-color: #f3cfc3; color: #8f2f1c; }
.w-letter { width: 24px; height: 24px; border-radius: 50%; flex: none; display: grid; place-items: center; background: #e9f0ec; font-size: 12px; font-weight: 800; }
.w-opt.right .w-letter { background: #006C58; color: #fff; }
.w-opt.wrong .w-letter { background: #CA5036; color: #fff; }
.w-text { flex: 1; min-width: 0; overflow-wrap: anywhere; }
.w-verdict { flex: none; font-size: 12px; font-weight: 800; white-space: nowrap; }
.right-v { color: #006C58; }
.wrong-v { color: #b23c25; }
.w-analysis { margin-top: 10px; padding-top: 9px; border-top: 1px dashed var(--line-strong); display: flex; flex-direction: column; gap: 5px; }
.w-analysis p { font-size: 13.5px; line-height: 1.65; color: var(--ink-2); overflow-wrap: anywhere; }
.w-analysis b { display: inline-block; margin-right: 6px; padding: 0 6px; border-radius: 5px; background: #eef4f1; color: #006C58; font-size: 11.5px; font-weight: 800; }

.r-actions { display: flex; flex-direction: column; gap: 10px; margin-top: 18px; }
</style>
