import { Button, toast } from '@heroui/react'
import { useRef } from 'react'

import { ago, api, type Item } from './api'
import { PostText, Who } from './Card'
import ColumnTabs from './ColumnTabs'

/** What you did with posts: the ones you answered beside the ones you skipped, latest first. */
export default function History({ items, onRestored }: { items: Item[]; onRestored: () => void }) {
  const latest = [...items].sort((a, b) => (b.decided_at ?? '').localeCompare(a.decided_at ?? ''))
  const main = useRef<HTMLElement>(null)
  const sent = latest.filter((i) => i.status === 'sent')
  const skipped = latest.filter((i) => i.status === 'skipped')
  const restore = async (id: string) => {
    try {
      await api.restore(id)
      onRestored()
    } catch (e) {
      toast.danger((e as Error).message)
    }
  }
  return (
    <>
      <ColumnTabs board={main} columns={[{ name: 'Sent', count: sent.length }, { name: 'Skipped', count: skipped.length }]} />
      <main ref={main} className="mx-auto grid min-h-0 w-full max-w-[76rem] flex-1 auto-cols-[100%] grid-flow-col gap-4 overflow-x-auto px-4 max-sm:[scrollbar-width:none] max-sm:snap-x max-sm:snap-mandatory sm:auto-cols-fr sm:px-6">
        <Column title="Sent" empty="Replies you take to X are kept here." items={sent} />
        <Column title="Skipped" empty="Posts you skip are kept here, and you can put them back." items={skipped} onRestore={restore} />
      </main>
    </>
  )
}

function Column({ title, empty, items, onRestore }: { title: string; empty: string; items: Item[]; onRestore?: (id: string) => void }) {
  return (
    <section aria-label={title} data-column={title} className="flex min-h-0 min-w-0 flex-col max-sm:snap-center max-sm:snap-always max-sm:pt-3">
      <h2 className="flex items-baseline gap-2 px-1 pt-5 pb-3 text-[15px] font-semibold max-sm:hidden">
        {title}
        <span className="font-normal text-muted">{items.length || ''}</span>
      </h2>
      <ul className="grid min-h-0 flex-1 grid-cols-1 content-start gap-3 overflow-y-auto pb-6 [scrollbar-color:var(--border)_transparent] [scrollbar-width:thin] max-sm:[scrollbar-width:none]">
        {items.map((i) => (
          <li key={i.post_id} className="rounded-xl border border-border bg-surface p-4">
            <Who name={i.author_name} handle={i.author_username} url={i.url}>
              {' '}
              {ago(i.post_created_at)}
              {i.direction && `, in ${i.direction}`}
            </Who>
            <PostText text={i.text} />
            {onRestore ? (
              <div className="mt-3 flex items-center justify-between gap-3 border-t border-separator pt-3 text-sm text-muted">
                <span>{i.skip_reason || 'No reason given'}</span>
                <Button size="sm" variant="tertiary" onPress={() => onRestore(i.post_id)}>
                  Put back
                </Button>
              </div>
            ) : (
              <p className="mt-3 rounded-lg bg-reply px-3 py-2.5 text-[15px] leading-[1.45] break-words whitespace-pre-line">{i.final_text}</p>
            )}
          </li>
        ))}
        {!items.length && <li className="rounded-xl border border-dashed border-border px-4 py-8 text-center text-sm text-muted">{empty}</li>}
      </ul>
    </section>
  )
}
