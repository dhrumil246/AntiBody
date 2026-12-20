import { useSite } from '../lib/site.js'
import { motion, AnimatePresence } from 'motion/react'

// What one sampled customer's screen showed: rendered from the real response body the
// traffic generator got back through the proxy, with the broken invariant marked.

// the shop's seeded catalog (shop/db.py), by product id
const CATALOG = [
  'Desk Lamp', 'Floor Lamp', 'Lamp Shade', 'Ceramic Mug', 'French Press', 'Coffee Grinder',
  'Notebook', 'Fountain Pen', 'Backpack', 'Bluetooth Speaker', 'Mechanical Keyboard', 'Monitor Stand',
]
const name = (id) => CATALOG[id - 1] || `Item ${id}`
const usd = (c) => (typeof c === 'number' ? `$${(c / 100).toFixed(2)}` : '—')
const expectedCents = (detail) => {
  const m = /expected (?:stock )?(-?\d+)/.exec(detail || '')
  return m ? Number(m[1]) : null
}

function parse(text) {
  try {
    return JSON.parse(text)
  } catch {
    return null
  }
}

function Row({ label, value, bad, should, strong }) {
  return (
    <div className={`flex items-baseline justify-between gap-2 rounded-md px-2 py-1 ${bad ? 'bg-coral/15' : ''}`}>
      <span className={strong ? 'font-bold text-ink' : 'text-ink/75'}>{label}</span>
      <span className="text-right tabular-nums">
        <span className={`${strong ? 'font-bold' : ''} ${bad ? 'text-coral line-through decoration-2' : 'text-ink'}`}>{value}</span>
        {bad && should != null && <span className="ml-1.5 font-bold text-good">{should}</span>}
      </span>
    </div>
  )
}

function Problem({ children }) {
  return <div className="mt-3 rounded-lg bg-coral/15 px-3 py-2 text-[12px] font-bold leading-snug text-coral">{children}</div>
}

function CartScreen({ ev, data }) {
  const inv = ev.ok ? null : ev.invariant
  const should = expectedCents(ev.detail)
  const items = Array.isArray(data?.items) ? data.items : []
  return (
    <>
      <div className="mb-2 font-display text-base font-bold">Your cart</div>
      <div className="flex flex-col gap-1 text-[12px]">
        {items.map((it) => (
          <Row
            key={it.product_id}
            label={`${name(it.product_id)} × ${it.qty}`}
            value={usd(it.line_cents)}
            bad={inv === 'line_total' && it.line_cents !== it.unit_cents * it.qty}
            should={usd(it.unit_cents * it.qty)}
          />
        ))}
        <div className="my-1 border-t border-line/70" />
        <Row label="Subtotal" value={usd(data?.subtotal_cents)} bad={inv === 'subtotal'} should={usd(should)} />
        {(data?.discount_cents > 0 || inv === 'discount') && (
          <Row label="Bulk discount" value={`−${usd(data?.discount_cents)}`} bad={inv === 'discount'} should={`−${usd(should)}`} />
        )}
        <Row label="Tax" value={usd(data?.tax_cents)} bad={inv === 'tax'} should={usd(should)} />
        <Row label="Total" value={usd(data?.total_cents)} bad={inv === 'total' || inv === 'gift_floor'} should={usd(should)} strong />
      </div>
      {inv && <Problem>{inv === 'gift_floor' ? 'The total went below zero.' : 'This customer is being charged the wrong amount.'}</Problem>}
    </>
  )
}

function Screen({ ev }) {
  const data = parse(ev.response)
  if (ev.status === 0 || ev.status >= 500) {
    return (
      <div className="flex h-full flex-col items-center justify-center text-center">
        <svg width="40" height="40" viewBox="0 0 24 24" fill="none" stroke="var(--color-coral)" strokeWidth="1.8" strokeLinecap="round">
          <circle cx="12" cy="12" r="9" />
          <path d="M12 7.5v5.5M12 16.5v.01" />
        </svg>
        <div className="mt-3 font-display text-base font-bold">Something went wrong</div>
        <div className="mt-1 text-[12px] text-mute">
          {ev.status === 0 ? 'The shop did not answer.' : `HTTP ${ev.status} on ${ev.method} ${ev.path.split('?')[0]}`}
        </div>
      </div>
    )
  }
  switch (ev.journey) {
    case 'cart_totals':
    case 'bulk_discount':
    case 'gift_card':
      if (ev.invariant === 'status' && !ev.ok) break
      return <CartScreen ev={ev} data={data} />
    case 'checkout': {
      if (ev.invariant === 'stock_decrement' && !ev.ok)
        return (
          <>
            <div className="font-display text-base font-bold">Order placed</div>
            <Problem>Stock did not go down after the order ({ev.detail}). The shop can oversell.</Problem>
          </>
        )
      const should = expectedCents(ev.detail)
      return (
        <>
          <div className="font-display text-base font-bold">Order {data?.order_id ? `#${data.order_id}` : ''} confirmed</div>
          <div className="mt-3 text-[12px]">
            <Row label="Charged" value={usd(data?.total_cents)} bad={!ev.ok} should={usd(should)} strong />
          </div>
          {!ev.ok && <Problem>The card was charged the wrong amount.</Problem>}
        </>
      )
    }
    case 'browse_search': {
      const q = /q=([^&]+)/.exec(ev.path)?.[1]
      const list = Array.isArray(data) ? data : []
      return (
        <>
          <div className="rounded-lg border border-line bg-ground/70 px-2.5 py-1.5 text-[12px] text-mute">
            {q ? decodeURIComponent(q) : 'All products'}
          </div>
          <div className="mt-2 flex flex-col gap-1 text-[12px]">
            {list.slice(0, 5).map((p) => (
              <Row key={p.id} label={p.name} value={usd(p.price_cents)} />
            ))}
            {!list.length && <div className="px-2 py-1 text-mute">No results</div>}
          </div>
          {!ev.ok && (
            <Problem>{ev.invariant === 'search_sorted' ? 'Results are not sorted by price.' : 'Results include products that do not match.'}</Problem>
          )}
        </>
      )
    }
    case 'wishlist': {
      const ids = Array.isArray(data) ? data : []
      return (
        <>
          <div className="font-display text-base font-bold">Wishlist</div>
          <div className="mt-2 flex flex-col gap-1 text-[12px]">
            {ids.map((id, i) => (
              <Row key={i} label={name(id)} value="saved" bad={!ev.ok && ids.indexOf(id) !== i} />
            ))}
          </div>
          {!ev.ok && <Problem>The same item shows up twice.</Problem>}
        </>
      )
    }
    case 'reviews': {
      const pid = /products\/(\d+)/.exec(ev.path)?.[1]
      if (ev.invariant === 'status' && !ev.ok)
        return (
          <>
            <div className="font-display text-base font-bold">{name(Number(pid))}</div>
            <Problem>A 6-star review was accepted. Ratings must be 1 to 5.</Problem>
          </>
        )
      return (
        <>
          <div className="font-display text-base font-bold">{name(Number(pid))}</div>
          <div className="mt-2 text-[12px]">
            <Row label="Average rating" value={data?.avg != null ? `${Number(data.avg).toFixed(2)} of 5` : '—'} bad={!ev.ok} />
            <Row label="Reviews" value={data?.count ?? '—'} />
          </div>
          {!ev.ok && <Problem>The rating shown is wrong ({ev.detail}).</Problem>}
        </>
      )
    }
    case 'bad_qty':
      return (
        <>
          <div className="font-display text-base font-bold">Add to cart</div>
          {ev.ok ? (
            <div className="mt-3 rounded-lg bg-good/12 px-3 py-2 text-[12px] text-good">Invalid quantity refused, as it should be.</div>
          ) : (
            <Problem>The shop accepted {ev.body?.qty === 0 ? '0 items' : 'more than it has in stock'}.</Problem>
          )}
        </>
      )
    default:
      break
  }
  return (
    <>
      <div className="font-display text-base font-bold">{ev.journey.replace('_', ' ')}</div>
      {!ev.ok && <Problem>{ev.detail}</Problem>}
    </>
  )
}

const LABEL = {
  browse_search: 'searching',
  cart_totals: 'checking a cart',
  bulk_discount: 'buying in bulk',
  bad_qty: 'adding to cart',
  checkout: 'checking out',
  gift_card: 'using a gift card',
  wishlist: 'saving a wishlist',
  reviews: 'reading reviews',
}

export default function CustomerPhone({ ev, served = 0, hurt = 0 }) {
  const { config } = useSite()
  return (
    <div className="glass rounded-2xl p-4">
      <div className="mb-3 flex items-baseline justify-between">
        <span className="text-sm font-bold text-ink">What a customer sees</span>
        <span className="font-mono text-[11px] tabular-nums text-mute">
          {served.toLocaleString()} sampled · <span className={hurt ? 'text-coral' : ''}>{hurt} hurt</span>
        </span>
      </div>
      <div className="mx-auto w-full max-w-[264px] rounded-[34px] border border-line bg-panel p-2 shadow-[0_18px_40px_var(--shade)]">
        <div className={`relative h-[372px] overflow-hidden rounded-[27px] border ${ev && !ev.ok ? 'border-coral/60' : 'border-line/60'} bg-panel transition-colors`}>
          <div className="flex items-center justify-between px-4 pb-1 pt-2.5 font-mono text-[10px] text-mute">
            <span>{config ? `${window.location.hostname}:${config.shop_port}` : ''}</span>
            <span className="h-1.5 w-10 rounded-full bg-line" />
          </div>
          <AnimatePresence mode="wait" initial={false}>
            {ev ? (
              <motion.div
                key={`${ev.ts}-${ev.seed}`}
                initial={{ opacity: 0, x: 18 }}
                animate={{ opacity: 1, x: 0 }}
                exit={{ opacity: 0, x: -18, transition: { duration: 0.1 } }}
                transition={{ duration: 0.2, ease: [0.22, 1, 0.36, 1] }}
                className="absolute inset-x-0 bottom-0 top-7 flex flex-col px-3.5 pb-3"
              >
                <div className="mb-3 flex items-center gap-2 text-[11px] text-mute">
                  <span className={`h-1.5 w-1.5 rounded-full ${ev.ok ? 'bg-good' : 'bg-coral pulse-coral'}`} />
                  Customer {String(ev.seed % 10000).padStart(4, '0')} · {LABEL[ev.journey] || ev.journey}
                </div>
                <div className="min-h-0 flex-1">
                  <Screen ev={ev} />
                </div>
              </motion.div>
            ) : (
              <div className="absolute inset-0 flex items-center justify-center text-[12px] text-mute">Waiting for traffic…</div>
            )}
          </AnimatePresence>
        </div>
      </div>
    </div>
  )
}
