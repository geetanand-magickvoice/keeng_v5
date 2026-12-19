import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { motion, AnimatePresence } from 'framer-motion'
import { Bell, CalendarCheck, CalendarX, CheckCheck, X, BellOff, Settings, RefreshCw } from 'lucide-react'
import useDeskPath from '../../hooks/useDeskPath'
import useDismiss from '../../hooks/useDismiss'
import { get } from '../../lib/api'
import { useAuth } from '../../store/auth'

const typeStyle = {
  booking: { icon: CalendarCheck, cls: 'bg-violet-500/15 text-violet-400' },
  cancel: { icon: CalendarX, cls: 'bg-red-500/15 text-red-400' },
  change: { icon: RefreshCw, cls: 'bg-amber-500/15 text-amber-300' },
}

function storedIds(key) {
  try { return new Set(JSON.parse(localStorage.getItem(key) || '[]')) } catch { return new Set() }
}

function remember(key, ids) {
  localStorage.setItem(key, JSON.stringify([...ids]))
}

export default function NotificationMenu({ open, onToggle, onClose }) {
  const ref = useRef(null)
  const desk = useDeskPath()
  const userId = useAuth(s => s.user?.id)
  const [items, setItems] = useState([])
  const [read, setRead] = useState(() => new Set())
  const [hidden, setHidden] = useState(() => new Set())
  const [tab, setTab] = useState('all')
  useDismiss(ref, open, onClose)

  useEffect(() => {
    if (!userId) return
    setRead(storedIds(`keeng.noticeRead.${userId}`))
    setHidden(storedIds(`keeng.noticeHidden.${userId}`))
  }, [userId])

  useEffect(() => {
    if (!userId) return
    let stop = false
    const load = () => {
      get('/notifications')
        .then(rows => { if (!stop) setItems(rows) })
        .catch(() => { if (!stop) setItems([]) })
    }
    load()
    const timer = setInterval(load, 5000)
    return () => { stop = true; clearInterval(timer) }
  }, [userId, open])

  const live = items
    .filter(n => !hidden.has(n.id))
    .map(n => ({ ...n, unread: !read.has(n.id) }))
  const unread = live.filter(n => n.unread).length
  const visible = tab === 'unread' ? live.filter(n => n.unread) : live
  const groups = []
  for (const n of visible) {
    const found = groups.find(([name]) => name === n.group)
    if (found) found[1].push(n)
    else groups.push([n.group, [n]])
  }

  const markRead = id => {
    const next = new Set(read).add(id)
    setRead(next)
    if (userId) remember(`keeng.noticeRead.${userId}`, next)
  }
  const markAllRead = () => {
    const next = new Set(read)
    live.forEach(n => next.add(n.id))
    setRead(next)
    if (userId) remember(`keeng.noticeRead.${userId}`, next)
  }
  const dismiss = id => {
    const next = new Set(hidden).add(id)
    setHidden(next)
    if (userId) remember(`keeng.noticeHidden.${userId}`, next)
    markRead(id)
  }

  return (
    <div ref={ref} className="sm:relative">
      <button onClick={onToggle} aria-label={`Notifications${unread ? `, ${unread} unread` : ''}`} aria-expanded={open}
        className={`relative w-9 h-9 rounded-xl flex items-center justify-center transition-all
          ${open ? 'text-fg bg-fg/10' : 'text-fg-2 hover:text-fg hover:bg-fg/5'}`}>
        <Bell size={18} />
        <AnimatePresence>
          {unread > 0 && (
            <motion.span key="badge" initial={{ scale: 0 }} animate={{ scale: 1 }} exit={{ scale: 0 }}
              className="absolute -top-1 -right-1 min-w-[18px] h-[18px] px-1 rounded-full flex items-center justify-center text-[10px] font-bold text-white leading-none"
              style={{ background: '#111', boxShadow: '0 0 0 2px var(--bg)' }}>
              {unread}
            </motion.span>
          )}
        </AnimatePresence>
      </button>

      <AnimatePresence>
        {open && (
          <>
            <button
              type="button"
              aria-label="Close notifications backdrop"
              className="fixed inset-0 z-40 bg-black/40 sm:hidden"
              onClick={onClose}
            />
            <motion.div
              initial={{ opacity: 0, y: -8, scale: 0.98 }} animate={{ opacity: 1, y: 0, scale: 1 }} exit={{ opacity: 0, y: -8, scale: 0.98 }}
              transition={{ duration: 0.16, ease: 'easeOut' }}
              style={{ transformOrigin: 'top right', background: 'var(--panel)', border: '1px solid var(--border)', boxShadow: '0 20px 60px var(--shadow)' }}
              className="fixed inset-x-3 top-[72px] z-50 max-h-[calc(100dvh-5.5rem)] flex flex-col rounded-2xl overflow-hidden
                sm:absolute sm:inset-x-auto sm:left-auto sm:right-0 sm:top-full sm:mt-2.5 sm:w-[380px] sm:max-h-[min(520px,70vh)]"
              role="dialog" aria-label="Notifications"
            >
              {/* Header */}
              <div className="px-4 pt-3.5 pb-3 flex-shrink-0">
                <div className="flex items-start justify-between gap-2">
                  <div className="flex items-center gap-2 min-w-0 pt-0.5">
                    <h2 className="text-[15px] font-semibold text-fg truncate">Notifications</h2>
                    {unread > 0 && (
                      <span className="px-2 py-0.5 rounded-full text-[11px] font-semibold flex-shrink-0"
                        style={{ background: 'var(--brand-soft)', color: 'var(--brand)' }}>
                        {unread} new
                      </span>
                    )}
                  </div>
                  <div className="flex items-center gap-1 flex-shrink-0">
                    <button type="button" onClick={markAllRead} disabled={!unread}
                      className="flex items-center gap-1 px-2 py-1.5 rounded-lg text-[12px] font-medium transition-opacity disabled:opacity-40 disabled:cursor-not-allowed hover:bg-fg/5"
                      style={{ color: 'var(--brand)' }}>
                      <CheckCheck size={14} />
                      <span className="max-[380px]:hidden">Mark all </span>read
                    </button>
                    <button
                      type="button"
                      onClick={onClose}
                      aria-label="Close notifications"
                      className="w-9 h-9 rounded-xl flex items-center justify-center text-fg-muted hover:text-fg hover:bg-fg/5 transition-colors"
                    >
                      <X size={18} strokeWidth={2.25} />
                    </button>
                  </div>
                </div>

                {/* Tabs */}
                <div className="mt-3 grid grid-cols-2 gap-1 p-1 rounded-xl bg-fg/5">
                  {[['all', 'All', live.length], ['unread', 'Unread', unread]].map(([key, label, count]) => (
                    <button key={key} onClick={() => setTab(key)}
                      className={`py-1.5 rounded-lg text-[12.5px] font-medium transition-all flex items-center justify-center gap-1.5
                        ${tab === key ? 'text-fg shadow-sm' : 'text-fg-muted hover:text-fg-2'}`}
                      style={tab === key ? { background: 'var(--panel)' } : undefined}>
                      {label}
                      <span className={`text-[10.5px] px-1.5 rounded-md ${tab === key ? 'bg-fg/10' : 'bg-fg/5'}`}>{count}</span>
                    </button>
                  ))}
                </div>
              </div>

              {/* List */}
              <div className="flex-1 min-h-0 overflow-y-auto overscroll-contain border-t border-line">
                {groups.length === 0 ? (
                  <div className="py-12 px-6 text-center">
                    <div className="w-12 h-12 mx-auto mb-3 rounded-2xl flex items-center justify-center bg-fg/5 text-fg-muted">
                      <BellOff size={20} />
                    </div>
                    <p className="text-[13.5px] font-semibold text-fg">You're all caught up</p>
                    <p className="text-[12px] text-fg-muted mt-1">
                      {tab === 'unread' ? 'No unread notifications right now.' : 'New activity will show up here.'}
                    </p>
                  </div>
                ) : groups.map(([group, list]) => (
                  <div key={group}>
                    <p className="section-label px-4 pt-3 pb-1.5">{group}</p>
                    <AnimatePresence initial={false}>
                      {list.map(n => {
                        const { icon: Icon, cls } = typeStyle[n.type] || typeStyle.booking
                        return (
                          <motion.div key={n.id} layout
                            initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0, height: 0 }}
                            className="group relative">
                            <button onClick={() => markRead(n.id)}
                              className="w-full text-left flex gap-3 px-4 py-3 pr-10 hover:bg-fg/[0.04] transition-colors"
                              style={n.unread ? { background: 'linear-gradient(90deg, var(--brand-soft), transparent 70%)' } : undefined}>
                              <span className={`w-9 h-9 rounded-xl flex items-center justify-center flex-shrink-0 ${cls}`}>
                                <Icon size={16} />
                              </span>
                              <span className="min-w-0 flex-1">
                                <span className={`block text-[13px] leading-snug ${n.unread ? 'font-semibold text-fg' : 'font-medium text-fg-2'}`}>
                                  {n.title}
                                </span>
                                <span className="block text-[12.5px] text-fg-2 leading-snug mt-0.5 line-clamp-2">{n.body}</span>
                                <span className="block text-[11px] text-fg-muted mt-1">{n.time}</span>
                              </span>
                            </button>
                            {n.unread && (
                              <span className="absolute right-4 top-4 w-2 h-2 rounded-full group-hover:opacity-0 transition-opacity"
                                style={{ background: 'var(--brand)' }} />
                            )}
                            <button onClick={() => dismiss(n.id)} aria-label="Dismiss notification"
                              className="absolute right-2.5 top-2.5 w-7 h-7 rounded-lg flex items-center justify-center text-fg-muted hover:text-fg hover:bg-fg/10 opacity-100 sm:opacity-0 sm:group-hover:opacity-100 focus:opacity-100 transition-all">
                              <X size={13} />
                            </button>
                          </motion.div>
                        )
                      })}
                    </AnimatePresence>
                  </div>
                ))}
              </div>

              {/* Footer */}
              <Link to={desk('/settings')} onClick={onClose}
                className="flex-shrink-0 flex items-center justify-center gap-2 py-3 text-[12.5px] font-medium text-fg-2 hover:text-fg hover:bg-fg/[0.04] border-t border-line transition-colors">
                <Settings size={13} /> Notification preferences
              </Link>
            </motion.div>
          </>
        )}
      </AnimatePresence>
    </div>
  )
}
