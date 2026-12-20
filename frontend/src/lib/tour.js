// The guided tour. `target` matches a data-tour attribute; without one the card is centred.
export const TOUR = [
  {
    view: 'home',
    title: 'Welcome to Antibody',
    text: 'Antibody finds bugs, writes fixes and tests them before anyone uses them. This short tour shows you where everything is.',
  },
  {
    view: 'shop',
    target: 'break',
    title: 'Break the demo shop',
    text: 'This puts a real bug into a small demo shop. You then watch a team of AI agents race to fix it while customers keep shopping.',
  },
  {
    view: 'shop',
    target: 'plant',
    title: 'Choose the bug yourself',
    text: "Pick a line of the shop's code and break it your own way. The agents are never told what you changed.",
  },
  {
    view: 'shop',
    target: 'replays',
    title: 'Watch a saved run',
    text: 'Every past break is saved here. Play one back step by step, even without an AI key.',
  },
  {
    view: 'home',
    target: 'theme',
    title: 'Light or dark',
    text: 'Switch the look at any time. Antibody remembers your choice.',
  },
  {
    view: 'workspaces',
    target: 'spaces',
    title: 'Use it on your own code',
    text: 'Each GitHub project you add gets its own workspace. An example project may already be here to try first.',
  },
  {
    view: 'workspaces',
    target: 'check',
    title: 'Check a project',
    text: 'Choose what to read: only new work, the entire repo, or the last few commits. Antibody tests each fix on a copy, and shows you the ones that hold up. You can then open a pull request for a fix with one click.',
  },
  {
    view: 'workspaces',
    target: 'add-project',
    title: 'Add your project',
    text: 'Choose one of your GitHub repos to begin. Antibody works on its own copy and only sends something to GitHub when you ask for a pull request.',
  },
]

const KEY = 'antibody-tour-seen'

export function tourSeen() {
  try {
    return window.localStorage.getItem(KEY) === '1'
  } catch {
    return true // storage blocked: don't show it on every visit
  }
}

export function markTourSeen() {
  try {
    window.localStorage.setItem(KEY, '1')
  } catch {
    // storage blocked
  }
}

// Place the card below the target, else above, else beside it, always inside the screen.
export function cardPosition(box, card, screen, gap = 14, edge = 12) {
  const clamp = (v, size, max) => Math.max(edge, Math.min(v, max - size - edge))
  if (!box) return { left: (screen.width - card.width) / 2, top: clamp((screen.height - card.height) / 2, card.height, screen.height) }
  const below = box.top + box.height + gap
  const above = box.top - gap - card.height
  const left = clamp(box.left, card.width, screen.width)
  if (below + card.height + edge <= screen.height) return { left, top: below }
  if (above >= edge) return { left, top: above }
  const right = box.left + box.width + gap
  const beside = right + card.width + edge <= screen.width ? right : box.left - gap - card.width
  return { left: clamp(beside, card.width, screen.width), top: clamp(box.top, card.height, screen.height) }
}
