// Who is using Antibody. On your own PC there are no accounts: it uses the PC's GitHub sign-in.
export function accountOf(config) {
  if (!config) return { ready: false, hosted: false, login: null, signedIn: false }
  return {
    ready: true,
    hosted: !!config.hosted,
    login: config.login || null,
    signedIn: !config.hosted || !!config.login,
  }
}

// Reasons the server sends back as ?error=..., see antibody/auth.py
const PROBLEMS = {
  guest: "This GitHub account isn't on the guest list. Ask the person who runs this Antibody to add your username, then try again.",
  expired: 'That sign-in took too long or was already used. Start again below.',
  cancelled: 'You cancelled on GitHub, so nothing was shared. You can start again below.',
  github: 'GitHub did not complete the sign-in. Wait a moment, then try again.',
  busy: 'Too many people are signing in right now. Try again in a minute.',
}

export const signInProblem = (code) => (Object.hasOwn(PROBLEMS, code || '') ? PROBLEMS[code] : '')

const VIEWS = ['shop', 'example', 'live', 'replays', 'plant', 'workspaces', 'signin', 'signup']

export function viewFrom(search) {
  const p = new URLSearchParams(search)
  if (p.get('demo') === '1') return 'demo'
  if (p.get('replay')) return 'replays'
  return VIEWS.includes(p.get('view')) ? p.get('view') : 'home'
}
