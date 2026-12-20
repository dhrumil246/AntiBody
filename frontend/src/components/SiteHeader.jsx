import ThemeToggle from './ThemeToggle.jsx'
import BackLink from './BackLink.jsx'
import { Wordmark } from './ui.jsx'

export function GitHubMark({ size = 20 }) {
  return (
    <svg width={size} height={size} viewBox="0 0 16 16" fill="currentColor" aria-hidden="true">
      <path d="M8 0a8 8 0 0 0-2.53 15.59c.4.07.55-.17.55-.38v-1.49c-2.23.48-2.7-.95-2.7-.95-.36-.93-.89-1.17-.89-1.17-.73-.5.05-.49.05-.49.8.06 1.23.83 1.23.83.72 1.22 1.88.87 2.34.66.07-.52.28-.87.5-1.07-1.77-.2-3.64-.89-3.64-3.95 0-.87.31-1.59.83-2.15-.08-.2-.36-1.01.08-2.12 0 0 .67-.21 2.2.82a7.6 7.6 0 0 1 4 0c1.53-1.03 2.2-.82 2.2-.82.44 1.11.16 1.92.08 2.12.52.56.82 1.28.82 2.15 0 3.07-1.87 3.75-3.65 3.95.29.25.54.73.54 1.48v2.19c0 .21.15.46.55.38A8 8 0 0 0 8 0Z" />
    </svg>
  )
}

// account: { ready, hosted, login, signedIn }, see lib/account.js
export default function SiteHeader({ account, onHome, onGo, onTour, children }) {
  const link = 'transition hover:text-teal'
  return (
    <header className="relative z-10 mx-auto flex w-full max-w-6xl items-center justify-between gap-4 px-5 py-5 sm:px-10">
      <div className="flex items-center gap-2 sm:gap-4">
        <BackLink />
        <button onClick={onHome} aria-label="Antibody home">
          <Wordmark className="text-lg" />
        </button>
      </div>
      <nav aria-label="Main" className="flex items-center gap-4 font-display text-[15px] text-mute sm:gap-6">
        {children}
        {onTour && (
          <button onClick={onTour} className={`hidden md:block ${link}`}>
            Take the tour
          </button>
        )}
        {account.ready &&
          (account.signedIn ? (
            <button onClick={() => onGo('workspaces')} className="font-bold text-teal transition hover:text-ink">
              My workspaces
            </button>
          ) : (
            <>
              <button onClick={() => onGo('signin')} className={link}>
                Sign in
              </button>
              <button
                onClick={() => onGo('signup')}
                className="hidden rounded-xl bg-teal px-4 py-2 font-bold text-ground transition hover:brightness-110 sm:block"
              >
                Sign up
              </button>
            </>
          ))}
        <ThemeToggle />
      </nav>
    </header>
  )
}
