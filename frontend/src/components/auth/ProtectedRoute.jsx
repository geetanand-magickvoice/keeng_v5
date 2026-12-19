import { Navigate, Outlet, useLocation } from 'react-router-dom'
import { Lock } from 'lucide-react'
import { deskPath } from '../../lib/paths'
import { useAuth } from '../../store/auth'
import PaywallModal from './PaywallModal'
import { useState } from 'react'

export function FullPageSpinner() {
  return (
    <div className="min-h-screen flex items-center justify-center" style={{ background: 'var(--bg)' }}>
      <div className="w-8 h-8 rounded-full border-2 animate-spin" style={{ borderColor: 'var(--border)', borderTopColor: 'var(--gold)' }} />
    </div>
  )
}

export function RequireAuth() {
  const status = useAuth(s => s.status)
  const location = useLocation()
  if (status === 'loading') return <FullPageSpinner />
  if (status !== 'authed') return <Navigate to="/login" replace state={{ from: location.pathname + location.search }} />
  return <Outlet />
}

export function GuestOnly({ children }) {
  const status = useAuth(s => s.status)
  const user = useAuth(s => s.user)
  if (status === 'loading') return <FullPageSpinner />
  if (status === 'authed') return <Navigate to={deskPath(user)} replace />
  return children
}

export function RequireModule({ module, children }) {
  const roleCan = useAuth(s => s.roleCan)
  const featureState = useAuth(s => s.featureState)
  const user = useAuth(s => s.user)
  const [open, setOpen] = useState(true)
  if (!roleCan(module)) {
    return (
      <div className="glass-card rounded-2xl p-10 text-center max-w-md mx-auto mt-10">
        <Lock size={28} className="mx-auto mb-3 text-fg-muted" />
        <p className="text-fg font-semibold mb-1">You don't have access to this page</p>
        <p className="text-fg-muted text-sm">Ask your salon owner if you need it.</p>
      </div>
    )
  }
  const state = featureState(module)
  if (state && state.allowed === false) {
    const amount = user?.subscription?.proPlanAmount
    const paywall = ['trial_expired', 'pro_required'].includes(state.reason)
    return (
      <div className="glass-card rounded-2xl p-10 text-center max-w-md mx-auto mt-10">
        <Lock size={28} className="mx-auto mb-3 text-fg-muted" />
        <p className="text-fg font-semibold mb-1">{paywall ? 'This feature is locked' : 'This feature is turned off'}</p>
        <p className="text-fg-muted text-sm">{state.message || 'Ask the Platform Admin if you need it.'}</p>
        {paywall && open && (
          <PaywallModal
            title={state.reason === 'trial_expired' ? 'Trial ended' : 'Pro Plan required'}
            message={state.message}
            amount={amount}
            onClose={() => setOpen(false)}
          />
        )}
      </div>
    )
  }
  return children
}
