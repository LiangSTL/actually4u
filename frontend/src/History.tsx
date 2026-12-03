import { Button, toast } from '@heroui/react'

import { ago, api, type Item } from './api'
import { PostText, Who } from './Card'

/** What you did with posts: the ones you answered beside the ones you skipped, latest first. */
export default function History({ items, onRestored }: { items: Item[]; onRestored: () => void }) {
  const latest = [...items].sort((a, b) => (b.decided_at ?? '').localeCompare(a.decided_at ?? ''))
  const restore = async (id: string) => {
    try {
      await api.restore(id)
      onRestored()
    } catch (e) {
      toast.danger((e as Error).message)
    }
  }
  return (
    <main className="mx-auto grid min-h-0 w-full max-w-[76rem] flex-1 auto-cols-[100%] grid-flow-col gap-4 overflow-x-auto px-4 max-sm:snap-x max-sm:snap-mandatory sm:auto-cols-fr sm:px-6">
      <Column title="Sent" empty="Replies you take to X are kept here." items={latest.filter((i) => i.status === 'sent')} />
      <Column title="Skipped" empty="Posts you skip are kept here, and you can put them back." items={latest.filter((i) => i.status === 'skipped')} onRestore={restore} />
    </main>
  )
}

function Column({ title, empty, items, onRestore }: { title: string; empty: string; items: Item[]; onRestore?: (id: string) => void }) {
  return (
    <section aria-label={title} className="flex min-h-0 min-w-0 flex-col max-sm:snap-center">
      <h2 className="flex items-baseline gap-2 px-1 pt-5 pb-3 text-[15px] font-semibold">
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
