import { useEffect, useState } from 'react'
import { onSoundChange, setSound, soundEnabled } from '../lib/sound.js'

export default function SoundToggle({ className = '' }) {
  const [on, setOn] = useState(soundEnabled())
  useEffect(() => onSoundChange(setOn), [])
  return (
    <button
      onClick={() => setSound(!on)}
      aria-pressed={on}
      aria-label={on ? 'Turn sound off' : 'Turn sound on'}
      title={on ? 'Sound on' : 'Sound off'}
      className={`flex h-9 w-9 items-center justify-center rounded-xl border transition ${
        on ? 'border-teal/50 bg-teal/10 text-teal' : 'border-line text-mute hover:text-ink'
      } ${className}`}
    >
      <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
        <path d="M11 5 6 9H3v6h3l5 4V5Z" />
        {on ? (
          <>
            <path d="M15.5 8.5a5 5 0 0 1 0 7" />
            <path d="M18.5 5.5a9 9 0 0 1 0 13" />
          </>
        ) : (
          <path d="m16 9 5 6m0-6-5 6" />
        )}
      </svg>
    </button>
  )
}
