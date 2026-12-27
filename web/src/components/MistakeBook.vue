<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import * as api from '../api'
import type { MetaResponse, MistakeQuestion, PublicQuestion } from '../api'
import QuizSession from './QuizSession.vue'

const props = defineProps<{
  meta: MetaResponse | null
  favoriteIds: string[]
}>()

const emit = defineEmits<{
  (e: 'toggle-favorite', q: PublicQuestion): void
  (e: 'notify', text: string): void
  (e: 'changed'): void
}>()

const grade = ref(7)
const items = ref<MistakeQuestion[]>([])
const loading = ref(false)
const loadError = ref('')
const subjectFilter = ref('')
const sessionQuestions = ref<PublicQuestion[] | null>(null)
let loadSeq = 0

const gradeLabels = ['七', '八', '九']
const grades = computed(() => props.meta?.grades ?? [])
const subjectOptions = computed(() => {
  const list: { subject: string; count: number }[] = []
  for (const it of items.value) {
    const hit = list.find((x) => x.subject === it.subject)
    if (hit) hit.count += 1
    else list.push({ subject: it.subject, count: 1 })
  }
  return list
})
const filtered = computed(() => (subjectFilter.value ? items.value.filter((x) => x.subject === subjectFilter.value) : items.value))

async function load() {
  const seq = ++loadSeq
  loading.value = true
  loadError.value = ''
  try {
    const res = await api.getMistakes(grade.value)
    if (seq !== loadSeq) return
    items.value = res.items
    if (subjectFilter.value && !res.items.some((x) => x.subject === subjectFilter.value)) subjectFilter.value = ''
  } catch (e) {
    if (seq === loadSeq) loadError.value = (e as Error).message || '加载失败'
  } finally {
    if (seq === loadSeq) loading.value = false
  }
}

watch(
  () => props.meta,
  (m) => {
    if (!m) return
    const avail = m.grades.map((g) => g.grade)
    if (avail.length && !avail.includes(grade.value)) grade.value = avail.includes(7) ? 7 : avail[0]
    load()
  },
  { immediate: true },
)

function pickGrade(g: number) {
  if (g === grade.value) return
  grade.value = g
  subjectFilter.value = ''
  load()
}

function pickSubject(s: string) {
  subjectFilter.value = s
}

function startSession() {
  if (!filtered.value.length) return
  sessionQuestions.value = filtered.value.map((x) => ({ ...x }))
}

function exitSession() {
  sessionQuestions.value = null
  load()
  emit('changed')
}

function onAnswered(q: PublicQuestion, correct: boolean) {
  if (correct) {
    items.value = items.value.filter((x) => x.id !== q.id)
  } else {
    items.value = items.value.map((x) => (x.id === q.id ? { ...x, wrongCount: x.wrongCount + 1 } : x))
  }
  emit('changed')
}

async function refreshFromServer() {
  await load()
  if (sessionQuestions.value) {
    sessionQuestions.value = filtered.value.length ? filtered.value.map((x) => ({ ...x })) : null
  }
}

async function removeOne(q: MistakeQuestion) {
  try {
    await api.removeMistake(q.id)
    items.value = items.value.filter((x) => x.id !== q.id)
    emit('notify', '已移出错题本')
    emit('changed')
  } catch (e) {
    emit('notify', (e as Error).message || '移除失败，请重试')
  }
}
</script>

<template>
  <div class="mistakes">
    <!-- 重练中 -->
    <template v-if="sessionQuestions">
      <div class="session-head">
        <button class="back" @click="exitSession">← 返回错题本</button>
        <span class="tag warm">{{ subjectFilter || '全部学科' }} · 共 {{ sessionQuestions.length }} 题</span>
      </div>
      <QuizSession
        :questions="sessionQuestions"
        :favorite-ids="favoriteIds"
        mode="mistakes"
        @toggle-favorite="emit('toggle-favorite', $event)"
        @answered="onAnswered"
        @exit="exitSession"
        @refresh="refreshFromServer"
      />
    </template>

    <!-- 错题列表 -->
    <template v-else>
      <div class="page-head">
        <h2>错题本</h2>
        <p>答错的题会自动收进来；重练时答对就移出，也可以手动移除。</p>
      </div>

      <div class="seg" role="tablist" aria-label="年级">
        <button
          v-for="g in [7, 8, 9]"
          :key="g"
          role="tab"
          :aria-selected="grade === g"
          :class="{ active: grade === g }"
          :disabled="!grades.some((x) => x.grade === g)"
          @click="pickGrade(g)"
        >
          {{ gradeLabels[g - 7] }}年级
        </button>
      </div>

      <div v-if="subjectOptions.length" class="chips subject-chips" role="tablist" aria-label="按学科筛选">
        <button class="chip" :class="{ active: subjectFilter === '' }" @click="pickSubject('')">全部<span class="n">{{ items.length }}</span></button>
        <button
          v-for="s in subjectOptions"
          :key="s.subject"
          class="chip"
          :class="{ active: subjectFilter === s.subject }"
          @click="pickSubject(s.subject)"
        >
          {{ s.subject }}<span class="n">{{ s.count }}</span>
        </button>
      </div>

      <section v-if="loading && !items.length" class="loading"><span class="spinner"></span>正在加载错题…</section>

      <section v-else-if="loadError" class="state">
        <div class="ico warm" aria-hidden="true">!</div>
        <h3>错题加载失败</h3>
        <p>{{ loadError }}</p>
        <div class="actions"><button class="btn-secondary" @click="load">重试</button></div>
      </section>

      <section v-else-if="!filtered.length" class="state">
        <div class="ico" aria-hidden="true">
          <svg width="28" height="28" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M5 4.5A1.5 1.5 0 0 1 6.5 3h11A1.5 1.5 0 0 1 19 4.5V21l-7-4-7 4z" /><path d="m9 9 6 6M15 9l-6 6" /></svg>
        </div>
        <h3>{{ items.length ? '这个学科没有错题' : '这个年级还没有错题' }}</h3>
        <p>{{ items.length ? '切换学科看看，或者回到练习继续刷题。' : '练习时答错的题目会出现在这里，重练答对后自动移出。' }}</p>
      </section>

      <template v-else>
        <ul class="mistake-list">
          <li v-for="q in filtered" :key="q.id" class="card mistake-item">
            <div class="mi-tags">
              <span class="tag">{{ q.topic }}</span>
              <span class="tag gray">{{ q.subject }}</span>
              <span v-if="q.wrongCount > 1" class="wrong-times">错过 {{ q.wrongCount }} 次</span>
            </div>
            <p class="mi-prompt">{{ q.prompt }}</p>
            <div class="mi-foot">
              <button class="btn-text remove" @click="removeOne(q)">移除</button>
            </div>
          </li>
        </ul>
        <div class="start-bar">
          <button class="btn-primary" :disabled="!filtered.length" @click="startSession">开始重练（{{ filtered.length }} 题）</button>
        </div>
      </template>
    </template>
  </div>
</template>

<style scoped>
.mistakes { display: block; }
.page-head { margin: 2px 2px 14px; }
.page-head h2 { font-size: 22px; font-weight: 800; letter-spacing: 0.2px; }
.page-head p { margin-top: 4px; font-size: 14px; color: var(--muted); }
.subject-chips { margin-top: 12px; }
.mistake-list { list-style: none; margin: 14px 0 0; padding: 0; display: flex; flex-direction: column; gap: 12px; }
.mistake-item { padding: 15px 16px 8px; }
.mi-tags { display: flex; align-items: center; flex-wrap: wrap; gap: 6px; }
.wrong-times { margin-left: auto; font-size: 12.5px; font-weight: 600; color: var(--red-600); background: var(--red-50); padding: 2px 9px; border-radius: 999px; white-space: nowrap; }
.mi-prompt { margin-top: 9px; font-size: 16px; line-height: 1.6; font-weight: 600; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; overflow-wrap: anywhere; }
.mi-foot { display: flex; justify-content: flex-end; margin-top: 2px; }
.remove { color: var(--muted); font-size: 13.5px; }
.remove:hover { color: var(--red-600); background: var(--red-50); }
.start-bar { position: sticky; bottom: calc(var(--tabbar-h) + env(safe-area-inset-bottom, 0px) + 10px); margin-top: 16px; padding: 10px; border-radius: 22px; background: rgba(247, 250, 248, 0.86); backdrop-filter: blur(10px); -webkit-backdrop-filter: blur(10px); }
.session-head { display: flex; align-items: center; justify-content: space-between; gap: 10px; margin: 0 2px 12px; }
.back { min-height: 40px; padding: 0 10px 0 4px; border-radius: 10px; font-size: 14.5px; font-weight: 600; color: var(--green-800); }
.back:hover { background: var(--green-50); }
</style>
