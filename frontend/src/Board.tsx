import { Button, Spinner, toast } from '@heroui/react'
import { useState } from 'react'

import { api, type Item } from './api'
import { Card, SkippedStrip } from './Card'

const MENTIONS = 'Mentions'
const PAGE = 15

type Shared = { onCount: (to: 'sent' | 'skipped', by: number) => void; onMore: () => Promise<void> }

export default function Board({ items, columns, spare, ...shared }: { items: Item[]; columns: string[]; spare: Record<string, number> } & Shared) {
  const of = (i: Item) => i.direction || MENTIONS
  const order = [...new Set([...columns, ...items.map(of)])]
  return (
    <main className="grid min-h-0 flex-1 auto-cols-[min(100%,24rem)] grid-flow-col gap-4 overflow-x-auto px-4 max-sm:snap-x max-sm:snap-mandatory sm:auto-cols-[minmax(23rem,1fr)] sm:px-6">
      {order.map((name) => (
        <Column key={name} name={name} items={items.filter((i) => of(i) === name)} spare={columns.includes(name) ? (spare[name] ?? 0) : 0} {...shared} />
      ))}
    </main>
  )
}

function Column({ name, items, spare, onCount, onMore }: { name: string; items: Item[]; spare: number } & Shared) {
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
    <section aria-label={name} className="flex min-h-0 min-w-0 flex-col max-sm:snap-center">
      <h2 className="flex items-baseline gap-2 px-1 pt-5 pb-3 text-[15px] font-semibold">
        {name}
        <span className="font-normal text-muted">{left.filter((i) => !skipped.has(i.post_id)).length || ''}</span>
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
        {left.length <= shown && spare > 0 && (
          <Button variant="outline" fullWidth isDisabled={drafting} onPress={more}>
            {drafting && <Spinner size="sm" />}
            {drafting ? 'Writing drafts…' : `More (${spare})`}
          </Button>
        )}
        {!left.length && !spare && <p className="rounded-xl border border-dashed border-border px-4 py-8 text-center text-sm text-muted">Nothing new here right now.</p>}
      </div>
    </section>
  )
}
