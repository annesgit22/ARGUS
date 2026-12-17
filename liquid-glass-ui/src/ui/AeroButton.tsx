/**
 * The Frutiger Aero glossy glass button (styles: `.aero-btn` in src/styles.css).
 *
 *   variant  primary (blue/cyan) · success (emerald) · secondary (clear glass)
 *   size     sm 32px · md 40px · lg 48px
 *   icon     an icon beside the label; with no children it is an icon button (give it aria-label)
 *   pending  shows a spinner, sets aria-busy and ignores presses — the button's own loading state
 *
 * A plain <button>: every attribute (onClick, type, disabled, title, aria-*) passes straight through.
 */
import { forwardRef, type ButtonHTMLAttributes, type ReactNode } from 'react'

import { cx } from './primitives'

export type AeroButtonProps = {
  variant?: 'primary' | 'success' | 'secondary'
  size?: 'sm' | 'md' | 'lg'
  icon?: ReactNode
  iconPosition?: 'start' | 'end'
  pending?: boolean
} & ButtonHTMLAttributes<HTMLButtonElement>

export const AeroButton = forwardRef<HTMLButtonElement, AeroButtonProps>(function AeroButton(
  { variant = 'primary', size = 'md', icon, iconPosition = 'start', pending = false, className, children, type = 'button', onClick, ...rest },
  ref,
) {
  const iconOnly = !children && !!icon
  const mark = pending ? <span aria-hidden className="spinner inline-block size-[1em] rounded-full border-2 border-current border-t-transparent" /> : icon
  return (
    <button
      ref={ref}
      type={type}
      data-variant={variant}
      data-size={size}
      data-icon-only={iconOnly || undefined}
      aria-busy={pending || undefined}
      onClick={pending ? (e) => e.preventDefault() : onClick}
      className={cx('aero-btn', className)}
      {...rest}
    >
      {iconPosition === 'start' && mark}
      {children != null && children !== false && <span>{children}</span>}
      {iconPosition === 'end' && mark}
    </button>
  )
})
