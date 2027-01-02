<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import * as api from '../api'
import type { MistakeQuestion, PublicQuestion, Term } from '../api'
import QuizSession from './QuizSession.vue'

const props = defineProps<{
  /** 当前册别（来自首页已保存偏好）；null 表示偏好未就绪 */
  volume: { grade: number; term: Term } | null
  favoriteIds: string[]
}>()

const emit = defineEmits<{
  (e: 'toggle-favorite', q: PublicQuestion): void
  (e: 'notify', text: string): void
  (e: 'changed'): void
  (e: 'open-volume-sheet'): void
}>()

const scope = ref<'current' | 'all'>('current')
const items = ref<MistakeQuestion[]>([])
const loading = ref(false)
const loadError = ref('')
const subjectFilter = ref('')
const sessionQuestions = ref<PublicQuestion[] | null>(null)
let loadSeq = 0

const volLabel = computed(() => (props.volume ? api.volumeLabel(props.volume.grade, props.volume.term) : ''))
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

function volOf(q: MistakeQuestion): string {
  return api.volumeLabel(q.grade, q.term ?? 'up')
}

async function load() {
  const seq = ++loadSeq
  loading.value = true
  loadError.value = ''
  try {
    const useVolume = scope.value === 'current' && props.volume
    const res = await api.getMistakes(useVolume ? props.volume!.grade : undefined, useVolume ? props.volume!.term : undefined)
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
  () => [props.volume, scope.value] as const,
  ([v]) => {
    if (scope.value === 'current' && !v) return
    subjectFilter.value = ''
    load()
  },
  { immediate: true },
)

function pickSubject(s: string) {
  subjectFilter.value = s
}

function setScope(s: 'current' | 'all') {
  if (scope.value === s) return
  scope.value = s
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

      <!-- 册别行：当前册胶囊 + 当前册 / 全部 切换（P4-A） -->
      <div class="scope-row">
        <button v-if="volLabel" class="vol-chip" type="button" :aria-label="'当前册别 ' + volLabel + '，点击切换'" @click="emit('open-volume-sheet')">
          <i class="vc-badge" aria-hidden="true">{{ volLabel }}</i>
          <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m6 9 6 6 6-6" /></svg>
        </button>
        <div class="seg scope-seg" role="tablist" aria-label="错题范围">
          <button role="tab" :aria-selected="scope === 'current'" :class="{ active: scope === 'current' }" @click="setScope('current')">当前册</button>
          <button role="tab" :aria-selected="scope === 'all'" :class="{ active: scope === 'all' }" @click="setScope('all')">全部</button>
        </div>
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
        <h3>{{ items.length ? '这个学科没有错题' : scope === 'current' ? '本册暂无错题' : '还没有错题' }}</h3>
        <p>
          {{ items.length ? '切换学科看看，或者回到练习继续刷题。' : scope === 'current' ? '本册的错题会出现在这里；也可以切到「全部」查看其它册的错题。' : '练习时答错的题目会出现在这里，重练答对后自动移出。' }}
        </p>
        <div v-if="scope === 'current' && !items.length" class="actions">
          <button class="btn-secondary" type="button" @click="setScope('all')">查看全部错题</button>
        </div>
      </section>

      <template v-else>
        <ul class="mistake-list">
          <li v-for="q in filtered" :key="q.id" class="card mistake-item">
            <div class="mi-tags">
              <span class="tag">{{ q.topic }}</span>
              <span class="tag gray">{{ q.subject }}</span>
              <span class="tag vol">{{ volOf(q) }}</span>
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

.scope-row { display: flex; align-items: center; gap: 9px; }
.vol-chip {
  display: inline-flex; align-items: center; gap: 5px; min-height: 42px; padding: 4px 10px 4px 5px;
  border-radius: 14px; background: #fff; border: 1px solid var(--line); flex: none;
}
.vc-badge {
  font-style: normal; min-width: 32px; min-height: 32px; padding: 0 6px; border-radius: 11px;
  display: grid; place-items: center; background: #0b5c46; color: #fff; font-size: 12.5px; font-weight: 800;
}
.vol-chip svg { color: var(--muted); }
.scope-seg { flex: 1; min-width: 0; }

.subject-chips { margin-top: 12px; }
.mistake-list { list-style: none; margin: 14px 0 0; padding: 0; display: flex; flex-direction: column; gap: 12px; }
.mistake-item { padding: 15px 16px 8px; }
.mi-tags { display: flex; align-items: center; flex-wrap: wrap; gap: 6px; }
.tag.vol { background: #fdeeda; color: #b3660a; }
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
