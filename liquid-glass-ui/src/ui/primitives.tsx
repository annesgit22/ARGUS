/**
 * The plain building blocks of the design system: panels, pills, bars, notices, empty states.
 *
 * Following the Liquid Glass layout rules, these are *not* glass: the layout boxes are plain,
 * translucent elements that let the colour field through, and the glass is kept for the controls
 * (buttons, tabs, inputs, selects, checkboxes, dialogs, toasts) and the small stat cards.
 */
import { HugeiconsIcon } from '@hugeicons/react'
import { ArrowRight01Icon } from '@hugeicons/core-free-icons'
import type { HTMLAttributes, ReactNode } from 'react'

export const cx = (...parts: (string | false | null | undefined)[]) => parts.filter(Boolean).join(' ')

/* ------------------------------------------------------------------- panel */

export function Panel({
  title,
  subtitle,
  actions,
  children,
  className,
  bodyClassName,
  ...rest
}: {
  title?: ReactNode
  subtitle?: ReactNode
  actions?: ReactNode
  children?: ReactNode
  className?: string
  bodyClassName?: string
} & Omit<HTMLAttributes<HTMLElement>, 'title'>) {
  return (
    <section className={cx('panel flex min-w-0 flex-col', className)} {...rest}>
      {(title || actions) && (
        <header className="flex flex-wrap items-center gap-x-3 gap-y-2 px-5 pt-4 pb-3">
          <div className="min-w-0 flex-1">
            {title && <SectionTitle>{title}</SectionTitle>}
            {subtitle && <p className="mt-1 text-[12.5px] leading-relaxed text-ink-muted">{subtitle}</p>}
          </div>
          {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
        </header>
      )}
      {children != null && (
        <div className={cx('min-w-0 px-5 pb-5', !title && !actions && 'pt-5', bodyClassName)}>{children}</div>
      )}
      {children == null && <div className="pb-1" />}
    </section>
  )
}

export function SectionTitle({ children, className }: { children: ReactNode; className?: string }) {
  return (
    <h3 className={cx('m-0 text-[11.5px] font-semibold tracking-[0.09em] text-ink-faint uppercase', className)}>
      {children}
    </h3>
  )
}

/* -------------------------------------------------------------------- pill */

export type Tone = 'neutral' | 'good' | 'warn' | 'bad' | 'info' | 'accent'

const toneClass: Record<Tone, string> = {
  neutral: 'text-ink-muted bg-surface-strong border-line',
  good: 'text-good bg-good-soft border-transparent',
  warn: 'text-warn bg-warn-soft border-transparent',
  bad: 'text-bad bg-bad-soft border-transparent',
  info: 'text-info bg-info-soft border-transparent',
  accent: 'text-accent bg-accent-soft border-transparent',
}

/** A small status chip (plain, not glass: the kit's GlassBadge holds one flowing word). */
export function Pill({
  tone = 'neutral',
  children,
  className,
  title,
}: {
  tone?: Tone
  children: ReactNode
  className?: string
  title?: string
}) {
  return (
    <span
      title={title}
      className={cx(
        'inline-flex max-w-full items-center gap-1 rounded-full border px-2 py-[1px] align-middle text-[11px] leading-[18px] font-medium whitespace-nowrap',
        toneClass[tone],
        className,
      )}
    >
      {children}
    </span>
  )
}

/** A status dot: online, loading (pulsing) or offline. */
export function Dot({ state }: { state: 'online' | 'loading' | 'offline' }) {
  return (
    <span
      aria-hidden
      className={cx(
        'inline-block size-2.5 shrink-0 rounded-full',
        state === 'online' && 'bg-good shadow-[0_0_0_3px_var(--good-soft)]',
        state === 'loading' && 'pulse-dot bg-warn shadow-[0_0_0_3px_var(--warn-soft)]',
        state === 'offline' && 'bg-ink-faint/50',
      )}
    />
  )
}

/* ---------------------------------------------------------------- measures */

/** The confidence bar the original UI drew beside every score. */
export function ConfidenceBar({ value, label, className }: { value: number; label?: ReactNode; className?: string }) {
  const width = Math.max(0, Math.min(100, 100 * (value || 0)))
  return (
    <span className={cx('inline-flex items-center gap-2 align-middle', className)}>
      <span
        role="meter"
        aria-valuemin={0}
        aria-valuemax={1}
        aria-valuenow={value}
        aria-label="Confidence"
        className="relative inline-block h-1.5 w-[70px] overflow-hidden rounded-full bg-line"
      >
        <i className="absolute inset-y-0 left-0 rounded-full bg-accent" style={{ width: `${width.toFixed(0)}%` }} />
      </span>
      <span className="font-mono text-[12px] tabular-nums">{label ?? (value ?? 0).toFixed(2)}</span>
    </span>
  )
}

/** A thin determinate progress bar for exploration jobs. */
export function ProgressBar({ fraction, className }: { fraction: number; className?: string }) {
  return (
    <div
      role="progressbar"
      aria-valuemin={0}
      aria-valuemax={100}
      aria-valuenow={Math.round(100 * (fraction || 0))}
      className={cx('h-[3px] w-full overflow-hidden rounded-full bg-line', className)}
    >
      <div
        className="h-full rounded-full bg-accent transition-[width] duration-300 ease-out"
        style={{ width: `${100 * (fraction || 0)}%` }}
      />
    </div>
  )
}

export function Spinner({ size = 18, className }: { size?: number; className?: string }) {
  return (
    <span
      role="status"
      aria-label="Loading"
      className={cx('spinner inline-block rounded-full border-2 border-line-strong border-t-accent', className)}
      style={{ width: size, height: size }}
    />
  )
}

/* ----------------------------------------------------------------- notices */

export function Notice({
  tone,
  children,
  className,
}: {
  tone: 'error' | 'success' | 'info' | 'warn'
  children: ReactNode
  className?: string
}) {
  const map = {
    error: 'bg-bad-soft text-bad border-bad/25',
    success: 'bg-good-soft text-good border-good/25',
    info: 'bg-info-soft text-info border-info/25',
    warn: 'bg-warn-soft text-warn border-warn/25',
  } as const
  return (
    <div
      role={tone === 'error' ? 'alert' : 'status'}
      className={cx('rounded-2xl border px-4 py-3 text-[13px] leading-relaxed break-words', map[tone], className)}
    >
      {children}
    </div>
  )
}

export function EmptyState({
  icon,
  title,
  children,
  className,
}: {
  icon?: ReactNode
  title: ReactNode
  children?: ReactNode
  className?: string
}) {
  return (
    <div className={cx('flex flex-col items-center justify-center gap-2 px-6 py-10 text-center', className)}>
      {icon && (
        <div className="mb-1 grid size-12 place-items-center rounded-2xl border border-line bg-surface-strong text-ink-faint [&_svg]:size-6">
          {icon}
        </div>
      )}
      <div className="text-[13.5px] font-semibold text-ink-muted">{title}</div>
      {children && <div className="max-w-sm text-[12.5px] leading-relaxed text-ink-faint">{children}</div>}
    </div>
  )
}

/* ------------------------------------------------------------- disclosure */

/** A native <details>, restyled: keyboard and find-in-page keep working. */
export function Disclosure({
  summary,
  children,
  defaultOpen,
  className,
}: {
  summary: ReactNode
  children: ReactNode
  defaultOpen?: boolean
  className?: string
}) {
  return (
    <details
      className={cx('disclosure group mb-2 rounded-2xl border border-line bg-surface-strong/70', className)}
      open={defaultOpen}
    >
      <summary className="flex items-center gap-2 rounded-2xl px-4 py-2.5 text-[13px] font-semibold select-none hover:bg-accent-soft">
        <span className="chev text-ink-faint [&_svg]:size-3.5">
          <HugeiconsIcon icon={ArrowRight01Icon} />
        </span>
        <span className="min-w-0 flex-1">{summary}</span>
      </summary>
      <div className="px-4 pb-3">{children}</div>
    </details>
  )
}

/* -------------------------------------------------------------------- code */

export function CodeBlock({ children, className }: { children: ReactNode; className?: string }) {
  return (
    <pre
      className={cx(
        'm-0 overflow-auto rounded-2xl border border-line bg-surface-strong p-4 font-mono text-[12.5px] leading-relaxed break-words whitespace-pre-wrap',
        className,
      )}
    >
      {children}
    </pre>
  )
}

export function Mono({ children, className, title }: { children: ReactNode; className?: string; title?: string }) {
  return (
    <span title={title} className={cx('font-mono text-[12px]', className)}>
      {children}
    </span>
  )
}

/* ------------------------------------------------------------------- table */

/** The scrolling frame every data table sits in (sticky header, rounded edge). */
export function TableFrame({
  children,
  maxHeight = 460,
  className,
}: {
  children: ReactNode
  maxHeight?: number | string
  className?: string
}) {
  return (
    <div
      className={cx('scroll-fade overflow-auto rounded-2xl border border-line bg-surface-strong/50', className)}
      style={{ maxHeight }}
    >
      {children}
    </div>
  )
}
