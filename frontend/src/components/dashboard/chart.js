export const inr = new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR', maximumFractionDigits: 0 })
export const lakh = n => `₹${(n / 100000).toFixed(n >= 1000000 ? 1 : 2)}L`

export const TONES = {
  violet: 'var(--text-primary)',
  blue: 'var(--ink-subtle)',
  green: 'var(--success)',
  amber: 'var(--warning)',
  rose: 'var(--text-primary)',
  cyan: 'var(--ink-muted)',
  gold: 'var(--gold-text)',
  red: 'var(--danger)',
  gray: 'var(--ink-subtle)',
}

export const AXIS_TICK = { fill: 'var(--text-muted)', fontSize: 11.5 }
