import { useCallback, useState } from 'react'
import { Sun, Moon, Menu } from 'lucide-react'
import { useTheme } from '../../context/ThemeContext'
import InstallAppButton from './InstallAppButton'
import NotificationMenu from './NotificationMenu'
import ProfileMenu from './ProfileMenu'
import SearchSelect from '../ui/SearchSelect'
import { useAuth } from '../../store/auth'

export default function TopBar({ title, onMenu }) {
  const { theme, toggle } = useTheme()
  const [openMenu, setOpenMenu] = useState(null)
  const close = useCallback(() => setOpenMenu(null), [])
  const toggleMenu = name => setOpenMenu(m => (m === name ? null : name))
  const user = useAuth(s => s.user)
  const salonId = useAuth(s => s.salonId)
  const setSalon = useAuth(s => s.setSalon)
  const salons = user?.salons || []
  const multi = ['platform_admin', 'super_admin'].includes(user?.role) && salons.length > 1

  return (
    <header
      className="h-[64px] flex items-center justify-between gap-3 px-4 sm:px-6 sticky top-0 z-30 flex-shrink-0"
      style={{
        background: 'var(--nav-bg)',
        backdropFilter: 'blur(20px)',
        WebkitBackdropFilter: 'blur(20px)',
        borderBottom: '1px solid var(--border)',
      }}
    >
      <div className="flex items-center gap-2 min-w-0 flex-1">
        <button onClick={onMenu} aria-label="Open menu"
          className="lg:hidden -ml-1.5 w-10 h-10 rounded-xl flex items-center justify-center text-fg-2 hover:text-fg hover:bg-fg/5 transition-all flex-shrink-0">
          <Menu size={21} />
        </button>
        <p
          className="min-w-0 max-w-[55vw] sm:max-w-none text-[15px] sm:text-[16px] font-semibold tracking-tight truncate leading-none"
          style={{ color: 'var(--text-primary)' }}
        >
          {title}
        </p>
      </div>

      <div className="flex items-center gap-2 sm:gap-3.5 flex-shrink-0">
        {multi && (
          <SearchSelect
            size="sm"
            className="hidden sm:block max-w-[140px] md:max-w-[220px]"
            value={salonId || ''}
            onChange={id => setSalon(id || null)}
            placeholder="All my salons"
            options={[{ value: '', label: 'All my salons' }, ...salons.map(s => ({ value: s.id, label: s.name }))]}
          />
        )}
        {!multi && salons[0] && (
          <span className="hidden sm:block text-[14px] font-medium text-fg-2 truncate max-w-[200px]">{salons[0].name}</span>
        )}

        <InstallAppButton />

        <button className="theme-toggle !w-9 !h-9" onClick={toggle} title="Toggle theme">
          {theme === 'dark' ? <Sun size={17} /> : <Moon size={17} />}
        </button>

        <NotificationMenu open={openMenu === 'notifications'} onToggle={() => toggleMenu('notifications')} onClose={close} />

        <span className="hidden sm:block w-px h-6 bg-line" />

        <ProfileMenu open={openMenu === 'profile'} onToggle={() => toggleMenu('profile')} onClose={close} />
      </div>
    </header>
  )
}
