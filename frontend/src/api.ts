export type Draft = { text: string; mode: string; context_used: string }
export type Reply = { id: string; author_username: string; author_name: string; text: string }
export type Action = 'reply' | 'repost'
export type Item = {
  post_id: string
  score: number
  reason: string
  drafts: Draft[]
  thread: Reply[]
  status: string
  final_text: string | null
  skip_reason: string | null
  decided_at: string | null
  direction: string | null
  heat: number | null
  action: Action | null
  suggested_action: Action | null
  author_username: string
  author_name: string
  text: string
  post_created_at: string
  url: string
  likes: number
  replies: number
}
export type Direction = {
  name: string
  enabled: boolean
  want: string
  reply_style: string
  accounts: string[]
  keywords: string[]
  use_following: boolean
  /** With this many posts waiting, the column is not searched. */
  keep: number
}
export type Profile = {
  handle: string
  language: string
  about_me: string
  background: string
  never_say: string
  voice: string
  sample_posts: string[]
  following: string[]
  sample_pairs?: unknown[]
  mentions_keep: number
  /** Minutes between searches it starts by itself; 0 means never. */
  search_every: number
  /** Let the cheap model write replies. */
  cheap_replies: boolean
  mentions_enabled?: boolean
  directions: Direction[]
  /** How the person arranged the board. */
  column_order?: string[]
}
export type Status = {
  running: boolean
  looking_for: string
  column_minutes: number
  searches_per_round: number
  score_threshold: number
  /** The best model for replies, then the cheap one. `cost` is dollars a reply, if known. */
  reply_models: { name: string; cost: number | null }[]
  latest_run: null | {
    id: number
    status: string
    finished_at: string | null
    x_cost_usd: number
    llm_cost_usd: number
    /** Used by models whose price is not known. */
    llm_tokens: number | null
    error: string | null
    summary: string | null
    /** What each column got. Empty for searches made before this was kept. */
    columns: { name: string; searches: number; new: number; picked: number; full?: boolean }[]
  }
}
export type Counts = Partial<Record<'pending' | 'older' | 'sent' | 'skipped', number>>

export class SignedOut extends Error {}

const RESTARTING = [502, 503, 504]

async function call<T>(method: string, path: string, body?: unknown): Promise<T> {
  const ask = () =>
    fetch(`/api${path}`, {
      method,
      headers: { 'Content-Type': 'application/json' },
      body: body === undefined ? undefined : JSON.stringify(body),
    }).catch(() => null)
  let res = await ask()
  // An update takes the app away for a few seconds. Reading again is harmless, so wait for it.
  for (let i = 0; method === 'GET' && (!res || RESTARTING.includes(res.status)) && i < 30; i++) {
    await new Promise((r) => setTimeout(r, 2000))
    res = await ask()
  }
  if (!res || RESTARTING.includes(res.status)) throw new Error('The app is not answering. It may be restarting, so try again in a minute.')
  if (res.status === 401) {
    window.dispatchEvent(new Event('signed-out'))
    throw new SignedOut('Sign in first')
  }
  if (!res.ok) {
    const detail = (await res.json().catch(() => ({}))).detail
    throw new Error(typeof detail === 'string' ? detail : `Something went wrong (${res.status})`)
  }
  return res.json()
}

export const api = {
  login: (password: string) => call('POST', '/login', { password }),
  queue: (status: string) => call<{ items: Item[]; counts: Counts }>('GET', `/queue?status=${status}`),
  status: () => call<Status>('GET', '/status'),
  run: (direction = '') => call<{ started: boolean; message?: string }>('POST', '/run', { direction }),
  send: (id: string, text: string, action: Action) =>
    call<{ intent_url: string }>('POST', `/items/${id}/send`, { text, action }),
  skip: (id: string, reason = '') => call('POST', `/items/${id}/skip`, { reason }),
  restore: (id: string) => call('POST', `/items/${id}/restore`),
  draft: (id: string, hint = '') => call<{ drafts: Draft[]; thread: Reply[] }>('POST', `/items/${id}/draft`, { hint }),
  profile: () => call<Profile>('GET', '/profile'),
  saveProfile: (p: Profile) => call<Profile>('PUT', '/profile', p),
  suggest: (d: Direction) =>
    call<{ queries: { query: string }[] }>('POST', '/directions/suggest-keywords', {
      name: d.name,
      want: d.want.trim() || d.name,
      existing: d.keywords,
    }),
  answers: (text: string) => call<Profile>('POST', '/setup/answers', { text }),
}

export function ago(iso: string | null) {
  if (!iso) return ''
  const mins = Math.max(0, Math.round((Date.now() - new Date(iso).getTime()) / 60000))
  if (mins < 60) return `${mins}m`
  if (mins < 60 * 24) return `${Math.round(mins / 60)}h`
  return `${Math.round(mins / 1440)}d`
}

export const compact = (n: number) =>
  new Intl.NumberFormat('en', { notation: 'compact', maximumFractionDigits: 1 }).format(n || 0)

// X counts a link as 23 characters.
export const xLength = (text: string) => text.replace(/https?:\/\/\S+/g, 'x'.repeat(23)).length

export const minutes = (n: number) => (n === 1 ? 'a minute' : `${n} minutes`)
