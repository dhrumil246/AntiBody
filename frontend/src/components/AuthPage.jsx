import { useEffect, useRef, useState } from 'react'
import { signInProblem } from '../lib/account.js'
import SiteHeader, { GitHubMark } from './SiteHeader.jsx'

const COPY = {
  signup: {
    title: 'Create your account',
    text: 'Your GitHub account is your Antibody account. There is no new password to remember.',
    button: 'Sign up with GitHub',
    other: ['signin', 'Already have an account?', 'Sign in'],
  },
  signin: {
    title: 'Welcome back',
    text: 'Sign in with the GitHub account you used before to open your workspaces.',
    button: 'Sign in with GitHub',
    other: ['signup', 'New to Antibody?', 'Create an account'],
  },
}

const NEXT = [
  ['GitHub asks for your permission', 'You see what Antibody may do before you agree.'],
  ['Pick a repo', 'Or start with the example project, if there is one.'],
  ['Press Check', 'The first check reads the whole project. After that, choose new work, the entire repo or the last few commits.'],
]

// mode: 'signup' | 'signin'
export default function AuthPage({ mode, account, onHome, onGo }) {
  const [problem] = useState(() => signInProblem(new URLSearchParams(window.location.search).get('error')))
  const [leaving, setLeaving] = useState(false)
  const heading = useRef(null)
  const copy = COPY[mode]

  useEffect(() => heading.current?.focus({ preventScroll: true }), [mode])
  // Coming back with the browser's Back button can show this page as it was left.
  useEffect(() => {
    const back = () => setLeaving(false)
    window.addEventListener('pageshow', back)
    return () => window.removeEventListener('pageshow', back)
  }, [])

  const button =
    'mt-8 flex w-full items-center justify-center gap-3 rounded-2xl bg-teal px-6 py-4 text-lg font-bold text-ground transition hover:brightness-110 active:scale-[0.99]'
  const title = 'text-[clamp(2.2rem,5vw,3.2rem)] font-bold leading-[1.02] tracking-tight outline-none'

  return (
    <div className="flex min-h-screen flex-col">
      <SiteHeader account={{ ready: false }} onHome={onHome} onGo={onGo} />
      <main className="mx-auto grid w-full max-w-6xl flex-1 content-center gap-14 px-5 pb-20 pt-8 font-display sm:px-10 lg:grid-cols-[1fr_1fr] lg:gap-24">
        {!account.ready ? (
          <p role="status" className="text-mute">Loading…</p>
        ) : account.signedIn ? (
          <div className="max-w-md">
            <h1 ref={heading} tabIndex={-1} className={title}>
              {account.hosted ? "You're signed in" : 'No account needed here'}
            </h1>
            <p className="mt-5 text-lg leading-relaxed text-ink/85">
              {account.hosted
                ? `You are using Antibody as ${account.login}.`
                : "This Antibody runs on your own PC and uses the GitHub sign-in that's already on it."}
            </p>
            <button onClick={() => onGo('workspaces')} className={button}>
              Open my workspaces
            </button>
          </div>
        ) : (
          <div className="max-w-md">
            <h1 ref={heading} tabIndex={-1} className={title}>
              {copy.title}
            </h1>
            <p className="mt-5 text-lg leading-relaxed text-ink/85">{copy.text}</p>
            {problem && (
              <p role="alert" className="mt-6 rounded-xl border border-coral/40 bg-coral/8 px-4 py-3 leading-relaxed text-coral">
                {problem}
              </p>
            )}
            <a
              href="/auth/login"
              onClick={(e) => (leaving ? e.preventDefault() : setLeaving(true))}
              aria-disabled={leaving}
              className={`${button} ${leaving ? 'opacity-60' : ''}`}
            >
              <GitHubMark />
              {leaving ? 'Opening GitHub…' : copy.button}
            </a>
            <p className="mt-5 text-mute">
              {copy.other[1]}{' '}
              <button onClick={() => onGo(copy.other[0])} className="font-bold text-teal underline-offset-4 hover:underline">
                {copy.other[2]}
              </button>
            </p>
            {mode === 'signup' && (
              <p className="mt-2 text-mute">
                No GitHub account?{' '}
                <a href="https://github.com/signup" target="_blank" rel="noreferrer" className="font-bold text-teal underline-offset-4 hover:underline">
                  Get one free
                </a>
              </p>
            )}
          </div>
        )}

        {account.ready && !account.signedIn && (
          <aside className="lg:border-l lg:border-line lg:pl-14">
            {mode === 'signup' && (
              <>
                <h2 className="text-xl font-bold">What happens next</h2>
                <ol className="mb-10 mt-5 flex flex-col gap-5">
                  {NEXT.map(([step, text], i) => (
                    <li key={step} className="flex gap-4">
                      <span aria-hidden="true" className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full border-2 border-teal text-sm font-bold text-teal">
                        {i + 1}
                      </span>
                      <div>
                        <div className="font-bold leading-8">{step}</div>
                        <p className="leading-relaxed text-mute">{text}</p>
                      </div>
                    </li>
                  ))}
                </ol>
              </>
            )}
            <h2 className="text-xl font-bold">About the permission</h2>
            <p className="mt-3 max-w-md leading-relaxed text-mute">
              GitHub gives access to all your repos at once, because it has no smaller option that includes private code.
              Antibody lists their names, opens only the projects you add, and pushes only when you open a pull request.
            </p>
            <p className="mt-3 max-w-md leading-relaxed text-mute">
              Signing out ends the access. You can also remove it in your{' '}
              <a href="https://github.com/settings/applications" target="_blank" rel="noreferrer" className="font-bold text-teal underline-offset-4 hover:underline">
                GitHub settings
              </a>
              .
            </p>
          </aside>
        )}
      </main>
    </div>
  )
}
