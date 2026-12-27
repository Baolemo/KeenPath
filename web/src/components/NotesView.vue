<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import * as api from '../api'
import type { MetaResponse, NoteItem } from '../api'

const props = defineProps<{ meta: MetaResponse | null }>()

const grade = ref(7)
const subjectFilter = ref('')
const items = ref<NoteItem[]>([])
const loading = ref(false)
const loadError = ref('')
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
    const res = await api.getNotes(grade.value)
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
</script>

<template>
  <div class="notes">
    <div class="page-head">
      <h2>知识点速记</h2>
      <p>按知识点整理的复习提示，和每道题解析下方的速记对应。</p>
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
      <button class="chip" :class="{ active: subjectFilter === '' }" @click="subjectFilter = ''">全部<span class="n">{{ items.length }}</span></button>
      <button
        v-for="s in subjectOptions"
        :key="s.subject"
        class="chip"
        :class="{ active: subjectFilter === s.subject }"
        @click="subjectFilter = s.subject"
      >
        {{ s.subject }}<span class="n">{{ s.count }}</span>
      </button>
    </div>

    <section v-if="loading && !items.length" class="loading"><span class="spinner"></span>正在加载速记…</section>

    <section v-else-if="loadError" class="state">
      <div class="ico warm" aria-hidden="true">!</div>
      <h3>速记加载失败</h3>
      <p>{{ loadError }}</p>
      <div class="actions"><button class="btn-secondary" @click="load">重试</button></div>
    </section>

    <section v-else-if="!filtered.length" class="state">
      <div class="ico" aria-hidden="true">
        <svg width="28" height="28" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M5 4.5h9a3 3 0 0 1 3 3V21H8a3 3 0 0 1-3-3z" /><path d="M17 7.5h2a2 2 0 0 1 2 2V21" /><path d="M9 9.5h5M9 13h5" /></svg>
      </div>
      <h3>这个年级暂时没有速记</h3>
      <p>换个年级看看，或者等题库上架更多知识点。</p>
    </section>

    <ul v-else class="note-list">
      <li v-for="(n, i) in filtered" :key="i" class="card note-item">
        <div class="ni-head">
          <span class="tag">{{ n.topic }}</span>
          <span class="ni-subject">{{ n.subject }}</span>
        </div>
        <p class="ni-text">{{ n.note }}</p>
      </li>
    </ul>
  </div>
</template>

<style scoped>
.notes { display: block; }
.page-head { margin: 2px 2px 14px; }
.page-head h2 { font-size: 22px; font-weight: 800; letter-spacing: 0.2px; }
.page-head p { margin-top: 4px; font-size: 14px; color: var(--muted); }
.subject-chips { margin-top: 12px; }
.note-list { list-style: none; margin: 14px 0 0; padding: 0; display: flex; flex-direction: column; gap: 11px; }
.note-item { padding: 14px 16px 15px; border-left: 4px solid var(--orange-500); border-radius: 16px; }
.ni-head { display: flex; align-items: center; justify-content: space-between; gap: 8px; }
.ni-subject { font-size: 12.5px; color: var(--muted); font-weight: 600; white-space: nowrap; }
.ni-text { margin-top: 8px; font-size: 15.5px; line-height: 1.7; color: var(--ink); overflow-wrap: anywhere; }
</style>
