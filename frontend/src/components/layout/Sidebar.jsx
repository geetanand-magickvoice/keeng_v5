import { useEffect, useState } from 'react'
import { Link, useLocation } from 'react-router-dom'
import { get } from '../../lib/api'
import { deskPath, stripGroupHex } from '../../lib/paths'
import { useAuth, ROLES } from '../../store/auth'
import { useTheme } from '../../context/ThemeContext'
import logoBlack from '../../assets/logo-blacks.png'
import logoWhite from '../../assets/logo-whites.png'
import {
  LayoutDashboard, Calendar, Users, CreditCard,
  UserCheck, Scissors, Package, Star, Megaphone, BarChart3,
  GitBranch, Settings, ChevronLeft, ChevronRight, LogOut, X, CalendarDays, Lock, SlidersHorizontal,
} from 'lucide-react'

const NAV = [
  { group: 'Overview', items: [
    { icon: LayoutDashboard, label: 'Dashboard', module: 'dashboard', suffix: '' },
  ]},
  { group: 'Operations', items: [
    { icon: Calendar, label: 'Appointments', module: 'appointments', suffix: '/appointments' },
    { icon: CalendarDays, label: 'Calendar', module: 'calendar', suffix: '/calendar' },
    { icon: Users, label: 'Customers', module: 'customers', suffix: '/customers' },
    { icon: CreditCard, label: 'Bills', module: 'billing', suffix: '/billing' },
    { icon: UserCheck, label: 'Staff & Commission', module: 'staff', suffix: '/staff' },
  ]},
  { group: 'Catalogue', items: [
    { icon: Scissors, label: 'Catalogue', module: 'services', suffix: '/catalogue' },
    { icon: Package, label: 'Inventory', module: 'inventory', suffix: '/inventory' },
  ]},
  { group: 'Business', items: [
    { icon: Star, label: 'Membership', module: 'membership', suffix: '/membership' },
    { icon: Megaphone, label: 'Marketing', module: 'marketing', suffix: '/marketing' },
    { icon: BarChart3, label: 'Reports', module: 'reports', suffix: '/reports' },
    { icon: GitBranch, label: 'Branches', module: 'branches', suffix: '/branches' },
    { icon: Settings, label: 'Settings', module: 'settings', suffix: '/settings' },
  ]},
  { group: 'Platform', items: [
    { icon: SlidersHorizontal, label: 'Plans & flags', module: 'plans', suffix: '/plans' },
  ]},
]

const PLATFORM_NAV_LABELS = {
  branches: 'Store archive',
  marketing: 'Reminders',
  settings: 'Team & Access',
}

export default function Sidebar({ collapsed: collapsedPref, setCollapsed, mobileOpen, onClose }) {
  const location = useLocation()
  const { theme } = useTheme()
  const user = useAuth(s => s.user)
  const can = useAuth(s => s.roleCan)
  const featureState = useAuth(s => s.featureState)
  const logout = useAuth(s => s.logout)
  const logoSrc = theme === 'dark' ? logoWhite : logoBlack
  const groups = NAV
    .map(g => ({
      ...g,
      items: g.items.filter(i => {
        if (!can(i.module)) return false
        if (i.module === 'branches' && user?.role === 'super_admin' && user.branchLimit != null && user.branchLimit < 1) return false
        return true
      }),
    }))
    .filter(g => g.items.length)
  const isPlatform = user?.role === 'platform_admin'
  const orgName = isPlatform ? 'Keeng' : (user?.tenant?.name || 'Keeng')
  const role = ROLES[user?.role] || { label: 'Account', color: 'var(--gold-text)' }
  const salonLogo = user?.salons?.find(s => s.logoUrl)?.logoUrl || user?.salons?.[0]?.logoUrl || null
  const scope = isPlatform
    ? 'Website owner'
    : (user?.salons?.length
      ? `${user.salons.length} salon${user.salons.length === 1 ? '' : 's'}`
      : role.label)
  const home = deskPath(user)
  const current = stripGroupHex(location.pathname)
  const isActive = suffix => {
    const path = `/dashboard${suffix}`
    return current === path || (suffix !== '' && current.startsWith(`${path}/`))
  }
  const collapsed = collapsedPref && !mobileOpen
  const salonId = useAuth(s => s.salonId)
  const [newBookings, setNewBookings] = useState(0)

  useEffect(() => {
    if (!can('appointments') || user?.role === 'customer' || user?.role === 'platform_admin') return
    let stop = false
    const key = `keeng-seen-appts-${user.id}-${salonId || 'all'}`
    const load = () => {
      const params = salonId ? `?salonId=${salonId}` : ''
      get(`/appointments${params}`)
        .then(rows => {
          if (stop) return
          const ids = (rows || []).map(row => String(row.id))
          let raw = null
          try { raw = sessionStorage.getItem(key) } catch { raw = null }
          if (!raw) {
            try { sessionStorage.setItem(key, JSON.stringify(ids)) } catch { /* storage may be blocked */ }
            setNewBookings(0)
            return
          }
          const known = new Set(JSON.parse(raw))
          if (isActive('/appointments')) {
            try { sessionStorage.setItem(key, JSON.stringify([...known, ...ids])) } catch { /* storage may be blocked */ }
            setNewBookings(0)
            return
          }
          setNewBookings(ids.filter(id => !known.has(id)).length)
        })
        .catch(() => {})
    }
    load()
    const timer = setInterval(load, 5000)
    return () => { stop = true; clearInterval(timer) }
  }, [can, salonId, user?.id, user?.role, current])

  return (
    <>
    {mobileOpen && (
      <div className="fixed inset-0 z-40 bg-black/50 backdrop-blur-sm lg:hidden" onClick={onClose} />
    )}
    <aside
      className={`fixed inset-y-0 left-0 z-50 w-[240px] ${mobileOpen ? 'translate-x-0' : '-translate-x-full'}
        lg:sticky lg:top-0 lg:z-auto lg:translate-x-0 ${collapsed ? 'lg:w-[80px]' : 'lg:w-[220px]'}
        transition-all duration-300 ease-in-out flex flex-col h-dvh max-h-dvh lg:h-auto lg:max-h-none
        min-h-0 overflow-hidden flex-shrink-0`}
      style={{ background: 'var(--bg-2)', borderRight: '1px solid var(--border)' }}
    >
      <div className={`flex-shrink-0 flex items-center ${collapsed ? 'justify-center px-0' : 'justify-between px-4'} py-5`}
        style={{ background: 'var(--bg)', borderBottom: '1px solid var(--border)' }}>
        {!collapsed && (
          <Link to={home} className="flex items-center min-w-0">
            <img src={logoSrc} alt="Keeng" className="logo-img h-10" />
          </Link>
        )}
        {collapsed && (
          <Link to={home} className="flex items-center justify-center w-[68px] h-10" title="Keeng">
            <img src={logoSrc} alt="Keeng" className="logo-img h-6" />
          </Link>
        )}
        {!collapsed && (
          <button
            onClick={() => setCollapsed(true)}
            aria-label="Collapse sidebar"
            className="hidden lg:flex w-9 h-9 rounded-xl items-center justify-center transition-all"
            style={{ color: 'var(--text-primary)', background: 'var(--surface)', border: '1px solid var(--border)' }}
          >
            <ChevronLeft size={18} strokeWidth={2.25} />
          </button>
        )}
        <button
          type="button"
          onClick={onClose}
          aria-label="Close menu"
          className="btn-icon-close sidebar-mobile-only !w-10 !h-10"
        >
          <X size={20} strokeWidth={2.25} />
        </button>
      </div>

      {collapsed && (
        <button
          onClick={() => setCollapsed(false)}
          aria-label="Expand sidebar"
          className="hidden lg:flex flex-shrink-0 w-9 h-9 mx-auto mt-2 rounded-xl items-center justify-center transition-all"
          style={{ color: 'var(--text-primary)', background: 'var(--surface)', border: '1px solid var(--border)' }}
        >
          <ChevronRight size={18} strokeWidth={2.25} />
        </button>
      )}

      <nav className="flex-1 min-h-0 overflow-y-auto overscroll-contain py-3 px-2 space-y-0.5">
        {groups.map((group, gi) => (
          <div key={group.group} className={gi > 0 ? 'mt-4' : ''}>
            {!collapsed && (
              <p className="px-3 mb-1.5 text-[10.5px] font-semibold uppercase tracking-[0.1em] text-fg-muted">
                {group.group}
              </p>
            )}
            {group.items.map(item => {
              const path = deskPath(user, item.suffix)
              const active = isActive(item.suffix)
              return (
                <Link
                  key={item.module}
                  to={path}
                  onClick={onClose}
                  title={collapsed ? item.label : undefined}
                  className={`flex items-center gap-3 px-3 py-2.5 rounded-xl transition-all duration-150 mb-0.5 ${
                    active ? 'nav-active' : 'text-fg-2 hover:text-fg hover:bg-fg/5'
                  } ${collapsed ? 'justify-center' : ''}`}
                >
                  <span className="relative flex-shrink-0">
                    <item.icon size={collapsed ? 20 : 16} style={active ? { color: 'var(--brand)' } : {}} />
                    {collapsed && item.module === 'appointments' && newBookings > 0 && (
                      <span className="absolute -top-1.5 -right-1.5 min-w-[16px] h-4 px-1 rounded-full text-[10px] font-semibold flex items-center justify-center" style={{ background: 'var(--danger)', color: '#fff' }}>
                        {newBookings}
                      </span>
                    )}
                  </span>
                  {!collapsed && (
                    <span className="text-[13px] font-medium flex-1" style={active ? { color: 'var(--gold-text)' } : {}}>
                      {user?.role === 'platform_admin' && PLATFORM_NAV_LABELS[item.module]
                        ? PLATFORM_NAV_LABELS[item.module]
                        : item.label}
                    </span>
                  )}
                  {!collapsed && item.module !== 'plans' && featureState(item.module)?.allowed === false && (
                    <Lock size={13} className="text-fg-muted" />
                  )}
                  {!collapsed && item.module === 'appointments' && newBookings > 0 && (
                    <span className="min-w-[18px] h-[18px] px-1 rounded-full text-[10px] font-semibold flex items-center justify-center" style={{ background: 'var(--danger)', color: '#fff' }}>
                      {newBookings}
                    </span>
                  )}
                </Link>
              )
            })}
          </div>
        ))}
      </nav>

      <div
        className="flex-shrink-0 px-2 pt-3 pb-[max(0.75rem,env(safe-area-inset-bottom))]"
        style={{ borderTop: '1px solid var(--border)' }}
      >
        {!collapsed && (
          <div className="flex items-center gap-2.5 px-3 py-2 mb-1 rounded-xl" style={{ background: 'var(--surface)' }}>
            <div className="w-7 h-7 rounded-full flex items-center justify-center text-xs font-bold flex-shrink-0 overflow-hidden"
              style={{ background: 'var(--brand)', color: 'var(--invert-text)' }}>
              {salonLogo
                ? <img src={salonLogo} alt="" className="w-full h-full object-cover" />
                : orgName[0]}
            </div>
            <div className="min-w-0">
              <p className="text-[12.5px] font-semibold text-fg truncate leading-tight">{orgName}</p>
              <p className="text-[11px] leading-tight truncate">
                <span className="font-semibold" style={{ color: role.color }}>{user?.role === 'manager' ? 'Manager' : role.label}</span>
                {user?.role !== 'manager' && <span className="text-fg-muted"> · {scope}</span>}
              </p>
            </div>
          </div>
        )}
        <button onClick={logout}
          className={`w-full flex items-center gap-3 px-3 py-2.5 rounded-xl text-fg-muted hover:text-red-400 hover:bg-red-500/8 transition-all ${collapsed ? 'justify-center' : ''}`}>
          <LogOut size={15} />
          {!collapsed && <span className="text-[13px] font-medium">Logout</span>}
        </button>
      </div>
    </aside>
    </>
  )
}
