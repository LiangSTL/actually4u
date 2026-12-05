import { Button, Chip, CloseButton, Input, Spinner, ToggleButton, ToggleButtonGroup, toast } from '@heroui/react'
import { useState, type ReactNode } from 'react'

import { ago, api, compact, xLength, type Action, type Draft, type Item } from './api'

const MODES: Record<string, string> = {
  congrats: 'Congrats',
  take: 'My take',
  experience: 'My experience',
  question: 'Question',
  quick: 'Quick',
  yours: 'Yours',
}

/** Two drafts of the same kind are told apart by number. */
function label(drafts: Draft[], i: number) {
  const name = MODES[drafts[i].mode] ?? 'Draft'
  const same = drafts.filter((d) => d.mode === drafts[i].mode)
  return same.length > 1 ? `${name} ${same.indexOf(drafts[i]) + 1}` : name
}

function Avatar({ name, you }: { name: string; you?: boolean }) {
  return (
    <span
      aria-hidden
      className={`grid size-8 shrink-0 place-items-center rounded-full text-[13px] font-semibold ${
        you ? 'bg-accent text-accent-foreground' : 'bg-default text-muted'
      }`}
    >
      {[...name.trim()][0]?.toUpperCase() ?? '?'}
    </span>
  )
}

export function Who({ name, handle, url, children }: { name: string; handle: string; url: string; children?: ReactNode }) {
  // Looking up an author costs money, so people who only replied stay anonymous ("user-<id>").
  if (handle.startsWith('user-')) return <p className="text-sm text-muted">Someone replied</p>
  return (
    <p className="truncate text-sm">
      <a href={url} target="_blank" rel="noopener noreferrer" className="rounded-sm font-semibold hover:underline">
        {name || handle}
      </a>{' '}
      <span className="text-muted">
        @{handle}
        {children}
      </span>
    </p>
  )
}

/** Where the person finishes on X. X has no link for quoting, but shows a post that ends with another post's address as a quote of it. */
function xUrl(item: Item, text: string, action: Action) {
  const post = action === 'repost' ? { text: `${text}\n${item.url}` } : { in_reply_to: item.post_id, text }
  return `https://x.com/intent/tweet?${Object.entries(post).map(([k, v]) => `${k}=${encodeURIComponent(v)}`).join('&')}`
}

const isLong = (text: string) => text.length > 420 || text.split('\n').length > 10

/** Long posts open folded, so a column can be scanned. */
export function PostText({ text }: { text: string }) {
  const long = isLong(text)
  const [open, setOpen] = useState(!long)
  return (
    <>
      <p className={`mt-0.5 text-[15px] leading-[1.45] break-words whitespace-pre-line ${open ? '' : 'line-clamp-8'}`}>{text}</p>
      {!open && (
        <button className="mt-1 text-sm font-medium text-link hover:underline" onClick={() => setOpen(true)}>
          Show more
        </button>
      )}
    </>
  )
}

/** One line for a hint or a reason, in place of whatever asked for it. */
function AskLine(props: { label: string; placeholder: string; submit: string; onSubmit: (v: string) => void; onCancel: () => void }) {
  const [value, setValue] = useState('')
  return (
    <form
      className="flex flex-wrap gap-2"
      onSubmit={(e) => {
        e.preventDefault()
        props.onSubmit(value.trim())
      }}
      onKeyDown={(e) => e.key === 'Escape' && props.onCancel()}
    >
      <Input
        autoFocus
        fullWidth
        variant="secondary"
        aria-label={props.label}
        placeholder={props.placeholder}
        value={value}
        onChange={(e) => setValue(e.target.value)}
        className="min-w-0"
      />
      <Button type="submit" size="sm" className="h-9">
        {props.submit}
      </Button>
      <Button size="sm" variant="ghost" className="h-9" onPress={props.onCancel}>
        Cancel
      </Button>
    </form>
  )
}

export function SkippedStrip({ item, onUndo }: { item: Item; onUndo: () => void }) {
  const [asking, setAsking] = useState(false)
  const [noted, setNoted] = useState(false)
  const note = async (reason: string) => {
    setAsking(false)
    if (!reason) return
    try {
      await api.skip(item.post_id, reason)
      setNoted(true)
    } catch (e) {
      toast.danger((e as Error).message)
    }
  }
  return (
    <div className="settle rounded-xl border border-dashed border-border px-4 py-2">
      {asking ? (
        <AskLine label="Why you skipped it" placeholder="Why? Later drafts learn from it" submit="Save" onSubmit={note} onCancel={() => setAsking(false)} />
      ) : (
        <div className="flex items-center gap-1 text-sm text-muted">
          <span className="min-w-0 flex-1 truncate">Skipped @{item.author_username}</span>
          <Button size="sm" variant="ghost" isDisabled={noted} onPress={() => setAsking(true)}>
            {noted ? 'Reason saved' : 'Say why'}
          </Button>
          <Button size="sm" variant="ghost" autoFocus onPress={onUndo} className="text-accent">
            Undo
          </Button>
        </div>
      )}
    </div>
  )
}

export function Card({ item, onSkip, onSent }: { item: Item; onSkip: () => void; onSent: () => void }) {
  const [drafts, setDrafts] = useState(item.drafts)
  const [thread, setThread] = useState(item.thread)
  const [pick, setPick] = useState(0)
  const [text, setText] = useState(item.drafts[0]?.text ?? '')
  const [allReplies, setAllReplies] = useState(false)
  const [asking, setAsking] = useState(false)
  const [busy, setBusy] = useState(false)

  const choose = (i: number, from = drafts) => {
    setPick(i)
    setText(from[i]?.text ?? '')
  }
  const length = xLength(text)
  const suggested: Action = item.suggested_action ?? 'reply'

  const send = async (action: Action) => {
    if (!text.trim()) return toast.danger('Write something first')
    // A quote carries the post's link, which counts too.
    const limit = action === 'repost' ? 256 : 280
    if (length > limit) return toast.danger(`That is ${length - limit} characters too long`)
    const saved = api.send(item.post_id, text, action)
    // Opened inside the click with its final address: an iPhone then goes straight to the X app and leaves no empty page behind.
    window.open(xUrl(item, text.trim(), action), '_blank')
    try {
      await saved
      toast.success(
        action === 'reply'
          ? 'Your reply is filled in on X. Press Reply there to post it.'
          : 'Your post is filled in on X. Press Post there; the link at the end becomes the quote.',
      )
      onSent()
    } catch (e) {
      toast.danger((e as Error).message)
    }
  }

  const write = async (hint = '') => {
    setAsking(false)
    setBusy(true)
    try {
      const { drafts: written, thread } = await api.draft(item.post_id, hint)
      if (written.length) {
        // What the person typed stays, as one more to choose from.
        const typed = text.trim() && !drafts.some((d) => d.text === text)
        const yours = typed ? { mode: 'yours', text, context_used: '' } : drafts.find((d) => d.mode === 'yours')
        const fresh = yours ? [...written, yours] : written
        setDrafts(fresh)
        setThread(thread)
        choose(0, fresh)
      } else toast.warning('The AI would not write a reply to this post.')
    } catch (e) {
      toast.danger((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  const shown = allReplies ? thread : []
  return (
    <article className="relative rounded-xl border border-border bg-surface p-4">
      {item.reason && isLong(item.text) && <p className="mb-3 pr-8 text-[13px] leading-snug text-muted">{item.reason}</p>}
      <CloseButton aria-label={`Skip the post by @${item.author_username}`} onPress={onSkip} className="absolute top-3 right-3 max-sm:top-2 max-sm:right-2 max-sm:size-8" />

      <div className="flex gap-3">
        <div className="flex flex-col items-center">
          <Avatar name={item.author_name || item.author_username} />
          <span aria-hidden className="mt-1 w-0.5 flex-1 rounded-full bg-border" />
        </div>
        <div className="min-w-0 flex-1 pb-4">
          <div className={item.reason && isLong(item.text) ? '' : 'pr-8'}>
            <Who name={item.author_name} handle={item.author_username} url={item.url}>
              {' '}
              {ago(item.post_created_at)}
            </Who>
          </div>
          <PostText text={item.text} />
          <div className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1 text-[13px] text-muted">
            <span className="font-semibold text-accent" title="The lower of its two scores: what you asked for, and something concrete">
              Score {item.score}
            </span>
            <span>{compact(item.likes)} likes</span>
            <span>{compact(item.replies)} replies</span>
            {(item.heat ?? 0) >= 0.5 && (
              <Chip size="sm" color="warning" variant="soft">
                Taking off
              </Chip>
            )}
            {thread.length > 0 && (
              <button className="font-medium text-link hover:underline" aria-expanded={allReplies} onClick={() => setAllReplies(!allReplies)}>
                {allReplies ? 'Hide replies' : `Read ${thread.length}`}
              </button>
            )}
          </div>
          {shown.length > 0 && (
            <ul className="mt-3 grid gap-3 border-t border-separator pt-3">
              {shown.map((r, i) => (
                <li key={r.id ?? i}>
                  <Who name={r.author_name} handle={r.author_username} url={`https://x.com/${r.author_username}`} />
                  <p className="text-sm leading-snug break-words whitespace-pre-line">{r.text}</p>
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>

      <div className="flex gap-3">
        <Avatar name="You" you />
        <div className="min-w-0 flex-1">
          <div className="relative">
            <textarea
              className="draft block w-full rounded-lg bg-reply px-3 py-2.5 text-[15px] leading-[1.45] outline-none max-sm:text-base focus-visible:ring-2 focus-visible:ring-focus"
              aria-label={`Your reply to @${item.author_username}`}
              placeholder="Write your reply"
              rows={text ? 2 : 1}
              value={text}
              disabled={busy}
              onChange={(e) => setText(e.target.value)}
            />
            {busy && <Spinner size="sm" className="absolute top-2.5 right-2.5" />}
          </div>
          <div className="mt-2">
            {asking ? (
              <AskLine
                label={drafts.length ? 'How to change it' : 'How to write it'}
                placeholder={drafts.length ? 'Shorter, less formal…' : 'What should AI say?'}
                submit={drafts.length ? 'Rewrite' : 'Generate'}
                onSubmit={write}
                onCancel={() => setAsking(false)}
              />
            ) : (
              <div className="flex flex-wrap items-center gap-1">
                {drafts.length > 1 && (
                  <ToggleButtonGroup
                    size="sm"
                    isDetached
                    disallowEmptySelection
                    selectionMode="single"
                    aria-label="Draft"
                    selectedKeys={[String(pick)]}
                    onSelectionChange={(keys) => choose(Number([...keys][0]))}
                  >
                    {drafts.map((_, i) => (
                      <ToggleButton key={i} id={String(i)}>
                        {label(drafts, i)}
                      </ToggleButton>
                    ))}
                  </ToggleButtonGroup>
                )}
                {!drafts.length && (
                  <Button size="sm" variant="secondary" isDisabled={busy} onPress={() => write()}>
                    {busy ? 'Writing…' : 'Generate reply'}
                  </Button>
                )}
                <Button size="sm" variant="tertiary" isDisabled={busy} onPress={() => setAsking(true)}>
                  {drafts.length ? 'Rewrite' : 'Tell AI how'}
                </Button>
                {length > 200 && <span className={`ml-auto text-[13px] ${length > 280 ? 'font-semibold text-danger' : 'text-muted'}`}>{280 - length}</span>}
              </div>
            )}
          </div>
          {drafts[pick]?.context_used && <p className="mt-1.5 text-[13px] leading-snug text-muted">Draws on: {drafts[pick].context_used}</p>}
          {text.trim() && !asking && (
            <div className="mt-4 flex gap-2">
              <Button size="sm" variant={suggested === 'reply' ? 'primary' : 'tertiary'} onPress={() => send('reply')}>
                Reply
              </Button>
              <Button size="sm" variant={suggested === 'repost' ? 'primary' : 'tertiary'} onPress={() => send('repost')}>
                Quote
              </Button>
            </div>
          )}
        </div>
      </div>
    </article>
  )
}
