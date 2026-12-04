import { Button, Input, Label, Popover, Spinner, Tabs, TextField, Toast, toast } from '@heroui/react'
import { useCallback, useEffect, useRef, useState, type ReactNode } from 'react'

import { ago, api, compact, minutes, SignedOut, type Counts, type Item, type Profile, type Status } from './api'
import Board from './Board'
import History from './History'
import Settings from './Settings'

type View = 'pending' | 'older' | 'done' | 'settings'
const VIEWS: [View, string][] = [
  ['pending', 'For you'],
  ['older', 'Older'],
  ['done', 'Done'],
  ['settings', 'Settings'],
]

export default function App() {
  const [signedOut, setSignedOut] = useState(false)
  useEffect(() => {
    const out = () => setSignedOut(true)
    window.addEventListener('signed-out', out)
    return () => window.removeEventListener('signed-out', out)
  }, [])
  return (
    <>
      {signedOut ? <Login onDone={() => setSignedOut(false)} /> : <Desk />}
      <Toast.Provider placement="top" />
    </>
  )
}

function Desk() {
  const [view, setView] = useState<View>('pending')
  const [items, setItems] = useState<Item[] | null>(null)
  const [counts, setCounts] = useState<Counts>({})
  const [profile, setProfile] = useState<Profile | null>(null)
  const [status, setStatus] = useState<Status | null>(null)
  const current = useRef(view)
  current.current = view
  /** The newest search when the person pressed Find posts; they are told how the one after it went. */
  const asked = useRef<number | null>(null)

  const fail = (e: unknown) => {
    if (!(e instanceof SignedOut)) toast.danger((e as Error).message)
  }
  const load = useCallback(async (v: View) => {
    if (v === 'settings') return
    try {
      const [r, also] = await Promise.all(v === 'done' ? [api.queue('sent'), api.queue('skipped')] : [api.queue(v)])
      if (current.current !== v) return
      setItems([...r.items, ...(also?.items ?? [])])
      setCounts(r.counts)
    } catch (e) {
      fail(e)
    }
  }, [])

  useEffect(() => {
    api.profile().then(setProfile, fail)
  }, [])
  useEffect(() => {
    setItems(null)
    load(view)
  }, [view, load])

  useEffect(() => {
    let seen: number | undefined
    let busy = false
    const tick = async () => {
      if (busy) return
      busy = true
      try {
        const s = await api.status()
        setStatus(s)
        const r = s.latest_run
        if (!s.running) {
          if (seen !== undefined && r && r.id !== seen) load(current.current)
          seen = r?.id ?? 0
          if (asked.current !== null && r && r.id !== asked.current) {
            asked.current = null
            if (r.summary) (r.error ? toast.danger : toast.success)(r.summary, { timeout: 15000 })
          }
        }
      } catch {
        // The next tick tries again.
      } finally {
        busy = false
      }
    }
    tick()
    const timer = setInterval(tick, 5000)
    return () => clearInterval(timer)
  }, [load])

  const run = async (column = '') => {
    const newest = status?.latest_run?.id ?? 0
    try {
      const r = await api.run(column)
      if (r.started) asked.current = newest
      else toast.warning(r.message ?? 'Already searching')
      setStatus(await api.status())
    } catch (e) {
      fail(e)
    }
  }

  // Posts leave the page they were waiting on.
  const onCount = (to: 'sent' | 'skipped', by: number) => {
    const from = view === 'older' ? 'older' : 'pending'
    setCounts((c) => ({ ...c, [from]: (c[from] ?? 0) - by, [to]: (c[to] ?? 0) + by }))
  }

  const arrange = async (column_order: string[]) => {
    try {
      setProfile(await api.saveProfile({ ...profile!, column_order }))
    } catch (e) {
      fail(e)
    }
  }

  const find = (
    <Button size="sm" isDisabled={status?.running} onPress={() => run()}>
      {status?.running ? 'Searching…' : 'Find posts'}
    </Button>
  )

  let body: ReactNode
  if (!profile || (view !== 'settings' && !items)) {
    body = (
      <div className="grid flex-1 place-items-center">
        <Spinner />
      </div>
    )
  } else if (view === 'settings') {
    body = <Settings saved={profile} onSaved={setProfile} models={status?.reply_models ?? []} />
  } else if (view === 'done') {
    body = <History items={items!} onRestored={() => load('done')} />
  } else if (!items!.length) {
    const empty = !profile.directions.length
    body = empty ? (
      <Empty title="Tell it who you are" text="Open this project with your AI and say “Set this up for me”. Or fill in the settings yourself.">
        <Button onPress={() => setView('settings')}>Open settings</Button>
      </Empty>
    ) : view === 'pending' ? (
      <Empty title="All caught up" text="New posts that matter to you show up here.">
        {find}
      </Empty>
    ) : (
      <Empty title="Nothing older" text="Posts you have not looked at move here after three days." />
    )
  } else if (view === 'pending') {
    body = <Board key={view} items={items!} columns={profile.directions.filter((d) => d.enabled !== false)} onCount={onCount} search={{ status, run }} arranged={profile.column_order ?? []} onArrange={arrange} />
  } else if (view === 'older') {
    body = <Board key={view} items={items!} columns={[]} onCount={onCount} />
  }

  return (
    <div className={`flex flex-col ${view === 'settings' ? 'min-h-dvh' : 'h-dvh'}`}>
      <header className="sticky top-0 z-20 flex flex-wrap items-center gap-x-6 gap-y-2 border-b border-border bg-surface px-4 py-2.5 max-sm:gap-x-2 sm:px-6">
        <h1 className={`text-[17px] font-semibold tracking-tight ${status?.running || status?.latest_run?.summary ? 'max-sm:sr-only' : ''}`}>Actually 4u</h1>
        <Tabs selectedKey={view} onSelectionChange={(k) => setView(k as View)} className="max-md:order-last max-md:w-full">
          <Tabs.ListContainer>
            <Tabs.List aria-label="Pages">
              {VIEWS.filter(([id]) => id !== 'older' || view === 'older' || !!counts.older).map(([id, label]) => (
                <Tabs.Tab key={id} id={id} className="gap-1.5 whitespace-nowrap">
                  {label}
                  {id !== 'settings' && id !== 'done' && !!counts[id] && <span className="text-muted max-sm:hidden">{counts[id]}</span>}
                  <Tabs.Indicator />
                </Tabs.Tab>
              ))}
            </Tabs.List>
          </Tabs.ListContainer>
        </Tabs>
        <RunNote status={status} />
        <div className="max-lg:ml-auto">{find}</div>
      </header>
      {body}
    </div>
  )
}

/** What the last search did, or why it did not work. */
function RunNote({ status }: { status: Status | null }) {
  const r = status?.latest_run
  let text = ''
  if (status?.running) text = status.looking_for
      ? `Searching for ${status.looking_for}. This takes about ${minutes(status.column_minutes)}.`
      : 'Searching X and scoring what it finds. This can take 10 minutes.'
  else if (r?.summary) {
    const cost = r.x_cost_usd + r.llm_cost_usd
    const when = ago(r.finished_at)
    text = `${when === '0m' ? 'Just now' : `${when} ago`}: ${r.summary}${cost >= 0.005 ? ` Cost about $${cost.toFixed(2)}.` : ''}${r.llm_tokens ? ` Used ${compact(r.llm_tokens)} AI tokens.` : ''}`
  }
  if (!text) return <div className="flex-1 max-lg:hidden" />
  return (
    <div className="min-w-0 flex-1 text-[13px] leading-snug text-balance text-muted max-sm:text-xs sm:max-lg:order-last sm:max-lg:basis-full lg:text-right">
      <span role="status">{text}</span>
      {!status!.running && !!r?.columns.length && <RunDetails status={status!} columns={r.columns} />}
    </div>
  )
}

/** What each column got from the last search, and how a search works. */
function RunDetails({ status, columns }: { status: Status; columns: NonNullable<Status['latest_run']>['columns'] }) {
  return (
    <Popover>
      <Button size="sm" variant="ghost" className="ml-1 h-auto min-h-0 px-1.5 py-0.5 text-[13px] text-link">
        Details
      </Button>
      <Popover.Content placement="bottom end" className="w-[22rem] max-w-[calc(100vw-2rem)]">
        <Popover.Dialog className="p-4">
          <Popover.Heading className="text-sm font-semibold">Last search</Popover.Heading>
          <table className="mt-2 w-full text-[13px]">
            <thead className="text-muted">
              <tr>
                <th className="py-1 text-left font-normal">Column</th>
                <th className="py-1 pl-3 text-right font-normal">Read</th>
                <th className="py-1 pl-3 text-right font-normal">Worth it</th>
              </tr>
            </thead>
            <tbody>
              {columns.map((c) => (
                <tr key={c.name} className="border-t border-separator">
                  <td className="py-1.5">{c.name}</td>
                  {c.new || (c.searches && !c.full) ? (
                    <>
                      <td className="py-1.5 pl-3 text-right">{c.new}</td>
                      <td className="py-1.5 pl-3 text-right font-medium">{c.picked}</td>
                    </>
                  ) : (
                    <td colSpan={2} className="py-1.5 pl-3 text-right text-muted">
                      {c.full ? 'Has enough, not searched' : 'Not searched this time'}
                    </td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
          <p className="mt-3 text-[13px] leading-relaxed text-muted">
            AI checks every new post twice. Is it what you asked for in that column? Does it say something concrete, such as news, a
            number, experience, an event or a person to contact? You see every post that gets {status.score_threshold} out of 100 or more on
            both.
          </p>
        </Popover.Dialog>
      </Popover.Content>
    </Popover>
  )
}

function Empty({ title, text, children }: { title: string; text: string; children?: ReactNode }) {
  return (
    <main className="grid flex-1 place-items-center px-6">
      <div className="max-w-[26rem]">
        <h2 className="text-xl font-semibold tracking-tight">{title}</h2>
        <p className="mt-2 mb-5 text-muted">{text}</p>
        {children}
      </div>
    </main>
  )
}

function Login({ onDone }: { onDone: () => void }) {
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  return (
    <main className="grid min-h-dvh place-items-center px-6">
      <form
        className="grid w-full max-w-[20rem] gap-4"
        onSubmit={async (e) => {
          e.preventDefault()
          setBusy(true)
          try {
            await api.login(password)
            onDone()
          } catch (err) {
            setError((err as Error).message)
          } finally {
            setBusy(false)
          }
        }}
      >
        <h1 className="text-xl font-semibold tracking-tight">Actually 4u</h1>
        <TextField type="password" value={password} onChange={setPassword} isInvalid={!!error} autoFocus fullWidth>
          <Label>Password</Label>
          <Input autoComplete="current-password" />
        </TextField>
        {error && (
          <p role="alert" className="text-sm text-danger">
            {error}
          </p>
        )}
        <Button type="submit" fullWidth isDisabled={busy || !password}>
          Sign in
        </Button>
      </form>
    </main>
  )
}
