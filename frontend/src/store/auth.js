import { create } from 'zustand'
import { get, onSession, post, refreshSession, setAccessToken } from '../lib/api'

export const ROLE_LABELS = {
  platform_admin: 'Platform Admin',
  super_admin: 'Super Admin',
  admin: 'Admin',
  manager: 'Manager',
  employee: 'Employee',
  staff: 'Staff',
  customer: 'Customer',
}

// Mid-tone colors that stay readable on both light and dark surfaces.
export const ROLES = {
  platform_admin: { label: 'Platform Admin', color: 'var(--text-primary)' },
  super_admin: { label: 'Super Admin', color: 'var(--text-primary)' },
  admin: { label: 'Admin', color: 'var(--ink-subtle)' },
  manager: { label: 'Manager', color: 'var(--success)' },
  employee: { label: 'Employee', color: 'var(--warning)' },
  staff: { label: 'Staff', color: 'var(--ink-subtle)' },
  customer: { label: 'Customer', color: 'var(--ink-muted)' },
}

export const LIVE_MODULES = new Set([
  'dashboard', 'branches', 'settings',
  'appointments', 'calendar', 'customers', 'staff', 'services', 'membership',
  'billing', 'inventory', 'marketing', 'reports', 'plans',
])

export const DEMO_PASSWORD = 'Keeng@123'

export const useAuth = create((set, get) => ({
  status: 'loading',
  user: null,
  salonId: null,

  setSession(data) {
    if (data) {
      if (data.accessToken) setAccessToken(data.accessToken)
      const keep = get().salonId
      const stillAllowed = keep && data.user?.salons?.some(s => s.id === keep)
      set({ status: 'authed', user: data.user, salonId: stillAllowed ? keep : null })
    } else {
      setAccessToken(null)
      set({ status: 'guest', user: null, salonId: null })
    }
  },

  async bootstrap() {
    try { await refreshSession() } catch { get().setSession(null) }
  },

  async login(identifier, password) {
    const value = identifier.trim()
    const body = value.includes('@') ? { email: value, password } : { phone: value, password }
    const data = await post('/auth/login', body, { auth: false })
    // OTP UI is temporarily disabled — if an old API still asks for a code, treat as failed login.
    if (data.twoFactorRequired) {
      throw new Error('Login needs an update on the server. Ask your admin to rebuild the API (OTP is disabled).')
    }
    get().setSession(data)
    await get().ensureDeskHex()
    return data
  },

  async verifyLogin(challengeId, code) {
    get().setSession(await post('/auth/login/verify', { challengeId, code }, { auth: false }))
    await get().ensureDeskHex()
  },

  async register(form) {
    get().setSession(await post('/auth/register', form, { auth: false }))
  },

  async registerCustomer(form) {
    get().setSession(await post('/auth/register/customer', form, { auth: false }))
  },

  async acceptInvite(payload, password) {
    const body = typeof payload === 'string'
      ? { token: payload, password }
      : payload
    get().setSession(await post('/auth/accept-invite', body, { auth: false }))
    await get().ensureDeskHex()
  },

  /** If SA/team session is missing hex for URL scoping, refresh /auth/me. */
  async ensureDeskHex() {
    const user = get().user
    if (!user) return
    const deskRoles = ['super_admin', 'admin', 'manager', 'employee', 'staff']
    if (!deskRoles.includes(user.role)) return
    const hex = user.role === 'super_admin'
      ? (user.hexCode || user.hex_code)
      : (user.sponsorHexCode || user.sponsor_hex_code || user.hexCode || user.hex_code)
    if (hex) return
    try {
      const me = await get('/auth/me')
      if (me) set({ user: me })
    } catch { /* keep current session */ }
  },

  async logout() {
    try { await post('/auth/logout', undefined, { auth: false }) } catch { /* still sign out locally */ }
    get().setSession(null)
  },

  setSalon(salonId) { set({ salonId }) },

  can(module) {
    return get().roleCan(module)
  },

  roleCan(module) {
    if (module === 'dashboard') return true
    if (module === 'plans') return Boolean(get().user?.isMasterAdmin)
    if (module === 'calendar') return get().user?.modules?.includes('appointments') ?? false
    // Desk modules even if session modules are stale after a role change.
    if (module === 'services' || module === 'staff' || module === 'billing') {
      const role = get().user?.role
      if (module === 'billing' && ['super_admin', 'admin', 'manager', 'employee'].includes(role)) return true
      if ((module === 'services' || module === 'staff') && ['super_admin', 'admin', 'manager', 'employee'].includes(role)) return true
    }
    if (module === 'inventory' && ['super_admin', 'admin', 'manager', 'employee'].includes(get().user?.role)) {
      return true
    }
    return get().user?.modules?.includes(module) ?? false
  },

  featureState(module) {
    const key = module === 'calendar' ? 'appointments' : module === 'services' ? 'catalogue' : module
    return get().user?.featureAccess?.[key] || get().user?.featureAccess?.[module] || { allowed: true }
  },
}))

onSession(data => useAuth.getState().setSession(data))

export function useScope() {
  const user = useAuth(s => s.user)
  const salonId = useAuth(s => s.salonId)
  const salons = user?.salons || []
  const visible = salonId ? salons.filter(s => s.id === salonId) : salons
  const business = user?.tenant
    ? { id: user.tenant.id, name: user.tenant.name, type: user.tenant.businessType, branches: visible }
    : null
  return { user, business, branches: visible }
}

export const initials = name => (name || '?').split(/\s+/).map(p => p[0]).slice(0, 2).join('').toUpperCase()
