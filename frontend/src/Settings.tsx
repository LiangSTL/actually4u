import { Button, Checkbox, Description, Disclosure, Input, Label, ListBox, NumberField, Select, Switch, TextArea, TextField, toast } from '@heroui/react'
import { Plus, Sparkles } from 'lucide-react'
import { useState, type ReactNode } from 'react'

import { api, type Direction, type Profile, type Status } from './api'
import Import from './Import'

const lines = (t: string) => t.split('\n').map((x) => x.trim()).filter(Boolean)
const NEW: Direction = { name: '', enabled: true, want: '', reply_style: '', accounts: [], keywords: [], use_following: false, keep: 10 }

function Panel({ title, hint, children }: { title: string; hint?: string; children: ReactNode }) {
  return (
    <section className="rounded-xl border border-border bg-surface p-5 sm:p-6">
      <h2 className="text-base font-semibold">{title}</h2>
      {hint && <p className="mt-1 text-sm text-muted">{hint}</p>}
      <div className="mt-5 grid gap-5">{children}</div>
    </section>
  )
}

function Field(props: { label: string; hint?: string; value: string; rows?: number; placeholder?: string; onChange: (v: string) => void }) {
  return (
    <TextField value={props.value} onChange={props.onChange} fullWidth>
      <Label>{props.label}</Label>
      {props.rows ? (
        <TextArea variant="secondary" rows={props.rows} placeholder={props.placeholder} />
      ) : (
        <Input variant="secondary" placeholder={props.placeholder} />
      )}
      {props.hint && <Description>{props.hint}</Description>}
    </TextField>
  )
}

// Languages X can search by.
const LANGUAGES = ['en', 'es', 'pt', 'fr', 'de', 'it', 'nl', 'pl', 'sv', 'tr', 'ru', 'uk', 'ar', 'hi', 'ja', 'ko', 'zh']
const languageName = new Intl.DisplayNames('en', { type: 'language' })

function Language({ value, onChange }: { value: string; onChange: (v: string) => void }) {
  return (
    <Select value={value} onChange={(v) => v && onChange(String(v))} variant="secondary" fullWidth>
      <Label>Language</Label>
      <Select.Trigger>
        <Select.Value />
        <Select.Indicator />
      </Select.Trigger>
      <Description>Searches find posts in this language, and drafts are written in it.</Description>
      <Select.Popover>
        <ListBox>
          {[...new Set([...LANGUAGES, value])].map((code) => (
            <ListBox.Item key={code} id={code} textValue={languageName.of(code)}>
              {languageName.of(code)}
              <ListBox.ItemIndicator />
            </ListBox.Item>
          ))}
        </ListBox>
      </Select.Popover>
    </Select>
  )
}

const TIMES: [number, string][] = [
  [0, 'Only when I press Find posts'],
  [60, 'Every hour'],
  [180, 'Every 3 hours'],
  [360, 'Every 6 hours'],
  [1440, 'Once a day'],
]

function SearchEvery({ value, onChange }: { value: number; onChange: (v: number) => void }) {
  return (
    <Select value={value} onChange={(v) => v !== null && onChange(Number(v))} variant="secondary" fullWidth>
      <Label>Search for new posts</Label>
      <Select.Trigger>
        <Select.Value />
        <Select.Indicator />
      </Select.Trigger>
      <Description>Columns that have enough posts ready are left out, so they cost nothing.</Description>
      <Select.Popover>
        <ListBox>
          {TIMES.map(([id, name]) => (
            <ListBox.Item key={id} id={id} textValue={name}>
              {name}
              <ListBox.ItemIndicator />
            </ListBox.Item>
          ))}
        </ListBox>
      </Select.Popover>
    </Select>
  )
}

const price = (cost: number | null) =>
  cost === null ? '' : cost < 0.001 ? ', almost free' : cost < 0.0095 ? ', less than a cent a reply' : `, about ${Math.round(cost * 100)}¢ a reply`

function ReplyModel({ models, cheap, onChange }: { models: Status['reply_models']; cheap: boolean; onChange: (v: boolean) => void }) {
  const names = [`Best${price(models[0].cost)}`, `Cheapest${price(models[1].cost)}`]
  return (
    <Select value={cheap ? 1 : 0} onChange={(v) => v !== null && onChange(Number(v) === 1)} variant="secondary" fullWidth>
      <Label>AI that writes your replies</Label>
      <Select.Trigger>
        <Select.Value />
        <Select.Indicator />
      </Select.Trigger>
      <Description>
        {models[cheap ? 1 : 0].name}. {cheap ? 'A little less like you.' : 'Sounds the most like you.'} You only pay when you press Generate reply.
      </Description>
      <Select.Popover>
        <ListBox>
          {names.map((name, i) => (
            <ListBox.Item key={i} id={i} textValue={name}>
              {name}
              <ListBox.ItemIndicator />
            </ListBox.Item>
          ))}
        </ListBox>
      </Select.Popover>
    </Select>
  )
}

/** Text with one entry per line. Keeps what is typed, including a trailing empty line. */
function ListField(props: { label: string; hint?: string; value: string[]; rows: number; placeholder?: string; onChange: (v: string[]) => void }) {
  const [draft, setDraft] = useState<string | null>(null)
  const saved = props.value.join('\n')
  const text = draft !== null && lines(draft).join('\n') === saved ? draft : saved
  return (
    <Field
      {...props}
      value={text}
      onChange={(v) => {
        setDraft(v)
        props.onChange(lines(v))
      }}
    />
  )
}

function Amount({ label, value, min, onChange }: { label: string; value: number; min: number; onChange: (n: number) => void }) {
  return (
    <NumberField value={value} minValue={min} maxValue={100} variant="secondary" onChange={(n) => onChange(Number.isNaN(n) ? min : n)} className="w-40">
      <Label>{label}</Label>
      <NumberField.Group>
        <NumberField.DecrementButton />
        <NumberField.Input />
        <NumberField.IncrementButton />
      </NumberField.Group>
    </NumberField>
  )
}

function Column({ d, onChange, onRemove }: { d: Direction; onChange: (d: Direction) => void; onRemove: () => void }) {
  const [busy, setBusy] = useState(false)
  const set = (patch: Partial<Direction>) => onChange({ ...d, ...patch })
  const suggest = async () => {
    setBusy(true)
    try {
      const { queries } = await api.suggest(d)
      set({ keywords: [...d.keywords, ...queries.map((q) => q.query)] })
      toast.success(`Added ${queries.length} searches. Delete the ones you do not want.`)
    } catch (e) {
      toast.danger((e as Error).message)
    } finally {
      setBusy(false)
    }
  }
  return (
    <Disclosure defaultExpanded={!d.name} className="rounded-lg border border-border">
      <div className="flex items-center gap-3 pr-4">
        <Disclosure.Heading className="min-w-0 flex-1">
          <Button slot="trigger" variant="ghost" className="h-auto w-full justify-start gap-3 px-4 py-3 text-left">
            <Disclosure.Indicator />
            <span className={`min-w-0 flex-1 truncate font-medium ${d.enabled ? '' : 'text-muted'}`}>{d.name || 'New column'}</span>
            <span className="text-sm font-normal text-muted">keeps {d.keep}</span>
          </Button>
        </Disclosure.Heading>
        <Switch size="sm" isSelected={d.enabled} onChange={(enabled) => set({ enabled })} aria-label={`Search for ${d.name || 'this column'}`}>
          <Switch.Content>
            <Switch.Control>
              <Switch.Thumb />
            </Switch.Control>
          </Switch.Content>
        </Switch>
      </div>
      <Disclosure.Content>
        <Disclosure.Body className="grid gap-5 border-t border-separator p-4">
          <Field label="Name" value={d.name} onChange={(name) => set({ name })} placeholder="Trail running" />
          <div>
            <ListField label="Searches" rows={Math.min(12, Math.max(4, d.keywords.length + 1))} value={d.keywords} onChange={(keywords) => set({ keywords })} hint="One X search per line." />
            <Button size="sm" variant="tertiary" className="mt-3" isDisabled={busy || !(d.want + d.name).trim()} onPress={suggest}>
              <Sparkles size={15} />
              {busy ? 'Writing searches…' : 'Suggest searches'}
            </Button>
          </div>
          <ListField
            label="Accounts to watch"
            rows={3}
            value={d.accounts}
            onChange={(accounts) => set({ accounts: accounts.map((a) => a.replace(/^@/, '')) })}
            hint="One handle per line."
          />
          <Checkbox isSelected={d.use_following} onChange={(use_following) => set({ use_following })} variant="secondary">
            <Checkbox.Content>
              <Checkbox.Control>
                <Checkbox.Indicator />
              </Checkbox.Control>
              Everyone I follow on X
            </Checkbox.Content>
          </Checkbox>
          <Field
            label="Filter"
            rows={4}
            value={d.want}
            onChange={(want) => set({ want })}
            hint="Say what you want to see, and what to skip. You get every post that fits and says something concrete."
          />
          <Field label="How to reply" rows={2} value={d.reply_style} onChange={(reply_style) => set({ reply_style })} />
          <div className="flex items-end justify-between gap-4">
            <Amount label="Posts to keep ready" min={1} value={d.keep} onChange={(keep) => set({ keep })} />
            <Button variant="danger-soft" onPress={onRemove}>
              Remove column
            </Button>
          </div>
        </Disclosure.Body>
      </Disclosure.Content>
    </Disclosure>
  )
}

export default function Settings({ saved, onSaved, models }: { saved: Profile; onSaved: (p: Profile) => void; models: Status['reply_models'] }) {
  const [p, setP] = useState(saved)
  // Keys keep a column's open state while its name is being typed.
  const [keys, setKeys] = useState(() => saved.directions.map(() => crypto.randomUUID()))
  const [busy, setBusy] = useState(false)
  const dirty = JSON.stringify(p) !== JSON.stringify(saved)
  const set = (patch: Partial<Profile>) => setP({ ...p, ...patch })
  const replace = (next: Profile) => {
    setP(next)
    setKeys(next.directions.map(() => crypto.randomUUID()))
  }

  const save = async () => {
    if (p.directions.some((d) => !d.name.trim())) return toast.danger('Give every column a name')
    const names = p.directions.map((d) => d.name.trim())
    if (new Set(names).size < names.length) return toast.danger('Two columns have the same name')
    setBusy(true)
    try {
      const clean = { ...p, handle: p.handle.trim().replace(/^@/, ''), mentions_enabled: p.mentions_keep > 0, directions: p.directions.map((d) => ({ ...d, name: d.name.trim() })) }
      await api.saveProfile(clean)
      setP(clean)
      onSaved(clean)
      toast.success('Saved. The next search uses these settings.')
    } catch (e) {
      toast.danger((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <main className="mx-auto grid w-full max-w-[44rem] gap-6 px-4 py-6 sm:px-6">
      <Panel title="Columns" hint="Once a column has enough posts ready, it is not searched again until you have gone through some.">
        <div className="grid gap-3">
          {p.directions.map((d, i) => (
            <Column
              key={keys[i]}
              d={d}
              onChange={(next) => set({ directions: p.directions.map((x, j) => (j === i ? next : x)) })}
              onRemove={() => {
                set({ directions: p.directions.filter((_, j) => j !== i) })
                setKeys(keys.filter((_, j) => j !== i))
              }}
            />
          ))}
          <Button
            variant="tertiary"
            fullWidth
            onPress={() => {
              set({ directions: [...p.directions, NEW] })
              setKeys([...keys, crypto.randomUUID()])
            }}
          >
            <Plus size={16} />
            Add a column
          </Button>
        </div>
        <Amount label="Mentions of me" min={0} value={p.mentions_keep} onChange={(mentions_keep) => set({ mentions_keep })} />
        <SearchEvery value={p.search_every} onChange={(search_every) => set({ search_every })} />
      </Panel>

      {p.directions.some((d) => d.use_following) && (
        <Panel title="People you follow">
          <ListField
            label="Handles"
            rows={5}
            value={p.following}
            onChange={(following) => set({ following: following.map((a) => a.replace(/^@/, '')) })}
            hint="One per line. If this is empty, the list is read from X; the official API charges $0.01 a person for that, once."
          />
        </Panel>
      )}

      <Panel title="About you" hint="Drafts may only claim experience and numbers that are written here.">
        <Field label="X handle" value={p.handle} onChange={(handle) => set({ handle })} placeholder="without the @" />
        <Language value={p.language} onChange={(language) => set({ language })} />
        <Field label="What you do" rows={2} value={p.about_me} onChange={(about_me) => set({ about_me })} />
        <Field label="Background and opinions" rows={10} value={p.background} onChange={(background) => set({ background })} hint="Experience, what you work on, what you believe and why." />
        <Field label="Never say in public" rows={3} value={p.never_say} onChange={(never_say) => set({ never_say })} />
      </Panel>

      <Panel title="How you write">
        {models.length > 1 && models[0].name !== models[1].name && (
          <ReplyModel models={models} cheap={p.cheap_replies} onChange={(cheap_replies) => set({ cheap_replies })} />
        )}
        <Field label="In your own words" rows={4} value={p.voice} onChange={(voice) => set({ voice })} />
        <ListField
          label="Replies you really wrote"
          rows={6}
          value={p.sample_posts}
          onChange={(sample_posts) => set({ sample_posts })}
          hint={p.sample_pairs?.length ? `Drafts learn from ${p.sample_pairs.length} of your past replies instead of this list.` : 'One per line. Five to ten is enough.'}
        />
      </Panel>

      <Panel title="Import" hint="Settings your AI wrote for you. Nothing is saved until you have checked them.">
        <Import
          onFilled={(next) => {
            replace(next)
            scrollTo({ top: 0, behavior: 'smooth' })
            toast.success('Filled in. Check it, then save.')
          }}
        />
      </Panel>

      {dirty && (
        <div className="sticky bottom-4 z-10 flex items-center justify-end gap-2 rounded-xl border border-border bg-surface p-3 shadow-lg">
          <span className="mr-auto pl-2 text-sm text-muted">Not saved yet</span>
          <Button variant="ghost" onPress={() => replace(saved)}>
            Discard
          </Button>
          <Button isDisabled={busy} onPress={save}>
            Save settings
          </Button>
        </div>
      )}
    </main>
  )
}
