import { checkSummary, timeAgo } from '../lib/workspaces.js'
import { count, useSite } from '../lib/site.js'
import SiteHeader from './SiteHeader.jsx'
import { Result } from './Workspaces.jsx'

// A real check of the public demo repo, open to visitors who have not signed in.
export default function ExamplePage({ account, onHome, onGo }) {
  const { example, showcase } = useSite()
  const ws = example?.workspace
  const teal = 'rounded-2xl bg-teal px-5 py-3 font-display font-bold text-ground transition hover:brightness-110'
  const plain = 'rounded-2xl border border-line px-5 py-3 font-display font-bold text-ink transition hover:border-teal hover:text-teal'
  return (
    <div className="relative min-h-screen">
      <div className="lab-bg pointer-events-none fixed inset-0" />
      <SiteHeader account={account} onHome={onHome} onGo={onGo} />
      <main className="relative mx-auto max-w-6xl px-5 pb-20 pt-4 sm:px-10">
        <p className="font-display text-mute">An example anyone can look at</p>
        <h1 className="mt-1 break-words font-display text-[clamp(1.8rem,4vw,2.8rem)] font-bold leading-tight tracking-tight">
          {ws?.repo || example?.repo || 'Example project'}
        </h1>
        {ws ? (
          <p className="mt-2 text-sm text-mute">
            {checkSummary(ws.result).title}. Last checked {timeAgo(ws.result.checked_at)} by {count(ws.result.agents.asked, 'agent')}
            {ws.result.agents.model ? ` on ${ws.result.agents.model}` : ''}.{' '}
            <a href={`https://github.com/${ws.repo}`} target="_blank" rel="noreferrer" className="font-bold text-teal underline-offset-4 hover:underline">
              See the code on GitHub
            </a>
          </p>
        ) : (
          <p className="mt-4 max-w-xl leading-relaxed text-mute">
            {example?.repo
              ? 'This project has no finished check yet. Sign in and check it once, and the result appears here for everyone.'
              : example
                ? 'No example project is set up here. You can still try the demo shop.'
                : 'Loading the example…'}
          </p>
        )}
        <div className="mt-6 flex flex-wrap gap-3">
          <button onClick={() => onGo('shop')} className={teal}>
            Open the demo shop
          </button>
          {showcase && (
            <button onClick={() => onGo('replays')} className={plain}>
              Watch saved repairs
            </button>
          )}
          {account.ready && (
            <button onClick={() => onGo(account.signedIn ? 'workspaces' : 'signup')} className={plain}>
              {account.signedIn ? 'Open my workspaces' : 'Check your own project'}
            </button>
          )}
        </div>
        {ws && <Result r={ws.result} ws={ws} />}
      </main>
    </div>
  )
}
