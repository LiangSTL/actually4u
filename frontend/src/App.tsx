import { Button, Input, Label, Spinner, Tabs, TextField, Toast, toast } from '@heroui/react'
import { useCallback, useEffect, useRef, useState, type ReactNode } from 'react'

import { ago, api, SignedOut, type Counts, type Item, type Profile, type Status } from './api'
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
  const [spare, setSpare] = useState<Record<string, number>>({})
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
      setSpare(r.spare)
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
            if (r.error) toast.danger(r.error, { timeout: 15000 })
            else if (r.picked) toast.success(`${r.picked} new ${r.picked === 1 ? 'post' : 'posts'} for you`)
            else toast(r.posts_new ? `Read ${r.posts_new} new posts. None were worth your time.` : 'Nothing new since the last search')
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

  const run = async () => {
    const newest = status?.latest_run?.id ?? 0
    try {
      const r = await api.run()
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

  const find = (
    <Button size="sm" isDisabled={status?.running} onPress={run}>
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
    body = <Settings saved={profile} onSaved={setProfile} />
  } else if (view === 'done') {
    body = <History items={items!} onRestored={() => load('done')} />
  } else if (!items!.length && !(view === 'pending' && Object.keys(spare).length)) {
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
    body = <Board key={view} items={items!} columns={profile.directions.filter((d) => d.enabled !== false).map((d) => d.name)} spare={spare} onCount={onCount} onMore={() => load('pending')} />
  } else if (view === 'older') {
    body = <Board key={view} items={items!} columns={[]} spare={{}} onCount={onCount} onMore={() => load('older')} />
  }

  return (
    <div className={`flex flex-col ${view === 'settings' ? 'min-h-dvh' : 'h-dvh'}`}>
      <header className="sticky top-0 z-20 flex flex-wrap items-center gap-x-6 gap-y-2 border-b border-border bg-surface px-4 py-2.5 sm:px-6">
        <h1 className="text-[17px] font-semibold tracking-tight">Actually 4u</h1>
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
        <div className="ml-auto flex min-w-0 items-center gap-4">
          <RunNote status={status} />
          {find}
        </div>
      </header>
      {body}
    </div>
  )
}

function RunNote({ status }: { status: Status | null }) {
  const r = status?.latest_run
  let text = ''
  if (status?.running) text = 'Reading and scoring posts'
  else if (r?.error) text = `Last search stopped: ${r.error}`
  else if (r) text = `${ago(r.finished_at)} ago: ${r.picked} of ${r.posts_new} posts picked, $${(r.x_cost_usd + r.llm_cost_usd).toFixed(2)}`
  return (
    <p role="status" title={text} className="max-w-[26rem] truncate text-[13px] text-muted max-lg:hidden">
      {text}
    </p>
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
