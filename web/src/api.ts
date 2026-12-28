export interface Choice {
  id: string
  text: string
}

export interface PublicQuestion {
  id: string
  grade: number
  subject: string
  topic: string
  prompt: string
  choices: Choice[]
  contentVersion: string
}

export interface TopicInfo {
  topic: string
  count: number
}

export interface SubjectInfo {
  subject: string
  count: number
  topics: TopicInfo[]
}

export interface GradeInfo {
  grade: number
  subjects: SubjectInfo[]
}

export interface MetaResponse {
  grades: GradeInfo[]
  totalPublished: number
}

export interface AttemptResult {
  questionId: string
  correct: boolean
  chosenOptionId: string
  answerOptionId: string
  explanation: string
  studyNote: string
  contentVersion: string
}

export interface NoteItem {
  grade: number
  subject: string
  topic: string
  note: string
  count: number
}

export interface Stats {
  totalAttempts: number
  correctAttempts: number
  accuracy: number
  mistakeCount: number
  favoriteCount: number
}

export interface MistakeQuestion extends PublicQuestion {
  wrongCount: number
}

export interface User {
  id: number
  username: string
  role: 'student' | 'admin'
  /** 微信头像地址；微信未返回或测试模式时为 null */
  avatarUrl: string | null
  createdAt: string
}

export interface AuthResponse {
  token: string
  expiresAt: string
  user: User
  isNew?: boolean
  mode?: 'mock' | 'oauth'
}

/** 微信登录配置：enabled = 已配置微信开放平台参数；未配置时 mock = true（测试模式） */
export interface WechatConfig {
  enabled: boolean
  mock: boolean
  appId?: string
}

/** authorize 响应：已配置时返回微信扫码授权 URL；测试模式只返回一次性 state */
export interface WechatAuthorizeResponse {
  enabled: boolean
  mock: boolean
  state: string
  expiresIn: number
  authorizeUrl?: string
}

export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) {
    super(message)
    this.name = 'ApiError'
    this.status = status
  }
}

/** 登录会话 token（Bearer）。只存在本机 localStorage；登出或 401 时清除。 */
const TOKEN_KEY = 'xiaoju_token'

export function getToken(): string {
  try {
    return localStorage.getItem(TOKEN_KEY) || ''
  } catch {
    return ''
  }
}

export function setToken(token: string): void {
  try {
    localStorage.setItem(TOKEN_KEY, token)
  } catch {
    /* 隐私模式下 localStorage 不可用时仅本次会话有效 */
  }
}

export function clearToken(): void {
  try {
    localStorage.removeItem(TOKEN_KEY)
  } catch {
    /* ignore */
  }
}

/** 生成一次答题提交的幂等键，网络重试时复用同一个值，避免重复记分。 */
export function newAttemptId(): string {
  const raw = typeof crypto !== 'undefined' && 'randomUUID' in crypto
    ? crypto.randomUUID()
    : 'a-' + Date.now().toString(36) + '-' + Math.random().toString(36).slice(2, 12)
  return raw.replace(/[^A-Za-z0-9_-]/g, '')
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers: Record<string, string> = {
    ...((init.headers as Record<string, string> | undefined) ?? {}),
  }
  const token = getToken()
  if (token) headers.Authorization = 'Bearer ' + token
  if (init.body) headers['Content-Type'] = 'application/json'
  let res: Response
  try {
    res = await fetch('/api' + path, { ...init, headers })
  } catch {
    throw new ApiError(0, '网络连接失败，请检查网络后重试')
  }
  const text = await res.text()
  let data: unknown = null
  try {
    data = text ? JSON.parse(text) : null
  } catch {
    data = null
  }
  if (!res.ok) {
    let detail = (data as { detail?: unknown } | null)?.detail
    if (Array.isArray(detail)) detail = '请求参数有误'
    const message = typeof detail === 'string' && detail ? detail : '服务暂时不可用，请稍后重试'
    // 已登录状态下会话失效（过期 / 被注销 / 改密后其他设备）：清 token 并通知 App 回到登录页。
    // 登录接口自身的 401 是账号密码错误，不在此列。
    if (res.status === 401 && token && !path.startsWith('/auth/')) {
      clearToken()
      if (typeof window !== 'undefined') window.dispatchEvent(new CustomEvent('xiaoju:logout'))
    }
    throw new ApiError(res.status, message)
  }
  return data as T
}

// ---------------------------------------------------------------- 认证与账号

// 学生端只保留微信登录：测试模式（模拟微信身份）/ 已配置时跳转微信开放平台扫码授权页。

export const getWechatConfig = () => request<WechatConfig>('/auth/wechat/config')

/** 获取一次性 state（5 分钟有效）；已配置微信参数时同时返回扫码授权 URL */
export const wechatAuthorize = () => request<WechatAuthorizeResponse>('/auth/wechat/authorize', { method: 'POST' })

/** 测试模式专用：用模拟微信身份登录 / 自动注册（配置了微信参数后服务端返回 404） */
export const wechatMockLogin = (state: string, wxid: string) =>
  request<AuthResponse>('/auth/wechat/mock-login', { method: 'POST', body: JSON.stringify({ state, wxid }) })

/** 微信扫码回调落地页：用一次性 ticket 换取会话 token（token 不进入 URL） */
export const wechatExchange = (ticket: string) =>
  request<AuthResponse>('/auth/wechat/exchange', { method: 'POST', body: JSON.stringify({ ticket }) })

export const getMe = () => request<{ user: User }>('/auth/me')

export async function logout(): Promise<void> {
  try {
    await request<{ ok: boolean }>('/auth/logout', { method: 'POST' })
  } catch {
    /* 网络失败也照常清理本地会话 */
  } finally {
    clearToken()
  }
}

export const updateUsername = (username: string) =>
  request<{ user: User }>('/me/username', { method: 'PUT', body: JSON.stringify({ username }) })

// ---------------------------------------------------------------- 学习数据

export const getMeta = () => request<MetaResponse>('/meta')

export const getQuestions = (grade: number, subject: string, topic: string) => {
  const params = new URLSearchParams({ grade: String(grade), subject })
  if (topic) params.set('topic', topic)
  return request<{ items: PublicQuestion[]; total: number }>('/questions?' + params.toString())
}

export const submitAttempt = (payload: {
  questionId: string
  optionId: string
  contentVersion: string
  clientAttemptId: string
}) => request<AttemptResult>('/attempts', { method: 'POST', body: JSON.stringify(payload) })

export const getMistakes = (grade?: number) => {
  const params = new URLSearchParams()
  if (grade) params.set('grade', String(grade))
  const qs = params.toString()
  return request<{ items: MistakeQuestion[]; total: number }>('/mistakes' + (qs ? '?' + qs : ''))
}

export const removeMistake = (questionId: string) =>
  request<{ ok: boolean }>('/mistakes/' + encodeURIComponent(questionId), { method: 'DELETE' })

export const getFavorites = () => request<{ items: PublicQuestion[]; total: number }>('/favorites')

export const addFavorite = (questionId: string) =>
  request<{ ok: boolean; favorited: boolean }>('/favorites/' + encodeURIComponent(questionId), { method: 'PUT' })

export const removeFavorite = (questionId: string) =>
  request<{ ok: boolean; favorited: boolean }>('/favorites/' + encodeURIComponent(questionId), { method: 'DELETE' })

export const getNotes = (grade?: number, subject?: string) => {
  const params = new URLSearchParams()
  if (grade) params.set('grade', String(grade))
  if (subject) params.set('subject', subject)
  const qs = params.toString()
  return request<{ items: NoteItem[]; total: number }>('/notes' + (qs ? '?' + qs : ''))
}

export const getStats = () => request<Stats>('/stats')

/** 首页只读汇总（GET /api/overview） */
export interface OverviewSubject {
  grade: number
  subject: string
  total: number
  attempted: number
}

export interface OverviewRecent {
  questionId: string
  grade: number
  subject: string
  topic: string
  isCorrect: boolean
  createdAt: string
}

export interface Overview {
  today: { attempts: number; correct: number; goal: number }
  streakDays: number
  totals: { attempts: number; correct: number; accuracy: number }
  mistakeCount: number
  favoriteCount: number
  subjects: OverviewSubject[]
  recent: OverviewRecent[]
}

export const getOverview = () => request<Overview>('/overview')


// ---------------------------------------------------------------- P0：学习偏好 / 练习会话 / 首页摘要

export interface SuggestedTarget {
  grade: number
  subject: string
}

export interface CatalogSubject {
  subject: string
  count: number
}

export interface CatalogGrade {
  grade: number
  subjectCount: number
  questionCount: number
  subjects: CatalogSubject[]
}

/** 已上架题目的动态统计：subjectCount 为跨年级去重后的学科种数，不是各年级之和 */
export interface Catalog {
  subjectCount: number
  totalPublished: number
  grades: CatalogGrade[]
}

/** GET /api/prefs */
export interface PrefsState {
  set: boolean
  step: 'saved' | 'derived' | 'onboarding'
  needsOnboarding: boolean
  grade: number | null
  subject: string | null
  updatedAt: string | null
  saved: { grade: number; subject: string; updatedAt: string } | null
  hasRecords: boolean
  suggested: SuggestedTarget | null
}

export interface HomePrefs {
  grade: number
  subject: string
  source: 'saved' | 'derived'
  updatedAt: string | null
}

export interface HomeNote {
  topic: string
  note: string
  count: number
}

export interface HomeSuggestion {
  grade: number
  subject: string
  available: number
  count: number
  note: HomeNote | null
  topicCount: number
}

/** 未完成练习的摘要（只读，来自 GET /api/home 或 /api/practice/sessions/active） */
export interface ActiveSessionSummary {
  id: string
  grade: number
  subject: string
  topics: string[]
  order: 'random' | 'order'
  total: number
  answered: number
  remaining: number
  currentSeq: number | null
  startedAt: string
  lastActivityAt: string
}

/** GET /api/home：学生首页只读汇总（读取不会创建会话或改动学习数据） */
export interface HomeData {
  needsOnboarding: boolean
  hasRecords: boolean
  prefs: HomePrefs | null
  suggested: { grade: number; subject: string; updatedAt?: string | null } | null
  catalog: Catalog
  overview: Overview
  activeSession: ActiveSessionSummary | null
  notesTotal: number
  suggestion: HomeSuggestion | null
}

export interface SessionQuestion extends PublicQuestion {
  /** 在本次练习中的序号（从 1 开始） */
  seq: number
  answered: boolean
  /** 题目在会话开始后被下架或改版时为 false（此时不能提交） */
  available: boolean
}

/** 练习会话：题序在创建时冻结，全部题目与答案判定由后端基于会话内的题目 ID 完成 */
export interface PracticeSession {
  id: string
  grade: number
  subject: string
  topics: string[]
  order: 'random' | 'order'
  status: 'active' | 'completed' | 'abandoned'
  total: number
  answered: number
  remaining: number
  currentSeq: number | null
  startedAt: string
  lastActivityAt: string
  completedAt: string | null
  elapsedSeconds: number
  questions: SessionQuestion[]
}

export interface SessionAnswerResult extends AttemptResult {
  progress: { answered: number; total: number; completed: boolean }
}

export interface SessionTopicStat {
  topic: string
  total: number
  answered: number
  correct: number
  wrong: number
  unanswered: number
}

export interface SessionWrongItem {
  seq: number
  questionId: string
  topic: string
  prompt: string
  choices: Choice[]
  chosenOptionId: string
  answerOptionId: string
  explanation: string
  studyNote: string
  contentVersion: string
}

/** GET /api/practice/sessions/{id}/result：结果页统计全部由后端生成 */
export interface SessionResult {
  sessionId: string
  status: 'active' | 'completed' | 'abandoned'
  grade: number
  subject: string
  topics: string[]
  order: 'random' | 'order'
  total: number
  answered: number
  unanswered: number
  correct: number
  wrong: number
  accuracy: number
  elapsedSeconds: number
  startedAt: string
  completedAt: string | null
  topicStats: SessionTopicStat[]
  wrongItems: SessionWrongItem[]
}

export const getPrefs = () => request<PrefsState>('/prefs')

export const putPrefs = (grade: number, subject: string) =>
  request<{ set: boolean; grade: number; subject: string; updatedAt: string }>('/prefs', {
    method: 'PUT',
    body: JSON.stringify({ grade, subject }),
  })

export const getHome = () => request<HomeData>('/home')

export const createPracticeSession = (payload: {
  grade: number
  subject: string
  topics: string[]
  count: number
  order: 'random' | 'order'
}) => request<PracticeSession>('/practice/sessions', { method: 'POST', body: JSON.stringify(payload) })

export const getPracticeSession = (sessionId: string) =>
  request<PracticeSession>('/practice/sessions/' + encodeURIComponent(sessionId))

export const submitSessionAnswer = (
  sessionId: string,
  payload: { seq: number; optionId: string; contentVersion?: string; clientAttemptId?: string },
) =>
  request<SessionAnswerResult>('/practice/sessions/' + encodeURIComponent(sessionId) + '/answers', {
    method: 'POST',
    body: JSON.stringify(payload),
  })

export const abandonPracticeSession = (sessionId: string) =>
  request<{ ok: boolean; id: string; status: string }>('/practice/sessions/' + encodeURIComponent(sessionId) + '/abandon', {
    method: 'POST',
  })

export const getSessionResult = (sessionId: string) =>
  request<SessionResult>('/practice/sessions/' + encodeURIComponent(sessionId) + '/result')

// ---------------------------------------------------------------- P3-A：会员与订单 / 反馈

export interface MembershipPlan {
  id: number
  code: string
  name: string
  description: string
  durationDays: number
  priceCents: number
  originalPriceCents: number
  features: string[]
  sortOrder: number
  enabled: boolean
}

export interface MembershipPlansResponse {
  enabled: boolean
  paymentMode: 'mock' | 'wechat'
  plans: MembershipPlan[]
}

export interface MembershipEntitlement {
  id: number
  planId: number
  orderId: number
  planName: string | null
  orderNo: string | null
  startsAt: string
  expiresAt: string
  status: 'active' | 'expired' | 'revoked'
  daysLeft: number
}

export interface MembershipMe {
  active: boolean
  planName: string | null
  startsAt: string | null
  expiresAt: string | null
  daysLeft: number
  history: MembershipEntitlement[]
}

export interface MembershipOrder {
  id: number
  orderNo: string
  planName: string
  durationDays: number
  amountCents: number
  status: 'pending' | 'paid' | 'cancelled' | 'refunded'
  paymentMethod: 'mock' | 'wechat'
  createdAt: string
  paidAt: string | null
  cancelledAt: string | null
  refundedAt: string | null
}

export const getMembershipPlans = () => request<MembershipPlansResponse>('/membership/plans')

export const getMembershipMe = () => request<MembershipMe>('/membership/me')

export const createMembershipOrder = (planId: number) =>
  request<{ order: MembershipOrder; paymentMode: 'mock' | 'wechat' }>('/membership/orders', {
    method: 'POST',
    body: JSON.stringify({ planId }),
  })

export const getMembershipOrders = () => request<MembershipOrder[]>('/membership/orders')

export const mockPayOrder = (orderId: number) =>
  request<{ order: MembershipOrder; entitlement: MembershipEntitlement | null }>(
    '/membership/orders/' + orderId + '/mock-pay',
    { method: 'POST' },
  )

export const cancelMembershipOrder = (orderId: number) =>
  request<{ order: MembershipOrder }>('/membership/orders/' + orderId + '/cancel', { method: 'POST' })

export interface FeedbackItem {
  id: number
  questionId: string | null
  type: 'question_error' | 'suggestion' | 'other'
  content: string
  status: 'open' | 'resolved' | 'rejected'
  createdAt: string
  resolvedAt: string | null
  resolvedBy: string | null
  resolutionNote: string
}

export const submitFeedback = (payload: { type: 'question_error' | 'suggestion' | 'other'; questionId?: string; content: string }) =>
  request<FeedbackItem>('/feedback', { method: 'POST', body: JSON.stringify(payload) })

export const getMyFeedback = () => request<FeedbackItem[]>('/feedback/mine')

// ---------------------------------------------------------------- 合规与账号数据（P3-B）

export interface LegalDocSummary {
  type: string
  title: string
  version: string
  updatedAt: string
  summary: string
}

export interface LegalDocsResponse {
  version: string
  contact: string
  docs: LegalDocSummary[]
}

export interface LegalDocSection {
  heading: string
  body: string
}

export interface LegalDocDetail {
  type: string
  title: string
  version: string
  updatedAt: string
  summary: string
  contact: string
  sections: LegalDocSection[]
}

export interface ConsentInfo {
  docType: string
  version: string
  agreedAt: string
}

export interface DeletionRequestInfo {
  id: number
  userId: number
  status: 'pending' | 'cancelled' | 'completed'
  requestedAt: string
  scheduledAt: string
  reason: string
  cancelledAt: string | null
  completedAt: string | null
  handledBy: string | null
}

export interface MeAccount {
  deletion: DeletionRequestInfo | null
  consents: ConsentInfo[]
  docs: { type: string; title: string; version: string; agreed: boolean; agreedAt: string | null }[]
  allAgreed: boolean
  enforced: boolean
}

export const getLegalDocs = () => request<LegalDocsResponse>('/legal/docs')

export const getLegalDoc = (type: string) => request<LegalDocDetail>('/legal/docs/' + type)

export const getMeAccount = () => request<MeAccount>('/me/account')

export const postLegalConsent = (docTypes: string[]) =>
  request<MeAccount>('/legal/consent', { method: 'POST', body: JSON.stringify({ docTypes }) })

export const requestDeletion = (confirm: string, reason: string) =>
  request<{ request: DeletionRequestInfo }>('/me/deletion-request', {
    method: 'POST',
    body: JSON.stringify({ confirm, reason }),
  })

export const cancelDeletion = () =>
  request<{ request: DeletionRequestInfo }>('/me/deletion-request/cancel', { method: 'POST' })

/** 导出个人数据：带 token 下载 JSON 附件（不含密码与微信标识） */
export async function downloadMyExport(): Promise<void> {
  const headers: Record<string, string> = {}
  const token = getToken()
  if (token) headers.Authorization = 'Bearer ' + token
  let res: Response
  try {
    res = await fetch('/api/me/export', { headers })
  } catch {
    throw new ApiError(0, '网络连接失败，请检查网络后重试')
  }
  if (!res.ok) {
    let detail = '导出失败，请稍后重试'
    try {
      const data = await res.json()
      if (typeof data?.detail === 'string' && data.detail) detail = data.detail
    } catch { /* ignore */ }
    throw new ApiError(res.status, detail)
  }
  const blob = await res.blob()
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = 'xiaoju-export.json'
  document.body.appendChild(a)
  a.click()
  a.remove()
  setTimeout(() => URL.revokeObjectURL(url), 4000)
}
