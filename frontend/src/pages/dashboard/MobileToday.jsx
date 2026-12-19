import { useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { ChevronLeft, Plus, X } from 'lucide-react'
import { get, patch } from '../../lib/api'
import useDeskPath from '../../hooks/useDeskPath'
import DataTable from '../../components/ui/DataTable'
import { useAuth } from '../../store/auth'
import { inr, useDeskSalon, visitAmount } from './useDeskSalon.jsx'
function startOfDay(d = new Date()) {
  const x = new Date(d)
  x.setHours(0, 0, 0, 0)
  return x
}

function addDays(d, n) {
  const x = new Date(d)
  x.setDate(d.getDate() + n)
  return startOfDay(x)
}

function timeLabel(iso) {
  return new Date(iso).toLocaleTimeString('en-IN', { hour: 'numeric', minute: '2-digit' })
}

function rangeLabel(row) {
  const start = new Date(row.startsAt)
  const end = row.endsAt
    ? new Date(row.endsAt)
    : new Date(start.getTime() + (row.durationMinutes || 30) * 60000)
  const fmt = d => d.toLocaleTimeString('en-IN', { hour: 'numeric', minute: '2-digit' })
  return `${fmt(start)} – ${fmt(end)}`
}

function statusDot(status) {
  if (status === 'no_show' || status === 'cancelled') return 'var(--danger)'
  if (status === 'checked_in' || status === 'in_service') return '#f59e0b'
  if (status === 'confirmed' || status === 'booked') return 'var(--success)'
  return '#a3a3a3'
}

function statusText(status) {
  return String(status || '').replaceAll('_', ' ')
}

export default function MobileToday() {
  const user = useAuth(s => s.user)
  const desk = useDeskSalon()
  const deskTo = useDeskPath()
  const salonName = desk.salons.find(s => s.id === desk.salonId)?.name || desk.salons[0]?.name || 'Salon'
  const [rows, setRows] = useState([])
  const [error, setError] = useState('')
  const [reload] = useState(0)
  const [selected, setSelected] = useState(null)
  const [busy, setBusy] = useState(false)
  const hour = new Date().getHours()
  const evening = hour >= 20
  const [forceClosed, setForceClosed] = useState(false)
  const showClosed = evening || forceClosed

  useEffect(() => {
    const start = startOfDay()
    const end = addDays(start, 1)
    const params = new URLSearchParams({ start: start.toISOString(), end: end.toISOString() })
    if (desk.salonId) params.set('salonId', desk.salonId)
    const load = () => get(`/appointments?${params}`).then(setRows).catch(e => setError(e.message))
    load()
    const timer = setInterval(() => {
      if (document.visibilityState === 'hidden') return
      load()
    }, 4000)
    return () => clearInterval(timer)
  }, [desk.salonId, reload])

  const active = useMemo(() => (rows || []).filter(r => r.status !== 'cancelled'), [rows])
  const upcoming = useMemo(() => {
    const now = Date.now()
    return active
      .filter(r => !['completed', 'billed', 'no_show'].includes(r.status))
      .filter(r => new Date(r.endsAt || r.startsAt).getTime() >= now - 30 * 60000)
      .sort((a, b) => new Date(a.startsAt) - new Date(b.startsAt))
      .slice(0, 8)
  }, [active])

  const stats = useMemo(() => {
    const slots = 28
    const booked = active.filter(r => r.status !== 'no_show').length
    const revenue = active
      .filter(r => ['completed', 'billed', 'in_service', 'checked_in'].includes(r.status))
      .reduce((s, r) => s + (visitAmount(r) || 0), 0)
    const dayTotal = active.filter(r => r.status !== 'no_show').reduce((s, r) => s + (visitAmount(r) || 0), 0)
    const served = active.filter(r => ['completed', 'billed'].includes(r.status)).length
    const noShows = active.filter(r => r.status === 'no_show').length
    const avg = served ? Math.round(dayTotal / Math.max(served, 1)) : 0
    const byStaff = {}
    for (const r of active) {
      if (!r.staffName) continue
      byStaff[r.staffName] = (byStaff[r.staffName] || 0) + (visitAmount(r) || 0)
    }
    const top = Object.entries(byStaff).sort((a, b) => b[1] - a[1])[0]
    return { slots, booked, revenue, dayTotal, served, noShows, avg, top }
  }, [active])

  const setStatus = async (row, status) => {
    setBusy(true); setError('')
    try {
      const updated = await patch(`/appointments/${row.id}`, { status })
      setRows(list => list.map(r => r.id === updated.id ? updated : r))
      setSelected(updated)
      if (status === 'billed' || status === 'completed') setSelected(null)
    } catch (e) {
      setError(e.message)
    } finally {
      setBusy(false)
    }
  }

  const firstName = (user?.fullName || 'there').split(' ')[0]
  const dateLine = `${new Date().toLocaleDateString('en-IN', { weekday: 'short', day: 'numeric', month: 'short' })} · ${salonName}`

  if (showClosed && !selected) {
    return (
      <div className="min-h-[calc(100dvh-8rem)] px-5 pt-5 pb-24" style={{ background: 'var(--bg)', color: 'var(--text-primary)' }}>
        <div className="flex items-baseline justify-between gap-3 mb-6">
          <h1 className="text-[28px] font-semibold leading-tight">Strong day, {firstName}.</h1>
          <p className="text-[13px] flex-shrink-0" style={{ color: 'var(--text-muted)' }}>
            {new Date().toLocaleTimeString('en-IN', { hour: 'numeric', minute: '2-digit' })}
          </p>
        </div>
        <p className="text-[42px] font-bold tracking-tight leading-none mb-2">{inr.format(stats.dayTotal || stats.revenue)}</p>
        <p className="text-[13px] mb-8" style={{ color: 'var(--text-muted)' }}>
          {stats.served
            ? `Total revenue · ${stats.served} visit${stats.served === 1 ? '' : 's'} today`
            : 'Total revenue for today'}
        </p>
        <div className="grid grid-cols-3 gap-3 mb-6">
          {[
            { v: stats.served, l: 'served' },
            { v: stats.noShows, l: 'no-show' },
            { v: inr.format(stats.avg), l: 'avg bill' },
          ].map(x => (
            <div key={x.l} className="rounded-xl px-2 py-3 text-center" style={{ background: 'var(--card-bg)', border: '1px solid var(--card-border)' }}>
              <p className="text-[16px] font-bold">{x.v}</p>
              <p className="text-[11px] mt-0.5" style={{ color: 'var(--text-muted)' }}>{x.l}</p>
            </div>
          ))}
        </div>
        {stats.top && (
          <div className="rounded-full px-4 py-2.5 text-[13px] mb-8" style={{ background: 'var(--card-bg)', border: '1px solid var(--card-border)' }}>
            Top stylist: {stats.top[0].split(' ')[0]} · {inr.format(stats.top[1])}
          </div>
        )}
        <Link
          to={deskTo('/marketing')}
          className="block w-full text-center rounded-xl py-3.5 text-[14px] font-semibold"
          style={{ background: 'var(--text-primary)', color: 'var(--invert-text, #fff)' }}
        >
          Send tomorrow&apos;s reminders
        </Link>
        <button
          type="button"
          onClick={() => setForceClosed(false)}
          className="mt-4 w-full text-center text-[13px]"
          style={{ color: 'var(--text-muted)' }}
        >
          Back to today
        </button>
      </div>
    )
  }

  return (
    <div className="px-5 pt-4 pb-28">
      <h1 className="text-[22px] font-semibold text-fg leading-tight mb-1">Welcome, {firstName}</h1>
      <p className="text-[13px] text-fg-muted mb-5">{dateLine}</p>

      {error && <p className="text-[13px] mb-3" style={{ color: 'var(--danger)' }}>{error}</p>}

      <div className="grid grid-cols-2 gap-3 mb-6">
        <div className="rounded-2xl px-4 py-4" style={{ background: 'var(--text-primary)', color: 'var(--invert-text, #fff)' }}>
          <p className="text-[11.5px] opacity-70 mb-1">Revenue</p>
          <p className="text-[22px] font-bold tracking-tight">{inr.format(stats.revenue)}</p>
        </div>
        <div className="rounded-2xl px-4 py-4" style={{ background: 'var(--card-bg)', border: '1px solid var(--card-border)' }}>
          <p className="text-[11.5px] text-fg-muted mb-1">Booked</p>
          <p className="text-[22px] font-bold text-fg tracking-tight">{stats.booked}/{stats.slots}</p>
        </div>
      </div>

      <div className="flex items-center justify-between mb-3">
        <p className="text-[15px] font-semibold text-fg">Up next</p>
        <button type="button" onClick={() => setForceClosed(true)} className="text-[12px] font-medium text-fg-muted">
          Close day
        </button>
      </div>

      <DataTable
        rows={upcoming}
        keyField="id"
        empty="No more bookings lined up."
        onRowClick={setSelected}
        columns={[
          { key: 'when', label: 'When', render: row => timeLabel(row.startsAt) },
          {
            key: 'customer',
            label: 'Customer',
            render: row => (
              <span className="inline-flex items-center gap-2">
                <span className="w-2 h-2 rounded-full flex-shrink-0" style={{ background: statusDot(row.status) }} />
                {(row.customerName || 'Guest').split(' ')[0]}
              </span>
            ),
          },
          { key: 'service', label: 'Service', render: row => row.serviceName },
          { key: 'staff', label: 'Staff', render: row => (row.staffName || 'Open').split(' ')[0] },
        ]}
      />

      <Link
        to={deskTo('/appointments')}
        aria-label="New booking"
        className="fixed z-30 w-14 h-14 rounded-2xl flex items-center justify-center shadow-lg"
        style={{
          right: 20,
          bottom: 88,
          background: 'var(--text-primary)',
          color: 'var(--invert-text, #fff)',
        }}
      >
        <Plus size={26} strokeWidth={2.25} />
      </Link>

      {selected && (
        <div className="fixed inset-0 z-50 flex flex-col" style={{ background: 'var(--bg)' }}>
          <div className="flex items-center justify-between px-4 pt-4 pb-2">
            <button type="button" onClick={() => setSelected(null)} className="inline-flex items-center gap-0.5 text-[14px] font-medium text-fg">
              <ChevronLeft size={18} /> Today
            </button>
            <button type="button" aria-label="Close" onClick={() => setSelected(null)} className="btn-icon-close">
              <X size={16} />
            </button>
          </div>
          <div className="px-5 pb-8 overflow-y-auto flex-1">
            <div className="flex items-center gap-2 mb-4">
              <span className="inline-flex items-center gap-1.5 text-[12px] font-semibold px-2.5 py-1 rounded-full capitalize"
                style={{ background: 'var(--success-soft)', color: 'var(--success)' }}>
                <span className="w-1.5 h-1.5 rounded-full" style={{ background: statusDot(selected.status) }} />
                {statusText(selected.status)}
              </span>
              <span className="text-[11px] font-semibold tracking-wide text-fg-muted uppercase">
                {selected.durationMinutes || 30} min
              </span>
            </div>
            <h2 className="text-[28px] font-semibold text-fg leading-tight">{selected.customerName}</h2>
            <p className="text-[14px] text-fg-muted mt-1.5 mb-5">
              {selected.serviceName} · {rangeLabel(selected)}
            </p>

            <div className="rounded-2xl overflow-hidden mb-6" style={{ border: '1px solid var(--border)' }}>
              {[
                ['Stylist', (selected.staffName || 'Unassigned').split(' ')[0]],
                ['Price', selected.place === 'home' && visitAmount(selected) == null ? 'Pending' : inr.format(visitAmount(selected) || 0)],
                ['Source', statusText(selected.source || 'desk')],
                ['Note', selected.notes || '—'],
              ].map(([k, v], i, arr) => (
                <div
                  key={k}
                  className="flex justify-between gap-3 px-4 py-3 text-[13.5px]"
                  style={i < arr.length - 1 ? { borderBottom: '1px solid var(--border)' } : undefined}
                >
                  <span className="text-fg-muted">{k}</span>
                  <span className="text-fg font-medium text-right">{v}</span>
                </div>
              ))}
            </div>

            {!['completed', 'billed', 'cancelled', 'no_show'].includes(selected.status) && (
              <div className="space-y-2.5">
                {selected.status !== 'checked_in' && selected.status !== 'in_service' && (
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => setStatus(selected, 'checked_in')}
                    className="w-full rounded-xl py-3.5 text-[14px] font-semibold"
                    style={{ background: 'var(--text-primary)', color: 'var(--invert-text, #fff)' }}
                  >
                    Check in
                  </button>
                )}
                <Link
                  to={`${deskTo('/billing')}?appointmentId=${selected.id}`}
                  className="block w-full text-center rounded-xl py-3.5 text-[14px] font-semibold"
                  style={{ background: 'var(--card-bg)', border: '1px solid var(--border)', color: 'var(--text-primary)' }}
                >
                  Collect payment
                </Link>
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => setStatus(selected, 'no_show')}
                  className="w-full py-2.5 text-[13.5px] font-semibold"
                  style={{ color: 'var(--danger)' }}
                >
                  Didn't arrive
                </button>
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  )
}
