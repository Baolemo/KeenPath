<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import * as api from '../api'
import type { NoteItem, Term } from '../api'

const props = defineProps<{
  /** 当前册别（来自首页已保存偏好）；null 表示偏好未就绪 */
  volume: { grade: number; term: Term } | null
}>()

const emit = defineEmits<{
  (e: 'open-volume-sheet'): void
  (e: 'notify', text: string): void
}>()

const subjectFilter = ref('')
const items = ref<NoteItem[]>([])
const loading = ref(false)
const loadError = ref('')
let loadSeq = 0

const volLabel = computed(() => (props.volume ? api.volumeLabel(props.volume.grade, props.volume.term) : ''))
const volumeReady = computed(() => !!props.volume)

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
const topicCount = computed(() => new Set(items.value.map((x) => x.grade + '|' + x.subject + '|' + x.topic)).size)

const SUBJECT_TONES = ['tone-orange', 'tone-green', 'tone-blue', 'tone-mint', 'tone-warm', 'tone-teal']
function toneOf(subject: string): string {
  let h = 0
  for (let i = 0; i < subject.length; i++) h = (h * 31 + subject.charCodeAt(i)) >>> 0
  return SUBJECT_TONES[h % SUBJECT_TONES.length]
}

async function load() {
  if (!props.volume) return
  const seq = ++loadSeq
  loading.value = true
  loadError.value = ''
  try {
    const res = await api.getNotes(props.volume.grade, undefined, props.volume.term)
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
  () => props.volume,
  (v) => {
    if (!v) return
    subjectFilter.value = ''
    load()
  },
  { immediate: true },
)
</script>

<template>
  <div class="notes">
    <div class="page-head">
      <h2>考点速记</h2>
      <p>按知识点整理的复习提示，和每道题解析下方的速记对应；按当前册展示。</p>
    </div>

    <!-- 册别胶囊（P4-A）：点开六册矩阵切换 -->
    <button v-if="volLabel" class="vol-chip" type="button" :aria-label="'当前册别 ' + volLabel + '，点击切换'" @click="emit('open-volume-sheet')">
      <i class="vc-badge" aria-hidden="true">{{ volLabel }}</i>
      <span>{{ volume?.term === 'down' ? '下册' : '上册' }}</span>
      <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m6 9 6 6 6-6" /></svg>
    </button>

    <p v-if="items.length" class="vol-stats">本册共 {{ items.length }} 条速记 · 已涉及 {{ topicCount }} 个知识点</p>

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

    <section v-else-if="volumeReady && !filtered.length" class="state">
      <div class="ico" aria-hidden="true">
        <svg width="28" height="28" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M5 4.5h9a3 3 0 0 1 3 3V21H8a3 3 0 0 1-3-3z" /><path d="M17 7.5h2a2 2 0 0 1 2 2V21" /><path d="M9 9.5h5M9 13h5" /></svg>
      </div>
      <h3>{{ items.length ? '这个学科暂无速记' : '本册暂无速记' }}</h3>
      <p>本册还没有已上架题目的速记；可以切换册别，或等题库上架更多知识点。</p>
      <div class="actions"><button class="btn-secondary" type="button" @click="emit('open-volume-sheet')">换一册看看</button></div>
    </section>

    <ul v-else class="note-list">
      <li v-for="(n, i) in filtered" :key="i" class="card note-item">
        <div class="ni-head">
          <i class="ni-ico" :class="toneOf(n.subject)" aria-hidden="true">{{ n.subject.slice(0, 1) }}</i>
          <span class="tag">{{ n.topic }}</span>
          <span class="ni-meta">{{ n.subject }} · {{ n.count }} 题用到</span>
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

.vol-chip {
  display: inline-flex; align-items: center; gap: 7px; min-height: 42px; padding: 4px 12px 4px 5px;
  border-radius: 14px; background: #fff; border: 1px solid var(--line);
}
.vc-badge {
  font-style: normal; min-width: 32px; min-height: 32px; padding: 0 6px; border-radius: 11px;
  display: grid; place-items: center; background: #0b5c46; color: #fff; font-size: 12.5px; font-weight: 800;
}
.vol-chip > span { font-size: 13px; font-weight: 700; color: #142F30; }
.vol-chip svg { color: var(--muted); }

.vol-stats { margin: 10px 2px 0; font-size: 12.5px; color: var(--muted); font-variant-numeric: tabular-nums; }
.subject-chips { margin-top: 12px; }
.note-list { list-style: none; margin: 14px 0 0; padding: 0; display: flex; flex-direction: column; gap: 11px; }
.note-item { padding: 14px 16px 15px; border-left: 4px solid var(--orange-500); border-radius: 16px; }
.ni-head { display: flex; align-items: center; gap: 8px; }
.ni-ico { width: 28px; height: 28px; flex: none; border-radius: 9px; display: grid; place-items: center; font-size: 13px; font-weight: 800; color: #fff; }
.ni-meta { margin-left: auto; font-size: 12px; color: var(--muted); font-variant-numeric: tabular-nums; white-space: nowrap; }
.ni-text { margin-top: 8px; font-size: 15.5px; line-height: 1.7; color: var(--ink); overflow-wrap: anywhere; }

.tone-orange { background: linear-gradient(140deg, #ffb04a, #ee8614); }
.tone-green { background: linear-gradient(140deg, #12a583, #006C58); }
.tone-blue { background: linear-gradient(140deg, #5b8de0, #386BC2); }
.tone-mint { background: linear-gradient(140deg, #3dbfa0, #0a8f74); }
.tone-warm { background: linear-gradient(140deg, #f08a6a, #CA5036); }
.tone-teal { background: linear-gradient(140deg, #2f9aa8, #0f6c78); }
</style>
