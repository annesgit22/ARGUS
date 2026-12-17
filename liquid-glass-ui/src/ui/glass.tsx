/**
 * Design-system pieces built on the Liquid Glass kit. The kit's files are used as shipped
 * (src/components/liquid-glass, copied verbatim); everything here only composes them through
 * their documented props and class names.
 */
import { HugeiconsIcon } from '@hugeicons/react'
import { Moon02Icon, Sun03Icon } from '@hugeicons/core-free-icons'
import type { ReactNode } from 'react'

import { GlassCard } from '@/components/liquid-glass'
import { toggleTheme, useTheme } from '@/lib/theme'

import { AeroButton } from './AeroButton'
import { cx } from './primitives'

/**
 * One figure on a small card of frosted glass: the kit's GlassCard is meant for exactly this
 * ("a small card of content over colour"), and the page's colour field is what it frosts.
 */
export function StatTile({
  label,
  value,
  tone,
  className,
}: {
  label: ReactNode
  value: ReactNode
  tone?: 'good' | 'warn' | 'bad' | 'info'
  className?: string
}) {
  const toneText = tone ? { good: 'text-good', warn: 'text-warn', bad: 'text-bad', info: 'text-info' }[tone] : ''
  return (
    <GlassCard className={cx('min-w-0 rounded-[22px] px-4 py-3', className)} role="group" aria-label={String(label)}>
      <b className={cx('block truncate text-[22px] leading-tight font-semibold tabular-nums', toneText)}>{value}</b>
      <small className="mt-0.5 block truncate text-[10.5px] font-semibold tracking-[0.08em] uppercase opacity-60">
        {label}
      </small>
    </GlassCard>
  )
}

export function StatGrid({ children, className }: { children: ReactNode; className?: string }) {
  return <div className={cx('grid grid-cols-[repeat(auto-fit,minmax(140px,1fr))] gap-3', className)}>{children}</div>
}

/** The light/dark switch: one icon button of clear glass. */
export function ThemeToggle({ size = 'md' }: { size?: 'sm' | 'md' | 'lg' }) {
  const theme = useTheme()
  const dark = theme === 'dark'
  return (
    <AeroButton
      size={size}
      variant="secondary"
      aria-label={dark ? 'Switch to light mode' : 'Switch to dark mode'}
      title="Toggle dark/light mode"
      icon={<HugeiconsIcon icon={dark ? Sun03Icon : Moon02Icon} />}
      onClick={() => toggleTheme()}
    />
  )
}
