import { NavLink } from 'react-router-dom'
import { CalendarDays, LayoutDashboard, MoreHorizontal, Users } from 'lucide-react'
import useDeskPath from '../../hooks/useDeskPath'
import { stripGroupHex } from '../../lib/paths'
import { useLocation } from 'react-router-dom'

const ITEMS = [
  { suffix: '', end: true, label: 'Today', icon: LayoutDashboard },
  { suffix: '/calendar', label: 'Calendar', icon: CalendarDays },
  { suffix: '/customers', label: 'Clients', icon: Users },
  { suffix: '/settings', label: 'More', icon: MoreHorizontal },
]

export default function MobileBottomNav() {
  const desk = useDeskPath()
  const location = useLocation()
  const current = stripGroupHex(location.pathname)

  return (
    <nav
      className="lg:hidden fixed bottom-0 inset-x-0 z-40 safe-bottom"
      style={{
        background: 'var(--nav-bg)',
        borderTop: '1px solid var(--border)',
        backdropFilter: 'blur(20px)',
        WebkitBackdropFilter: 'blur(20px)',
      }}
      aria-label="Mobile"
    >
      <div className="grid grid-cols-4 h-16 max-w-lg mx-auto">
        {ITEMS.map(item => {
          const to = desk(item.suffix)
          const path = `/dashboard${item.suffix}`
          const active = item.end
            ? current === path
            : current === path || current.startsWith(`${path}/`)
          return (
            <NavLink
              key={item.suffix || 'home'}
              to={to}
              end={item.end}
              className={`flex flex-col items-center justify-center gap-0.5 text-[10.5px] font-semibold transition-colors ${
                active ? 'text-fg' : 'text-fg-muted'
              }`}
            >
              <item.icon size={20} strokeWidth={active ? 2.25 : 1.75} />
              <span>{item.label}</span>
            </NavLink>
          )
        })}
      </div>
    </nav>
  )
}
