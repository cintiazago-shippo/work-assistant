import { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react'

import { bridge } from '@/shared/bridge'
import { cn } from '@/shared/ui/cn'

import type { Deck, LevelCounts, Slide, SlideItem } from './api'
import { LEVELS } from './RatingChip'

const W = 1280
const H = 720

/** Full screen when the app runs in Electron; nothing in tests or a browser. */
function presenting(on: boolean) {
  try {
    void bridge()
      .setPresenting(on)
      .catch(() => undefined)
  } catch {
    // outside the desktop app
  }
}

/**
 * Present mode (F8 IMP-FR-20, M3.5-D4, S3.5.5): the period's slides, one at a time, full
 * screen, light theme. → / Space / PageDown next, ← / PageUp back, Home / End, Esc leaves.
 */
export function PresentMode({
  deck,
  pending,
  error,
  onClose,
}: {
  deck?: Deck
  pending: boolean
  error: boolean
  onClose: () => void
}) {
  const [index, setIndex] = useState(0)
  const [scale, setScale] = useState(1)
  const root = useRef<HTMLDivElement>(null)
  const count = deck?.slides.length ?? 0

  const go = useCallback((to: number) => setIndex(Math.max(0, Math.min(count - 1, to))), [count])

  useEffect(() => {
    presenting(true)
    root.current?.focus()
    let unsubscribe = () => {}
    try {
      unsubscribe = bridge().onLeftFullScreen(onClose)
    } catch {
      // outside the desktop app
    }
    return () => {
      unsubscribe()
      presenting(false)
    }
  }, [onClose])

  useLayoutEffect(() => {
    const fit = () => setScale(Math.min(window.innerWidth / W, window.innerHeight / H))
    fit()
    window.addEventListener('resize', fit)
    return () => window.removeEventListener('resize', fit)
  }, [])

  const onKey = (event: React.KeyboardEvent) => {
    const keys: Record<string, () => void> = {
      ArrowRight: () => go(index + 1),
      ' ': () => go(index + 1),
      PageDown: () => go(index + 1),
      ArrowLeft: () => go(index - 1),
      PageUp: () => go(index - 1),
      Home: () => go(0),
      End: () => go(count - 1),
      Escape: onClose,
    }
    const run = keys[event.key]
    if (!run) return
    event.preventDefault()
    event.stopPropagation()
    run()
  }

  const slide = deck?.slides[index]
  return (
    <div
      ref={root}
      role="dialog"
      aria-modal="true"
      aria-label="Present mode"
      tabIndex={-1}
      onKeyDown={onKey}
      className="fixed inset-0 z-50 flex items-center justify-center bg-zinc-100 text-zinc-900 outline-none"
      style={{ colorScheme: 'light' }}
    >
      {!deck || !slide ? (
        <p className="text-sm text-zinc-600">
          {pending ? 'Preparing the slides…' : error ? 'Couldn’t load the slides.' : 'No slides.'}
        </p>
      ) : (
        <div style={{ width: W * scale, height: H * scale }} className="relative overflow-hidden">
          <section
            aria-roledescription="slide"
            aria-label={`${slide.heading}, slide ${index + 1} of ${count}`}
            className="absolute top-0 left-0 flex flex-col bg-white font-sans"
            style={{ width: W, height: H, transform: `scale(${scale})`, transformOrigin: '0 0' }}
          >
            <SlideView slide={slide} deck={deck} index={index} count={count} onClose={onClose} />
          </section>
        </div>
      )}
    </div>
  )
}

function SlideView({
  slide,
  deck,
  index,
  count,
  onClose,
}: {
  slide: Slide
  deck: Deck
  index: number
  count: number
  onClose: () => void
}) {
  const isTitle = slide.kind === 'title'
  return (
    <>
      <div className="flex flex-1 flex-col px-16 pt-12 pb-16">
        {!isTitle && (
          <div className="flex items-center gap-3 text-sm text-zinc-600">
            <span className="font-semibold text-indigo-600">{deck.title}</span>
            <span className="flex-1" />
            <span>
              {index + 1} / {count}
            </span>
            <button
              type="button"
              aria-label="Leave present mode"
              onClick={onClose}
              className="h-8 rounded-md border border-zinc-200 px-2.5 text-[13px] text-zinc-700"
            >
              Esc
            </button>
          </div>
        )}
        <Body slide={slide} />
      </div>
      <div className="absolute right-16 bottom-[22px] left-16 flex items-center gap-4 text-[13px] text-zinc-500">
        <span>{deck.footer}</span>
        <span className="flex-1" />
        <span>{index === count - 1 ? 'Esc to leave' : '← → or Space to move'}</span>
        <div role="img" aria-label={`Slide ${index + 1} of ${count}`} className="flex gap-[5px]">
          {deck.slides.map((s, i) => (
            <span
              key={`${s.kind}-${i}`}
              className={cn(
                'h-1.5 rounded-full',
                i === index ? 'w-[18px] bg-indigo-600' : 'w-1.5 bg-zinc-300',
              )}
            />
          ))}
        </div>
      </div>
    </>
  )
}

const H1 = 'mt-7 mb-1.5 text-[40px] font-semibold tracking-tight'
const SUB = 'mb-6 text-lg text-zinc-600'

function Body({ slide }: { slide: Slide }) {
  switch (slide.kind) {
    case 'title':
      return (
        <div className="flex flex-1 flex-col justify-center pb-10">
          <div className="text-base font-semibold tracking-wider text-indigo-600 uppercase">
            Impact
          </div>
          <h1 className="mt-3.5 mb-2 text-[64px] font-semibold tracking-tight">{slide.heading}</h1>
          {slide.subheading && <p className="text-[22px] text-zinc-600">{slide.subheading}</p>}
          {slide.name && <p className="mt-9 text-[22px]">{slide.name}</p>}
        </div>
      )
    case 'summary':
    case 'reviews':
      return (
        <>
          <h1 className={cn(H1, 'mb-6')}>{slide.heading}</h1>
          <div
            className={cn('grid gap-4', slide.kind === 'summary' ? 'grid-cols-4' : 'grid-cols-3')}
          >
            {slide.tiles.map((t) => (
              <div
                key={t.label}
                className="flex flex-col gap-1 rounded-2xl border border-zinc-200 px-5 py-4"
              >
                <span className="text-base text-zinc-600">{t.label}</span>
                <span className="text-[34px] font-semibold tracking-tight">{t.value}</span>
                {t.change && (
                  <span
                    className={cn(
                      'text-[15px]',
                      t.change.tone === 'flat'
                        ? 'text-zinc-500'
                        : t.change.good
                          ? 'text-emerald-700'
                          : 'text-rose-700',
                    )}
                  >
                    {t.change.text}
                  </span>
                )}
              </div>
            ))}
          </div>
          {slide.authors.length > 0 && (
            <div className="mt-7 flex flex-col gap-2 text-xl">
              {slide.authors.map((a) => (
                <div key={a.author} className="flex max-w-[720px] border-t border-zinc-100 pt-2">
                  <span className="flex-1">{a.author}</span>
                  <span className="text-zinc-600">
                    {a.prs} PR{a.prs === 1 ? '' : 's'} · {a.comments} comments
                  </span>
                </div>
              ))}
            </div>
          )}
        </>
      )
    case 'complexity':
      return (
        <>
          <h1 className={cn(H1, 'mb-6')}>{slide.heading}</h1>
          <div className="grid grid-cols-[2fr_1fr] gap-7">
            <div className="flex flex-col gap-6">
              {slide.prs && <Bar label="Pull requests merged" counts={slide.prs} />}
              {slide.tickets && <Bar label="Jira tickets done" counts={slide.tickets} />}
              <div className="text-base text-zinc-600">Low · Medium · High · Very high</div>
            </div>
            <div className="rounded-2xl border border-indigo-200 bg-indigo-50/60 px-6 py-5">
              <div className="text-sm font-semibold tracking-wide text-indigo-800 uppercase">
                Weighted delivery
              </div>
              <div className="mt-2 text-[72px] leading-none font-semibold text-indigo-950">
                {slide.weighted}
              </div>
              {slide.weighted_change && (
                <div
                  className={cn(
                    'mt-2 text-xl font-medium',
                    slide.weighted_change.tone === 'flat'
                      ? 'text-zinc-500'
                      : slide.weighted_change.good
                        ? 'text-emerald-700'
                        : 'text-rose-700',
                  )}
                >
                  {slide.weighted_change.text}
                </div>
              )}
              {slide.subheading && (
                <div className="mt-2.5 text-base text-zinc-700">{slide.subheading}</div>
              )}
            </div>
          </div>
        </>
      )
    case 'highlights':
      return (
        <>
          <h1 className={H1}>{slide.heading}</h1>
          {slide.subheading && <p className={SUB}>{slide.subheading}</p>}
          <div className="grid grid-cols-2 gap-5">
            {slide.cards.map((c) => (
              <Card key={c.id} item={c} />
            ))}
          </div>
          {slide.items.length > 0 && (
            <div className="mt-5 flex flex-wrap gap-x-7 gap-y-2.5 text-base text-zinc-700">
              {slide.items.map((i) => (
                <span key={i.id} className="inline-flex items-center gap-2">
                  <Level level={i.level} small />
                  <a href={i.url} target="_blank" rel="noreferrer" className="hover:underline">
                    {i.title}
                  </a>
                  {i.note && <span className="text-zinc-600">: {i.note}</span>}
                </span>
              ))}
            </div>
          )}
        </>
      )
    case 'epic':
      return (
        <>
          <div className="mt-7 mb-1.5 flex items-center gap-3.5">
            <h1 className="text-[40px] font-semibold tracking-tight">{slide.heading}</h1>
            {slide.level && <Level level={slide.level} />}
          </div>
          <p className={SUB}>
            {slide.subheading}
            {slide.url && (
              <>
                {' · '}
                <a
                  href={slide.url}
                  target="_blank"
                  rel="noreferrer"
                  className="text-indigo-600 hover:underline"
                >
                  Epic in Jira ↗
                </a>
              </>
            )}
          </p>
          <div className="flex flex-col gap-3 text-xl">
            {slide.items.map((i) => (
              <div key={i.id} className="flex items-baseline gap-3.5">
                <span className="w-24 flex-none">
                  <Level level={i.level} />
                </span>
                <div>
                  <a
                    href={i.url}
                    target="_blank"
                    rel="noreferrer"
                    className="font-medium hover:underline"
                  >
                    {i.ref.includes('#') ? i.title : `${i.ref} ${i.title}`} ↗
                  </a>
                  {i.note && <div className="mt-0.5 text-base text-zinc-700">{i.note}</div>}
                </div>
              </div>
            ))}
            {slide.more > 0 && <div className="text-base text-zinc-500">and {slide.more} more</div>}
          </div>
        </>
      )
    case 'other':
      return (
        <>
          <h1 className={cn(H1, 'mb-6')}>{slide.heading}</h1>
          <div className="flex max-w-[960px] flex-col gap-2.5 text-xl">
            {slide.groups.map((g) => (
              <div key={g.title} className="flex gap-4 border-t border-zinc-100 pt-2.5">
                <span className="flex-1">{g.title}</span>
                <span className="text-zinc-600">{g.counts}</span>
              </div>
            ))}
          </div>
        </>
      )
    case 'closing':
      return (
        <>
          <h1 className={cn(H1, 'mb-6')}>{slide.heading}</h1>
          <div className="mb-8 flex gap-11">
            <Big value={slide.deliveries ?? 0} label="deliveries" />
            <Big value={slide.weighted ?? 0} label="weighted delivery" accent />
            {slide.tiles.map((t) => (
              <Big key={t.label} value={t.value} label={t.label} />
            ))}
          </div>
          {slide.whats_next && (
            <>
              <div className="mb-2 text-sm font-semibold tracking-wide text-zinc-600 uppercase">
                What&apos;s next
              </div>
              <p className="max-w-[960px] text-[22px] leading-snug whitespace-pre-line">
                {slide.whats_next}
              </p>
            </>
          )}
        </>
      )
    default:
      return <h1 className={H1}>{slide.heading}</h1>
  }
}

function Big({
  value,
  label,
  accent = false,
}: {
  value: number | string
  label: string
  accent?: boolean
}) {
  return (
    <div>
      <div className={cn('text-[52px] font-semibold', accent && 'text-indigo-950')}>{value}</div>
      <div className="text-lg text-zinc-600">{label}</div>
    </div>
  )
}

function Card({ item }: { item: SlideItem }) {
  return (
    <article className="flex flex-col gap-2.5 rounded-2xl border border-zinc-200 px-5 py-5">
      <div className="flex items-center gap-2.5">
        <Level level={item.level} />
        <a
          href={item.url}
          target="_blank"
          rel="noreferrer"
          className="text-sm text-indigo-600 hover:underline"
        >
          {item.ref.replace('#', ' #')} ↗
        </a>
      </div>
      <h2 className="text-2xl leading-tight font-semibold">{item.title}</h2>
      {item.note && <p className="rounded-lg bg-yellow-50 px-3 py-2 text-lg">{item.note}</p>}
      {item.reason && <p className="text-[15px] leading-snug text-zinc-600">{item.reason}</p>}
      <div className="text-sm text-zinc-500">{item.signals}</div>
    </article>
  )
}

function Level({ level, small = false }: { level: string | null; small?: boolean }) {
  const l = LEVELS.find((x) => x.id === level)
  return (
    <span
      className={cn(
        'inline-block rounded-md font-bold whitespace-nowrap',
        small ? 'px-2 py-0.5 text-xs' : 'px-2.5 py-0.5 text-[13px]',
        l?.chip ?? 'bg-zinc-100 text-zinc-500',
      )}
    >
      {l?.label ?? 'Not rated'}
    </span>
  )
}

function Bar({ label, counts }: { label: string; counts: LevelCounts }) {
  const parts = LEVELS.map((l) => ({ ...l, n: counts[l.id] })).filter((p) => p.n > 0)
  const total = parts.reduce((s, p) => s + p.n, 0) + counts.unrated
  return (
    <div>
      <div className="mb-2 flex text-xl">
        <span className="flex-1 font-medium">{label}</span>
        <span>{total}</span>
      </div>
      <div
        role="img"
        aria-label={`${label}: ${parts.map((p) => `${p.label} ${p.n}`).join(', ')}`}
        className="flex h-10 gap-[3px] overflow-hidden rounded-lg text-base font-bold"
      >
        {parts.map((p) => (
          <div
            key={p.id}
            style={{ flex: `${p.n} 1 0` }}
            className={cn('flex items-center justify-center', p.chip)}
          >
            {p.n}
          </div>
        ))}
        {counts.unrated > 0 && (
          <div
            style={{ flex: `${counts.unrated} 1 0` }}
            className="flex items-center justify-center bg-zinc-100 text-zinc-500"
          >
            {counts.unrated}
          </div>
        )}
        {total === 0 && <div className="flex-1 bg-zinc-100" />}
      </div>
    </div>
  )
}
