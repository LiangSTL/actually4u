import { Button, Spinner, toast } from '@heroui/react'
import { useRef, useState, type PointerEvent as Press } from 'react'

import { api, minutes, type Item, type Status } from './api'
import { Card, SkippedStrip } from './Card'

const MENTIONS = 'Mentions'
const PAGE = 15

type Shared = {
  onCount: (to: 'sent' | 'skipped', by: number) => void
  onMore: () => Promise<void>
  /** Left out where there is nothing to search for, as on the Older page. */
  search?: { status: Status | null; run: (column: string) => Promise<void> }
}
type Props = { items: Item[]; columns: string[]; spare: Record<string, number>; arranged?: string[]; onArrange?: (names: string[]) => void } & Shared

export default function Board({ items, columns, spare, arranged = [], onArrange, ...shared }: Props) {
  const of = (i: Item) => i.direction || MENTIONS
  const names = [...new Set([...columns, ...items.map(of)])]
  const place = (n: string) => (arranged.includes(n) ? arranged.indexOf(n) : arranged.length)
  // Columns stay where they are in the page and only change place on screen, so each keeps its scroll position.
  const [dom] = useState(() => [...names].sort((a, b) => place(a) - place(b)))
  const all = [...dom.filter((n) => names.includes(n)), ...names.filter((n) => !dom.includes(n))]
  const [moved, setMoved] = useState<string[] | null>(null)
  const order = moved ?? [...all].sort((a, b) => place(a) - place(b))
  const [dragging, setDragging] = useState('')
  const main = useRef<HTMLElement>(null)

  const shift = (from: string[], name: string, to: number) => {
    const next = from.filter((n) => n !== name)
    next.splice(to, 0, name)
    return next
  }
  const drag = (name: string) => (e: Press) => {
    if (e.button) return
    e.preventDefault()
    let now = order
    setDragging(name)
    const move = (ev: PointerEvent) => {
      const box = main.current!.getBoundingClientRect()
      if (ev.clientX > box.right - 48) main.current!.scrollBy({ left: 24 })
      if (ev.clientX < box.left + 48) main.current!.scrollBy({ left: -24 })
      const over = [...main.current!.children].find((c) => {
        const r = c.getBoundingClientRect()
        return ev.clientX >= r.left && ev.clientX <= r.right
      }) as HTMLElement | undefined
      const to = now.indexOf(over?.dataset.column ?? '')
      if (to < 0 || now[to] === name) return
      now = shift(now, name, to)
      setMoved(now)
    }
    const drop = () => {
      window.removeEventListener('pointermove', move)
      window.removeEventListener('pointerup', drop)
      window.removeEventListener('pointercancel', drop)
      setDragging('')
      if (now !== order) onArrange?.(now)
    }
    window.addEventListener('pointermove', move)
    window.addEventListener('pointerup', drop)
    window.addEventListener('pointercancel', drop)
  }
  const nudge = (name: string, by: number) => {
    const to = order.indexOf(name) + by
    if (to < 0 || to >= order.length) return
    const next = shift(order, name, to)
    setMoved(next)
    onArrange?.(next)
  }

  return (
    <main
      ref={main}
      className="grid min-h-0 flex-1 auto-cols-[min(100%,24rem)] grid-flow-col gap-4 overflow-x-auto px-4 max-sm:snap-x max-sm:snap-mandatory sm:auto-cols-[minmax(23rem,1fr)] sm:px-6"
    >
      {all.map((name) => (
        <Column
          key={name}
          name={name}
          place={order.indexOf(name)}
          dragging={dragging === name}
          handle={onArrange && all.length > 1 ? { onPointerDown: drag(name), nudge: (by) => nudge(name, by) } : undefined}
          items={items.filter((i) => of(i) === name)} spare={columns.includes(name) ? (spare[name] ?? 0) : 0} {...shared} />
      ))}
    </main>
  )
}

type Handle = { onPointerDown: (e: Press) => void; nudge: (by: number) => void }

function Column({
  name,
  items,
  spare,
  place,
  dragging,
  handle,
  onCount,
  onMore,
  search,
}: { name: string; items: Item[]; spare: number; place: number; dragging: boolean; handle?: Handle } & Shared) {
  const [skipped, setSkipped] = useState<Set<string>>(new Set())
  const [sent, setSent] = useState<Set<string>>(new Set())
  const [shown, setShown] = useState(PAGE)
  const [drafting, setDrafting] = useState(false)
  const more = async () => {
    setDrafting(true)
    try {
      await api.more(name)
      setShown((n) => n + PAGE)
      await onMore()
    } catch (e) {
      toast.danger((e as Error).message)
    } finally {
      setDrafting(false)
    }
  }
  const left = items.filter((i) => !sent.has(i.post_id))
  const looking = search?.status?.looking_for === name
  const busy = drafting || !!search?.status?.running

  // Skipping is instant; the card shrinks to a strip in the same place, where it can be undone.
  const mark = async (item: Item, skip: boolean) => {
    const set = (on: boolean) =>
      setSkipped((old) => {
        const next = new Set(old)
        if (on) next.add(item.post_id)
        else next.delete(item.post_id)
        return next
      })
    set(skip)
    onCount('skipped', skip ? 1 : -1)
    try {
      await (skip ? api.skip(item.post_id) : api.restore(item.post_id))
    } catch (e) {
      set(!skip)
      onCount('skipped', skip ? -1 : 1)
      toast.danger((e as Error).message)
    }
  }

  return (
    <section
      aria-label={name}
      data-column={name}
      style={{ order: place }}
      className={`flex min-h-0 min-w-0 flex-col transition-opacity max-sm:snap-center ${dragging ? 'opacity-50' : ''}`}
    >
      <h2 className="flex items-center gap-2 px-1 pt-3.5 pb-1.5 text-[15px] font-semibold max-sm:pt-5 max-sm:pb-3">
        {name}
        <span className="font-normal text-muted">{left.filter((i) => !skipped.has(i.post_id)).length || ''}</span>
        {handle && (
          <button
            aria-label={`Move ${name}. Drag it, or use the left and right arrow keys.`}
            title="Drag to move this column"
            onPointerDown={handle.onPointerDown}
            onKeyDown={(e) => {
              if (e.key === 'ArrowLeft') handle.nudge(-1)
              if (e.key === 'ArrowRight') handle.nudge(1)
            }}
            className="ml-auto grid size-8 cursor-grab touch-none place-items-center rounded-lg text-muted hover:bg-default hover:text-foreground focus-visible:ring-2 focus-visible:ring-focus focus-visible:outline-none active:cursor-grabbing max-sm:hidden"
          >
            <svg aria-hidden viewBox="0 0 16 16" className="size-4" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round">
              <path d="M2.5 4h11M2.5 8h11M2.5 12h11" />
            </svg>
          </button>
        )}
      </h2>
      <div className="grid min-h-0 flex-1 grid-cols-1 content-start gap-3 overflow-y-auto pb-6 [scrollbar-color:var(--border)_transparent] [scrollbar-width:thin] max-sm:[scrollbar-width:none]">
        {left.slice(0, shown).map((item) =>
          skipped.has(item.post_id) ? (
            <SkippedStrip key={item.post_id} item={item} onUndo={() => mark(item, false)} />
          ) : (
            <Card
              key={item.post_id}
              item={item}
              onSkip={() => mark(item, true)}
              onSent={() => {
                setSent((old) => new Set(old).add(item.post_id))
                onCount('sent', 1)
              }}
            />
          ),
        )}
        {left.length > shown && (
          <Button variant="tertiary" fullWidth onPress={() => setShown(shown + PAGE)}>
            Show {Math.min(PAGE, left.length - shown)} more
          </Button>
        )}
        {!left.length && <p className="rounded-xl border border-dashed border-border px-4 py-8 text-center text-sm text-muted">You have seen everything here.</p>}
        {left.length <= shown && search && (
          <div className="text-center">
            <Button variant="outline" fullWidth isDisabled={busy} onPress={spare ? more : () => search.run(name)}>
              {(drafting || looking) && <Spinner size="sm" />}
              {drafting ? 'Writing drafts…' : looking ? 'Looking for more…' : 'Find more'}
            </Button>
            <p className="mt-1.5 text-[13px] text-muted">
              {drafting || (spare && !looking)
                ? `${spare} good ${spare === 1 ? 'post is' : 'posts are'} already found. Takes about a minute.`
                : busy && !looking
                  ? 'Waiting for the current search to finish.'
                  : `Searches X for this column only. Takes about ${minutes(search.status?.column_minutes ?? 1)}.`}
            </p>
          </div>
        )}
      </div>
    </section>
  )
}
