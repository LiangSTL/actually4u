import { useEffect, useRef, useState, type RefObject } from 'react'

const middle = (el: Element) => {
  const r = el.getBoundingClientRect()
  return r.left + r.width / 2
}

/** On a phone one column fills the screen. These are the others: tap one, or swipe and this follows. */
export default function ColumnTabs({ board, columns }: { board: RefObject<HTMLElement | null>; columns: { name: string; count: number }[] }) {
  const bar = useRef<HTMLElement>(null)
  const [active, setActive] = useState<string | undefined>(columns[0]?.name)

  useEffect(() => {
    const main = board.current
    if (!main) return
    const follow = () => {
      const center = middle(main)
      const away = (el: Element) => Math.abs(middle(el) - center)
      const nearest = ([...main.children] as HTMLElement[]).reduce((a, b) => (away(b) < away(a) ? b : a))
      setActive(nearest.dataset.column)
    }
    main.addEventListener('scroll', follow, { passive: true })
    return () => main.removeEventListener('scroll', follow)
  }, [board])

  useEffect(() => {
    const tab = bar.current?.querySelector('[aria-current]')
    if (tab) bar.current!.scrollBy({ left: middle(tab) - middle(bar.current!), behavior: 'smooth' })
  }, [active])

  const go = (name: string) => {
    const main = board.current!
    const column = ([...main.children] as HTMLElement[]).find((c) => c.dataset.column === name)
    const still = matchMedia('(prefers-reduced-motion: reduce)').matches
    // scrollTo, not scrollBy: a relative scroll would stop at the first column on the way.
    if (column) main.scrollTo({ left: main.scrollLeft + middle(column) - middle(main), behavior: still ? 'auto' : 'smooth' })
  }

  if (columns.length < 2) return null
  return (
    <nav ref={bar} aria-label="Columns" className="flex shrink-0 gap-5 overflow-x-auto border-b border-border bg-surface px-4 [scrollbar-width:none] sm:hidden">
      {columns.map(({ name, count }) => (
        <button
          key={name}
          aria-current={name === active || undefined}
          onClick={() => go(name)}
          className="h-11 shrink-0 border-b-2 border-transparent text-[15px] whitespace-nowrap text-muted outline-none focus-visible:text-accent aria-[current]:border-accent aria-[current]:font-semibold aria-[current]:text-foreground"
        >
          {name}
          {!!count && <span className="ml-1.5 text-[13px] font-normal text-muted">{count}</span>}
        </button>
      ))}
    </nav>
  )
}
