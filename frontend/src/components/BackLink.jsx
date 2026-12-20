import { useSite } from '../lib/site.js'

// To the page the visitor came from, or home when they opened this page directly.
export default function BackLink() {
  const { back } = useSite()
  if (!back) return null
  return (
    <button
      onClick={back}
      className="flex shrink-0 items-center gap-1.5 rounded-lg py-1.5 pr-2 font-display text-sm font-bold text-mute transition hover:text-teal"
    >
      <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
        <path d="m15 5-7 7 7 7" />
      </svg>
      Back
    </button>
  )
}
