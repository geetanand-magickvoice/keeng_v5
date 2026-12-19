import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { Link } from 'react-router-dom'
import { Plus, Search, X } from 'lucide-react'
import { del, get, patch, post } from '../../lib/api'
import useDeskPath from '../../hooks/useDeskPath'
import DataTable from '../../components/ui/DataTable'
import SearchSelect from '../../components/ui/SearchSelect'
import ServicePicker from '../../components/ui/ServicePicker'
import RowMenu from '../../components/ui/RowMenu'
import { useAuth } from '../../store/auth'
import MoveDialog from './MoveDialog.jsx'
import { SalonPicker, inr, useDeskSalon, visitAmount } from './useDeskSalon.jsx'

const STATUSES = ['all', 'booked', 'confirmed', 'checked_in', 'in_service', 'billed', 'no_show', 'cancelled']
const LOCKED = new Set(['completed', 'billed'])
const STATUS_LABELS = { no_show: "Didn't arrive", checked_in: 'Checked in', in_service: 'In service' }
const label = s => STATUS_LABELS[s] || String(s || '').replaceAll('_', ' ')
const VISIT_NOTE = /^__visit:([0-9a-f-]{36})__(?:\n)?/i
const visitKey = notes => String(notes || '').match(VISIT_NOTE)?.[1] || null
const withVisitNote = (visitId, notes) => {
  const body = String(notes || '').trim()
  if (!visitId) return body || null
  return body ? `__visit:${visitId}__\n${body}` : `__visit:${visitId}__`
}

/** Services booked together (same visit note) are one row. Later visits of the same guest stay separate. */
function groupVisitRows(list) {
  const sorted = [...list].sort((a, b) => new Date(a.startsAt) - new Date(b.startsAt))
  const used = new Set()
  const out = []
  for (const row of sorted) {
    if (used.has(String(row.id))) continue
    const key = visitKey(row.notes)
    const parts = [row]
    used.add(String(row.id))
    if (key) {
      for (const other of sorted) {
        if (used.has(String(other.id))) continue
        if (visitKey(other.notes) === key && String(other.customerId) === String(row.customerId)) {
          parts.push(other)
          used.add(String(other.id))
        }
      }
    }
    parts.sort((a, b) => new Date(a.startsAt) - new Date(b.startsAt))
    const first = parts[0]
    const last = parts[parts.length - 1]
    const homeParts = parts.filter(p => p.place === 'home')
    const statuses = parts.map(p => p.status)
    const status = statuses.every(s => s === statuses[0])
      ? statuses[0]
      : (statuses.find(s => s === 'billed' || s === 'completed')
        || statuses.find(s => s === 'in_service')
        || statuses.find(s => s === 'checked_in')
        || statuses.find(s => s === 'confirmed')
        || statuses[0])
    out.push({
      ...first,
      ids: parts.map(p => p.id),
      serviceName: parts.map(p => p.serviceName).filter(Boolean).join(', '),
      durationMinutes: parts.reduce((sum, p) => sum + (Number(p.durationMinutes) || 0), 0),
      price: parts.reduce((sum, p) => sum + (Number(p.price) || 0), 0),
      place: homeParts.length ? 'home' : (first.place || 'salon'),
      homeChargeSet: homeParts.every(p => p.homeChargeSet),
      homeChargePending: homeParts.some(p => p.homeChargePending),
      homeCharge: homeParts.some(p => p.homeCharge == null)
        ? null
        : homeParts.reduce((sum, p) => sum + (Number(p.homeCharge) || 0), 0),
      startsAt: first.startsAt,
      endsAt: last.endsAt,
      status,
      _parts: parts,
    })
  }
  return out
}

const emptyBook = { salonId: '', serviceIds: [], staffUserId: '', customerId: '', customerName: '', customerPhone: '', customerEmail: '', when: '', source: 'desk', notes: '', place: 'salon', address: '', homeCharge: '' }
const localDay = () => {
  const day = new Date()
  return `${day.getFullYear()}-${String(day.getMonth() + 1).padStart(2, '0')}-${String(day.getDate()).padStart(2, '0')}`
}
const dayOptions = () => Array.from({ length: 14 }, (_, i) => {
  const day = new Date()
  day.setDate(day.getDate() + i)
  const key = `${day.getFullYear()}-${String(day.getMonth() + 1).padStart(2, '0')}-${String(day.getDate()).padStart(2, '0')}`
  return { key, label: day.toLocaleDateString('en-IN', { weekday: 'short', day: 'numeric', month: 'short' }) }
})

export default function AppointmentsPage() {
  const user = useAuth(s => s.user)
  const desk = useDeskSalon()
  const deskTo = useDeskPath()
  const isCustomer = user?.role === 'customer'
  const isStaff = user?.role === 'staff'
  const canPriceHome = ['super_admin', 'admin', 'manager', 'staff'].includes(user?.role)
  const isManager = user?.role === 'manager'
  const canMove = !isCustomer && !isStaff
  const [rows, setRows] = useState(null)
  const [error, setError] = useState('')
  const [search, setSearch] = useState('')
  const [filter, setFilter] = useState('all')
  const [open, setOpen] = useState(false)
  const [form, setForm] = useState(emptyBook)
  const [saving, setSaving] = useState(false)
  const [formError, setFormError] = useState('')
  const [options, setOptions] = useState({ salons: [], services: [], categories: [], staff: [], customers: [] })
  const [moving, setMoving] = useState(null)
  const [bills, setBills] = useState([])
  const [step, setStep] = useState(1)
  const [slots, setSlots] = useState([])
  const [chosen, setChosen] = useState(null)
  const [slotDay, setSlotDay] = useState(localDay)
  const [done, setDone] = useState(null)
  const [busyId, setBusyId] = useState(null)
  const [customerMode, setCustomerMode] = useState('new')
  const [statusConfirm, setStatusConfirm] = useState(null)
  const savingStatus = useRef(false)
  const knownIds = useRef(null)
  const [fresh, setFresh] = useState([])

  const ACTION_COPY = {
    confirmed: { title: 'Confirm this booking?', body: 'Mark this appointment as confirmed?', ok: 'Confirm' },
    checked_in: { title: 'Check in guest?', body: 'Mark this guest as checked in?', ok: 'Check in' },
    in_service: { title: 'Start service?', body: 'Mark this appointment as in service?', ok: 'Start' },
    completed: { title: 'Complete visit?', body: 'Mark this appointment as completed? A bill may be created.', ok: 'Complete' },
    no_show: { title: "Mark as didn't arrive?", body: 'Guest did not come for this appointment?', ok: "Didn't arrive" },
    cancelled: { title: 'Cancel appointment?', body: 'Cancel this appointment? This cannot be undone from here.', ok: 'Cancel booking' },
  }

  const askStatus = (row, status) => {
    const ids = row.ids || [row.id]
    const copy = ACTION_COPY[status]
    if (!copy) {
      setStatus(ids, status)
      return
    }
    const needsCharge = canPriceHome && row.place === 'home' && !row.homeChargeSet && ['confirmed', 'checked_in', 'in_service', 'completed'].includes(status)
    setStatusConfirm({
      id: row.id,
      ids,
      status,
      name: row.customerName || 'this guest',
      service: row.serviceName || 'appointment',
      needsCharge,
      homeCharge: '',
      chargeError: '',
      ...copy,
    })
  }

  const askRemove = row => {
    const ids = row.ids || [row.id]
    setStatusConfirm({
      id: row.id,
      ids,
      action: 'remove',
      status: 'remove',
      name: row.customerName || 'this guest',
      service: row.serviceName || 'appointment',
      title: 'Remove this booking?',
      body: ids.length > 1
        ? `Permanently remove this visit (${ids.length} services) from the list?`
        : 'Permanently remove this booking from the list?',
      ok: 'Remove booking',
    })
  }

  const removeBooking = async ids => {
    const list = (Array.isArray(ids) ? ids : [ids]).map(String)
    savingStatus.current = true
    setBusyId(list[0])
    setError('')
    const previous = rows
    setRows(current => (current || []).filter(row => !list.includes(String(row.id))))
    try {
      for (const id of list) await del(`/appointments/${id}`)
      setFresh(current => {
        const next = current.filter(item => !list.includes(String(item.id)))
        if (filter === 'new' && next.length === 0) setFilter('all')
        return next
      })
    } catch (err) {
      setRows(previous)
      setError(err.message || 'Could not remove booking')
    } finally {
      savingStatus.current = false
      setBusyId(null)
    }
  }

  const load = useCallback((signal) => {
    const params = new URLSearchParams()
    if (!isCustomer && desk.salonId) params.set('salonId', desk.salonId)
    get(`/appointments${params.size ? `?${params}` : ''}`, signal ? { signal } : undefined)
      .then(data => {
        const ids = (data || []).map(row => String(row.id))
        if (knownIds.current) {
          const added = (data || []).filter(row => !knownIds.current.has(String(row.id)))
          if (added.length) {
            setFresh(current => {
              const seen = new Set(current.map(row => String(row.id)))
              return [...added.filter(row => !seen.has(String(row.id))), ...current]
            })
          }
        }
        knownIds.current = new Set([...(knownIds.current || []), ...ids])
        setRows(data)
        setError('')
      })
      .catch(e => {
        if (e.name === 'AbortError') return
        setError(e.message)
      })
    if (isCustomer) {
      get('/me/bills', signal ? { signal } : undefined).then(setBills).catch(e => { if (e.name !== 'AbortError') setBills([]) })
    } else if (desk.salonId) {
      get(`/invoices?salonId=${desk.salonId}`, signal ? { signal } : undefined).then(setBills).catch(e => { if (e.name !== 'AbortError') setBills([]) })
    } else {
      setBills([])
    }
  }, [desk.salonId, isCustomer])

  useEffect(() => {
    const ac = new AbortController()
    load(ac.signal)
    const timer = setInterval(() => {
      if (savingStatus.current || document.visibilityState === 'hidden') return
      load()
    }, 4000)
    return () => { ac.abort(); clearInterval(timer) }
  }, [load])

  const billByAppointment = useMemo(() => {
    const map = new Map()
    for (const bill of bills || []) {
      if (bill.appointmentId) map.set(String(bill.appointmentId), bill)
    }
    // Multi-service visits share one invoice on the primary appointment — mirror it to siblings.
    for (const row of rows || []) {
      const key = visitKey(row.notes)
      if (!key) continue
      const bill = map.get(String(row.id))
      if (!bill) continue
      for (const other of rows || []) {
        if (String(other.customerId) !== String(row.customerId)) continue
        if (visitKey(other.notes) === key) map.set(String(other.id), bill)
      }
    }
    return map
  }, [bills, rows])

  const billFor = row => (row.ids || [row.id]).map(id => billByAppointment.get(String(id))).find(Boolean)

  const openBook = async () => {
    setFormError('')
    setStep(1)
    setChosen(null)
    setSlots([])
    setCustomerMode('new')
    const salonId = isCustomer ? '' : desk.salonId
    setForm({ ...emptyBook, salonId, source: 'desk', staffUserId: isStaff ? user.id : 'any' })
    setOpen(true)
    if (isCustomer) {
      const salons = await get('/public/salons').catch(() => [])
      setOptions({ salons, services: [], categories: [], staff: [], customers: [] })
    }
  }

  useEffect(() => {
    if (!open || !form.salonId) return
    const salonId = form.salonId
    Promise.all([
      get(`/services?salonId=${salonId}`).catch(() => []),
      get(`/service-categories?salonId=${salonId}`).catch(() => []),
      get(`/staff?salonId=${salonId}`).catch(() => []),
      isCustomer ? Promise.resolve([]) : get(`/customers?salonId=${salonId}`).catch(() => []),
    ]).then(([services, categories, staff, customers]) => setOptions(o => ({ ...o, services, categories, staff, customers })))
  }, [open, form.salonId, isCustomer])

  const selectedServices = useMemo(
    () => form.serviceIds.map(id => options.services.find(s => s.id === id)).filter(Boolean),
    [form.serviceIds, options.services],
  )
  const totalMinutes = selectedServices.reduce((sum, s) => sum + (s.durationMinutes || 0), 0)

  useEffect(() => {
    if (!open || step < 2 || !form.salonId || !form.serviceIds.length || !slotDay) return
    const params = new URLSearchParams({
      salonId: form.salonId,
      serviceId: form.serviceIds[0],
      day: slotDay,
      durationMinutes: String(totalMinutes || 15),
    })
    form.serviceIds.slice(1).forEach(id => params.append('alsoServiceId', id))
    if (form.staffUserId && form.staffUserId !== 'any') params.set('staffUserId', form.staffUserId)
    if (form.place === 'home') params.set('place', 'home')
    get(`/appointments/slots?${params}`)
      .then(data => { setSlots(data); setFormError('') })
      .catch(err => setFormError(err.message))
  }, [open, step, form.salonId, form.serviceIds, form.staffUserId, form.place, slotDay, totalMinutes])

  const detailsError = () => {
    if (!form.salonId) return 'Choose a salon'
    if (!form.serviceIds.length) return 'Choose at least one service'
    if (form.place === 'home' && !form.address.trim()) return 'Enter the home address'
    if (form.place === 'home' && canPriceHome && form.homeCharge === '') return 'Enter the home charge'
    if (!isCustomer && customerMode === 'existing' && !form.customerId) return 'Choose an existing customer'
    if (!isCustomer && customerMode === 'new' && !form.customerId) {
      if (!form.customerName.trim()) return 'Enter the customer name before continuing'
      if (!/^\d{10}$/.test(form.customerPhone)) return 'Enter a 10-digit phone number'
      if (form.customerEmail.trim() && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(form.customerEmail.trim())) return 'Enter a valid email for the confirmation'
    }
    return ''
  }

  const book = async () => {
    const missing = detailsError()
    if (missing) { setFormError(missing); setStep(1); return }
    if (!chosen || chosen.bookable === false) { setFormError('Pick an open time'); setStep(2); return }
    setSaving(true)
    setFormError('')
    try {
      const typedName = form.customerName.trim()
      const known = !isCustomer && !form.customerId
        ? options.customers.find(c => c.phone && c.phone === form.customerPhone.trim())
        : null
      let customerId = form.customerId || known?.id || null
      let guest = {
        customerName: typedName,
        customerPhone: form.customerPhone.trim(),
        customerEmail: form.customerEmail.trim() || null,
      }
      // Book each service back-to-back; list UI groups them into one visit row.
      const visitId = form.serviceIds.length > 1 ? crypto.randomUUID() : null
      const notes = withVisitNote(visitId, form.notes)
      let cursor = new Date(chosen.startsAt)
      const created = []
      for (const [index, serviceId] of form.serviceIds.entries()) {
        const body = {
          salonId: form.salonId,
          serviceId,
          startsAt: cursor.toISOString(),
          staffUserId: chosen.staffUserId,
          notes,
          source: isCustomer ? 'online' : form.source,
          place: form.place || 'salon',
          address: form.place === 'home' ? form.address.trim() : null,
        }
        if (form.place === 'home' && canPriceHome) body.homeCharge = index === 0 ? Number(form.homeCharge) : 0
        if (!isCustomer) {
          if (customerId) body.customerId = customerId
          else {
            body.customerName = guest.customerName
            body.customerPhone = guest.customerPhone
            if (guest.customerEmail) body.customerEmail = guest.customerEmail
          }
        }
        const saved = await post('/appointments', body)
        created.push(saved)
        customerId = saved.customerId || customerId
        cursor = new Date(saved.endsAt || cursor.getTime() + (saved.durationMinutes || 0) * 60000)
      }
      const saved = created[created.length - 1]
      const customer = saved?.customerName || known?.fullName || (form.customerId
        ? options.customers.find(c => c.id === form.customerId)?.fullName
        : typedName) || user.fullName
      const reused = !form.customerId && typedName && customer.toLowerCase() !== typedName.toLowerCase()
      const serviceLabel = created.map(row => row.serviceName).filter(Boolean).join(', ')
        || selectedServices.map(s => s.name).join(', ')
        || 'Appointment'
      setDone({
        customer,
        reused,
        service: serviceLabel,
        when: `${chosen.label} · ${new Date(`${slotDay}T00:00:00`).toLocaleDateString('en-IN', { weekday: 'short', day: 'numeric', month: 'short' })}`,
        staff: chosen.staffName,
      })
      setOpen(false)
      load()
    } catch (err) {
      setFormError(err.message)
      load()
    } finally {
      setSaving(false)
    }
  }

  const setStatus = async (ids, status, extra = {}) => {
    const list = (Array.isArray(ids) ? ids : [ids]).map(String).filter(Boolean)
    if (!list.length) return
    savingStatus.current = true
    setBusyId(list[0])
    setError('')
    const shown = status === 'completed' ? 'billed' : status
    setRows(current => (current || []).map(row => (
      list.includes(String(row.id)) ? { ...row, status: shown } : row
    )))
    try {
      let billed = false
      for (const [index, id] of list.entries()) {
        const body = { status }
        if (extra.homeCharge != null && extra.homeCharge !== '') {
          body.homeCharge = index === 0 ? Number(extra.homeCharge) : 0
        }
        const saved = await patch(`/appointments/${id}`, body)
        setRows(current => (current || []).map(row => (
          String(row.id) === String(id) ? { ...row, ...saved, status: saved.status || shown } : row
        )))
        if (status === 'completed' || saved.status === 'billed') billed = true
      }
      if (billed) {
        if (isCustomer) {
          get('/me/bills').then(setBills).catch(() => {})
        } else if (desk.salonId) {
          get(`/invoices?salonId=${desk.salonId}`).then(setBills).catch(() => {})
        }
      }
      setFresh(current => {
        const next = current.filter(item => !list.includes(String(item.id)))
        if (filter === 'new' && next.length === 0) setFilter('all')
        return next
      })
      // Keep the row visible after status moves away from the active filter.
      if (filter !== 'all' && filter !== 'new' && filter !== shown && !(status === 'completed' && filter === 'billed')) {
        setFilter('all')
      }
    } catch (err) {
      setError(err.message || 'Could not update status')
      load()
    } finally {
      savingStatus.current = false
      setBusyId(null)
    }
  }

  const isFreshRow = row => (row.ids || [row.id]).some(id => fresh.some(item => String(item.id) === String(id)))
  const freshCount = groupVisitRows(fresh).length

  const filtered = groupVisitRows(
    (rows || []).filter(row => {
      const hay = `${row.customerName} ${row.serviceName} ${row.staffName || ''}`.toLowerCase()
      const statusOk = filter === 'all' || (filter === 'new' ? fresh.some(item => String(item.id) === String(row.id)) : row.status === filter)
      return hay.includes(search.toLowerCase()) && statusOk
    }),
  )
    .slice()
    .sort((a, b) => {
      const rank = row => {
        if (row.status === 'cancelled' || row.status === 'no_show') return 3
        const bill = billFor(row)
        if (bill?.status === 'paid') return 2
        return 1
      }
      const byRank = rank(a) - rank(b)
      if (byRank) return byRank
      return new Date(b.startsAt).getTime() - new Date(a.startsAt).getTime()
    })

  return (
    <div className={open ? 'h-full min-h-0 flex flex-col gap-3' : 'space-y-5 w-full'}>
      {isCustomer && (
        <p className="text-[13px] text-fg-muted">
          Request a salon or home visit. For home, enter the address. The salon types the charge when they accept it, and you see that amount only after it is entered.
        </p>
      )}
      {statusConfirm && createPortal(
        <div className="fixed inset-0 z-[200] bg-black/50 flex items-center justify-center p-4" onClick={() => setStatusConfirm(null)}>
          <div
            role="dialog"
            aria-modal="true"
            onClick={e => e.stopPropagation()}
            className="w-full max-w-sm rounded-xl p-5 space-y-4 shadow-2xl"
            style={{ background: 'var(--card-bg)', border: '1px solid var(--card-border)' }}
          >
            <div>
              <h3 className="text-[15px] font-semibold text-fg">{statusConfirm.title}</h3>
              <p className="text-[13px] text-fg-2 mt-1.5">
                {statusConfirm.body}{' '}
                <span className="text-fg font-medium">{statusConfirm.name}</span>
                {statusConfirm.service ? ` · ${statusConfirm.service}` : ''}.
              </p>
            </div>
            {statusConfirm.needsCharge && (
              <label className="block text-[12px] text-fg-muted">
                Home charge ₹
                <input
                  type="number"
                  min="0"
                  className="input-field text-sm mt-1"
                  value={statusConfirm.homeCharge}
                  onChange={e => setStatusConfirm(current => ({ ...current, homeCharge: e.target.value, chargeError: '' }))}
                  placeholder="Enter the charge for this visit"
                />
                <span className="block mt-1">The customer sees this amount after you accept the request.</span>
                {statusConfirm.chargeError && <span className="block mt-1" style={{ color: 'var(--danger)' }}>{statusConfirm.chargeError}</span>}
              </label>
            )}
            <div className="flex justify-end gap-2">
              <button type="button" onClick={() => setStatusConfirm(null)} className="btn-ghost px-3 py-1.5 rounded-lg text-[13px] font-medium">
                Back
              </button>
              <button
                type="button"
                onClick={() => {
                  const { id, ids, status, action, needsCharge, homeCharge } = statusConfirm
                  if (needsCharge && homeCharge === '') {
                    setStatusConfirm(current => ({ ...current, chargeError: 'Enter the home charge' }))
                    return
                  }
                  setStatusConfirm(null)
                  const target = ids?.length ? ids : [id]
                  if (action === 'remove') removeBooking(target)
                  else setStatus(target, status, needsCharge ? { homeCharge } : {})
                }}
                className="px-3.5 py-1.5 rounded-lg text-[13px] font-medium"
                style={statusConfirm.status === 'cancelled' || statusConfirm.action === 'remove'
                  ? { background: 'var(--danger-soft)', color: 'var(--danger)' }
                  : { background: 'var(--brand)', color: '#fff' }}
              >
                {statusConfirm.ok}
              </button>
            </div>
          </div>
        </div>,
        document.body,
      )}
      {!open && (
      <>
      <div className="sticky -top-4 sm:-top-5 lg:-top-6 z-20 -mx-4 px-4 sm:-mx-5 sm:px-5 lg:-mx-6 lg:px-6 -mt-4 sm:-mt-5 lg:-mt-6 pt-3 pb-2" style={{ background: 'var(--bg)' }}>
      <div className="flex items-center gap-2 flex-wrap sm:flex-nowrap min-w-0">
        <SearchSelect
          className="w-full sm:w-[190px] flex-shrink-0"
          value={filter === 'new' ? 'all' : filter}
          placeholder="Status"
          searchable={false}
          onChange={setFilter}
          options={STATUSES.map(s => ({
            value: s,
            label: s === 'all' ? 'All statuses' : label(s).replace(/\b\w/g, c => c.toUpperCase()),
          }))}
        />
        {!isCustomer && freshCount > 0 && (
          <>
            <button
              type="button"
              onClick={() => setFilter('all')}
              className="px-4 py-2.5 rounded-xl text-[14px] font-semibold whitespace-nowrap flex-shrink-0"
              style={{
                background: 'var(--card-bg)',
                color: 'var(--text-primary)',
                border: filter === 'all' ? '1.5px solid var(--text-primary)' : '1px solid var(--border)',
              }}
            >
              All
            </button>
            <button
              type="button"
              onClick={() => setFilter('new')}
              className="px-4 py-2.5 rounded-xl text-[14px] font-semibold whitespace-nowrap flex-shrink-0"
              style={{
                background: 'var(--card-bg)',
                color: 'var(--text-primary)',
                border: filter === 'new' ? '1.5px solid var(--text-primary)' : '1px solid var(--border)',
              }}
            >
              New {freshCount}
            </button>
          </>
        )}
        <div className="flex items-center gap-2 w-full sm:w-auto sm:flex-1 min-w-0 sm:justify-end">
          {!isCustomer && !isManager && <SalonPicker {...desk} />}
          <div className="relative w-full sm:w-[220px]">
            <Search size={15} className="absolute left-3 top-1/2 -translate-y-1/2 text-fg-muted pointer-events-none" />
            <input
              value={search}
              onChange={e => setSearch(e.target.value)}
              placeholder="Search guest or service"
              className="input-field pl-9 text-sm py-2 w-full"
            />
          </div>
          <button onClick={openBook} className="btn-primary px-3.5 py-2 rounded-xl text-sm inline-flex items-center gap-1.5 whitespace-nowrap">
            <Plus size={15} /> Book
          </button>
        </div>
      </div>
      </div>

      {isCustomer && bills.some(bill => bill.status === 'unpaid') && (
        <div className="space-y-2">
          <div>
            <p className="text-fg font-semibold">Bills to pay</p>
            <p className="text-[12.5px] text-fg-muted">Paying here updates the bill, your points, and the salon’s records. Cash is still paid at the desk.</p>
          </div>
          <DataTable
            rows={bills.filter(bill => bill.status === 'unpaid')}
            keyField="id"
            empty="No unpaid bills."
            columns={[
              { key: 'number', label: 'Bill' },
              { key: 'total', label: 'Amount', align: 'right', render: bill => inr.format(bill.total) },
              {
                key: 'actions',
                label: 'Pay',
                render: bill => (
                  <div className="flex gap-1.5 flex-wrap" onClick={e => e.stopPropagation()}>
                    <button type="button" className="btn-primary px-2.5 py-1 rounded-lg text-[12px]" onClick={() => post(`/me/bills/${bill.id}/pay`, { payMethod: 'upi' }).then(load).catch(err => setError(err.message))}>UPI</button>
                    <button type="button" className="btn-ghost px-2.5 py-1 rounded-lg text-[12px]" onClick={() => post(`/me/bills/${bill.id}/pay`, { payMethod: 'card' }).then(load).catch(err => setError(err.message))}>Card</button>
                  </div>
                ),
              },
            ]}
          />
        </div>
      )}

      {error && <p className="text-sm" style={{ color: 'var(--danger)' }}>{error}</p>}
      {rows && filtered.length === 0 && (
        <div
          className="rounded-2xl px-6 py-14 text-center"
          style={{ background: 'var(--card-bg)', border: '1px solid var(--card-border)' }}
        >
          <p className="text-[15px] font-semibold text-fg">No appointments</p>
          <p className="text-[13px] text-fg-muted mt-1 max-w-sm mx-auto">
            {search || filter !== 'all'
              ? (filter === 'new' ? 'No new bookings in this search.' : 'Nothing matches this filter. Try another status or clear search.')
              : 'Book the first visit to see it here.'}
          </p>
          {!search && filter === 'all' && (
            <button onClick={openBook} className="btn-primary mt-5 px-4 py-2.5 rounded-xl text-sm inline-flex items-center gap-1.5">
              <Plus size={15} /> Book appointment
            </button>
          )}
        </div>
      )}

      {(rows === null || filtered.length > 0) && (
        <DataTable
          loading={rows === null}
          rows={filtered}
          keyField="id"
          empty="No appointments"
          rowStyle={row => (isFreshRow(row) ? { background: 'var(--bg-2)' } : undefined)}
          columns={[
            {
              key: 'customer',
              label: 'Customer',
              render: row => (
                <span>
                  <span className="font-semibold text-fg">{row.customerName}</span>
                  {isFreshRow(row) && (
                    <span className="block text-[11px] font-semibold" style={{ color: 'var(--brand)' }}>New</span>
                  )}
                  {row.source === 'online' && <span className="block text-[11px] text-fg-muted">Online · catalogue</span>}
                </span>
              ),
            },
            {
              key: 'phone',
              label: 'Phone',
              render: row => row.customerPhone || '—',
            },
            {
              key: 'service',
              label: 'Service',
              render: row => (
                <span>
                  {row.serviceName}
                  <span className="text-fg-muted"> · {row.durationMinutes} min</span>
                  {row.place === 'home' && (
                    <span className="block text-[11px] text-fg-muted">
                      {row.homeChargePending ? 'Home · charge pending' : `Home charge ${inr.format(row.homeCharge || 0)}`}
                    </span>
                  )}
                </span>
              ),
            },
            {
              key: 'when',
              label: 'When',
              render: row => new Date(row.startsAt).toLocaleString('en-IN', { weekday: 'short', day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }),
            },
            { key: 'staff', label: 'Staff', render: row => row.staffName || 'Unassigned' },
            {
              key: 'price',
              label: 'Price',
              align: 'right',
              render: row => {
                const amount = visitAmount(row)
                if (row.place === 'home' && amount == null) return 'Pending'
                return inr.format(amount || 0)
              },
            },
            {
              key: 'status',
              label: 'Status',
              render: row => {
                const bill = billFor(row)
                const pill = {
                  className: 'text-[11px] font-medium capitalize px-2.5 py-1 rounded-full whitespace-nowrap',
                  style: { background: 'var(--brand-soft)', color: 'var(--brand)', border: '1px solid var(--border-brand)' },
                }
                if (row.status === 'billed' || bill) {
                  if (!bill) {
                    return <span {...pill}>Billed</span>
                  }
                  return (
                    <Link
                      to={`${deskTo('/billing')}?billId=${bill.id}`}
                      className={`${pill.className} inline-block`}
                      style={pill.style}
                      onClick={e => e.stopPropagation()}
                    >
                      {bill.number} · {bill.status}
                    </Link>
                  )
                }
                return <span {...pill}>{label(row.status)}</span>
              },
            },
            {
              key: 'actions',
              label: 'Actions',
              align: 'right',
              stopRowClick: true,
              render: row => {
                if (busyId && (row.ids || [row.id]).some(id => String(id) === String(busyId))) {
                  return <span className="text-[12px] text-fg-muted px-2">Updating…</span>
                }
                const open = !LOCKED.has(row.status)
                const canStatus = isStaff || !isCustomer
                const homeWaiting = row.place === 'home' && !row.homeChargeSet
                const items = []
                if (canStatus && open && !(homeWaiting && !canPriceHome)) {
                  if (['booked', 'no_show', 'cancelled'].includes(row.status)) {
                    items.push({ label: 'Confirm', onClick: () => askStatus(row, 'confirmed') })
                  }
                  if (['booked', 'confirmed', 'no_show', 'cancelled'].includes(row.status)) {
                    items.push({ label: 'Check in', onClick: () => askStatus(row, 'checked_in') })
                  }
                  if (['checked_in', 'confirmed', 'booked'].includes(row.status)) {
                    items.push({ label: 'Start', onClick: () => askStatus(row, 'in_service') })
                  }
                  if (!['no_show', 'cancelled'].includes(row.status)) {
                    items.push({ label: 'Complete', onClick: () => askStatus(row, 'completed') })
                  }
                }
                if (canMove && open) {
                  items.push({ label: 'Re-schedule', onClick: () => setMoving(row) })
                }
                if (canStatus && open && !['no_show', 'cancelled', 'billed', 'completed'].includes(row.status)) {
                  items.push({ label: "Didn't arrive", onClick: () => askStatus(row, 'no_show'), danger: true })
                }
                if (open && row.status !== 'cancelled' && (isCustomer ? ['booked', 'confirmed'].includes(row.status) : true)) {
                  items.push({ label: 'Cancel', onClick: () => askStatus(row, 'cancelled'), danger: true })
                }
                if (canMove) {
                  items.push({ label: 'Remove booking', onClick: () => askRemove(row), danger: true })
                }
                if (items.length === 0) return null
                return (
                  <div className="flex justify-end" onClick={e => e.stopPropagation()}>
                    <RowMenu items={items} label={`Actions for ${row.customerName || 'appointment'}`} />
                  </div>
                )
              },
            },
          ]}
        />
      )}
      </>
      )}

      {open && (
        <form
          onSubmit={e => { e.preventDefault(); if (step === 3) book() }}
          className="w-full flex-1 min-h-0 rounded-2xl overflow-hidden flex flex-col"
          style={{ background: 'var(--card-bg)', border: '1px solid var(--card-border)' }}
        >
          <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2 px-4 sm:px-5 py-2.5" style={{ borderBottom: '1px solid var(--border)' }}>
            <div className="min-w-0 flex-shrink-0">
              <h2 className="text-[14px] font-semibold text-fg tracking-tight">Book appointment</h2>
              <p className="text-[11px] text-fg-muted">
                {step === 1 ? 'Service and guest details' : step === 2 ? 'Pick an available time' : 'Review and confirm'}
              </p>
            </div>
            <div className="flex items-center gap-2 sm:ml-auto">
              <div className="flex items-center gap-2">
                {['Details', 'Time', 'Confirm'].map((name, index) => {
                  const n = index + 1
                  const active = step === n
                  const doneStep = step > n
                  return (
                    <div key={name} className="flex items-center gap-2">
                      <span
                        className="w-5 h-5 rounded-full text-[10px] font-semibold flex items-center justify-center flex-shrink-0"
                        style={active || doneStep
                          ? { background: 'var(--brand)', color: '#fff' }
                          : { background: 'var(--bg-3)', color: 'var(--text-muted)' }}
                      >
                        {n}
                      </span>
                      <span className={`text-[12px] font-medium whitespace-nowrap ${active ? 'text-fg' : 'text-fg-muted'}`}>{name}</span>
                      {n < 3 && <span className="w-6 h-px flex-shrink-0" style={{ background: doneStep || active ? 'var(--brand)' : 'var(--border)' }} />}
                    </div>
                  )
                })}
              </div>
              <button
                type="button"
                aria-label="Close"
                onClick={() => setOpen(false)}
                className="btn-icon-close"
              >
                <X size={15} strokeWidth={2.25} />
              </button>
            </div>
          </div>

          <div className="px-5 sm:px-6 py-4 w-full flex-1 min-h-0 overflow-y-auto">
            {formError && (
              <p className="text-[13px] rounded-xl px-3 py-2.5 mb-5" style={{ color: 'var(--danger)', background: 'var(--danger-soft)' }}>
                {formError}
              </p>
            )}

            {step === 1 && (
              <div className="space-y-5">
                <div className={`grid grid-cols-1 gap-5 ${isCustomer ? 'lg:grid-cols-3' : 'lg:grid-cols-[1.55fr_1fr]'}`}>
                  <section className="rounded-xl p-4 sm:p-5 space-y-5 min-w-0" style={{ background: 'var(--bg-2)', border: '1px solid var(--border)' }}>
                    <p className="text-[15px] font-semibold text-fg">Service & stylist</p>

                    <div className={`grid grid-cols-1 gap-3.5 ${(isCustomer || (!isManager && desk.salons.length > 1)) ? 'sm:grid-cols-2' : ''}`}>
                      {(isCustomer || (!isManager && desk.salons.length > 1)) && (
                        <label className="block min-w-0">
                          <span className="text-[12px] font-medium text-fg-2">Salon</span>
                          <SearchSelect
                            className="mt-1.5"
                            value={form.salonId}
                            placeholder="Select salon"
                            onChange={salonId => setForm(f => ({ ...f, salonId, serviceIds: [], staffUserId: isCustomer || !isStaff ? 'any' : user.id, customerId: isCustomer ? f.customerId : '' }))}
                            options={(isCustomer ? options.salons : desk.salons).map(s => ({
                              value: s.id,
                              label: s.businessName ? `${s.businessName} · ${s.name}` : s.name,
                            }))}
                          />
                        </label>
                      )}
                      <label className="block min-w-0">
                        <span className="text-[12px] font-medium text-fg-2">Stylist</span>
                        <SearchSelect
                          className="mt-1.5"
                          value={form.staffUserId}
                          placeholder="Any available"
                          onChange={staffUserId => setForm(f => ({ ...f, staffUserId }))}
                          options={[
                            { value: 'any', label: form.place === 'home' ? 'Any stylist free for home' : 'Any available' },
                            ...(form.place === 'home' ? options.staff.filter(person => person.availableForHome) : options.staff).map(s => ({
                              value: s.userId,
                              label: `${s.fullName}${s.jobTitle ? ` · ${s.jobTitle}` : ''}`,
                            })),
                          ]}
                          searchable={options.staff.length > 6}
                        />
                      </label>
                    </div>

                    <div className="space-y-2">
                      <div className="flex items-baseline justify-between gap-2">
                        <span className="text-[12px] font-medium text-fg-2">Services</span>
                        {form.serviceIds.length > 0 && (
                          <span className="text-[11.5px] text-fg-muted tabular-nums">
                            {form.serviceIds.length} selected · {totalMinutes} min
                          </span>
                        )}
                      </div>
                      <ServicePicker
                        services={options.services || []}
                        categories={options.categories}
                        selectedIds={form.serviceIds}
                        onChange={serviceId => setForm(f => {
                          const on = f.serviceIds.some(id => String(id) === String(serviceId))
                          return {
                            ...f,
                            serviceIds: on
                              ? f.serviceIds.filter(id => String(id) !== String(serviceId))
                              : [...f.serviceIds, serviceId],
                          }
                        })}
                        emptyHint={
                          !form.salonId
                            ? 'Choose a salon to see services.'
                            : 'No services yet. Add one under Services first.'
                        }
                      />
                      {selectedServices.length > 0 && (
                        <div className="flex flex-wrap gap-1.5 pt-0.5">
                          {selectedServices.map(s => (
                            <button
                              type="button"
                              key={s.id}
                              onClick={() => setForm(f => ({
                                ...f,
                                serviceIds: f.serviceIds.filter(id => String(id) !== String(s.id)),
                              }))}
                              className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg text-[12px] font-medium"
                              style={{ background: 'var(--brand-soft)', color: 'var(--brand)', border: '1px solid var(--border-brand)' }}
                              title="Remove service"
                            >
                              {s.name}
                              <span aria-hidden className="opacity-70">×</span>
                            </button>
                          ))}
                        </div>
                      )}
                    </div>
                  </section>

                  <div className={isCustomer ? 'contents' : 'flex flex-col gap-5 min-w-0'}>
                  {user?.featureFlags?.homeService !== false && <section className="rounded-xl p-4 sm:p-5 space-y-3 min-w-0" style={{ background: 'var(--bg-2)', border: '1px solid var(--border)' }}>
                    <div>
                      <p className="text-[15px] font-semibold text-fg tracking-tight">Visit type</p>
                      <p className="text-[12px] text-fg-muted mt-0.5">Salon visit or home visit</p>
                    </div>
                    <div className="grid grid-cols-2 gap-2">
                      {[['salon', 'Salon'], ['home', 'Home']].map(([key, label]) => (
                        <button
                          type="button"
                          key={key}
                          onClick={() => setForm(f => ({
                            ...f,
                            place: key,
                            staffUserId: key === 'home' && f.staffUserId !== 'any' && !options.staff.some(person => String(person.userId) === String(f.staffUserId) && person.availableForHome)
                              ? 'any'
                              : f.staffUserId,
                          }))}
                          className="px-3 py-2 rounded-xl text-[13px] font-medium"
                          style={form.place === key
                            ? { background: 'var(--brand)', color: 'var(--invert-text)' }
                            : { background: 'var(--surface)', color: 'var(--text-primary)', border: '1px solid var(--border)' }}
                        >
                          {label}
                        </button>
                      ))}
                    </div>
                    {form.place === 'home' && (
                      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                        <label className="text-[12px] text-fg-muted sm:col-span-2">Address
                          <input className="input-field text-sm mt-1" value={form.address} onChange={e => setForm(f => ({ ...f, address: e.target.value }))} placeholder="House, street, area" />
                        </label>
                        {canPriceHome ? (
                          <label className="text-[12px] text-fg-muted sm:col-span-2">Home charge ₹
                            <input type="number" min="0" className="input-field text-sm mt-1" value={form.homeCharge} onChange={e => setForm(f => ({ ...f, homeCharge: e.target.value }))} placeholder="Enter the charge for this visit" />
                          </label>
                        ) : (
                          <p className="text-[12px] text-fg-muted sm:col-span-2">Request the visit. The salon adds the home charge when they accept it.</p>
                        )}
                      </div>
                    )}
                  </section>}

                  {!isCustomer && (
                    <section className="rounded-xl p-4 sm:p-5 space-y-4 min-w-0" style={{ background: 'var(--bg-2)', border: '1px solid var(--border)' }}>
                      <div>
                        <p className="text-[13px] font-semibold text-fg">Customer</p>
                        <p className="text-[12px] text-fg-muted mt-0.5">Existing guest or new profile</p>
                      </div>
                      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3.5">
                        <div className="sm:col-span-2 grid grid-cols-2 gap-2">
                          {[['existing', 'Existing customer'], ['new', 'New customer']].map(([key, label]) => (
                            <button
                              type="button"
                              key={key}
                              onClick={() => {
                                setCustomerMode(key)
                                setForm(f => ({ ...f, customerId: '', customerName: '', customerPhone: '', customerEmail: '' }))
                              }}
                              className="px-3 py-2 rounded-xl text-[13px] font-medium"
                              style={customerMode === key
                                ? { background: 'var(--brand)', color: '#fff' }
                                : { background: 'var(--input-bg)', color: 'var(--text-secondary)', border: '1px solid var(--border)' }}
                            >
                              {label}
                            </button>
                          ))}
                        </div>
                        {customerMode === 'existing' && (
                          <label className="block sm:col-span-2">
                            <span className="text-[12px] font-medium text-fg-2">Customer</span>
                            <SearchSelect
                              className="mt-1.5"
                              value={form.customerId}
                              placeholder="Search customer"
                              onChange={customerId => setForm(f => ({ ...f, customerId, customerName: '', customerPhone: '', customerEmail: '' }))}
                              options={options.customers.map(c => ({ value: c.id, label: `${c.fullName}${c.phone ? ` · ${c.phone}` : ''}${c.email ? ` · ${c.email}` : ''}` }))}
                            />
                          </label>
                        )}
                        {customerMode === 'new' && (
                          <>
                            <label className="block">
                              <span className="text-[12px] font-medium text-fg-2">Full name</span>
                              <input
                                className={`input-field text-sm mt-1.5 ${formError.includes('name') ? 'input-error' : ''}`}
                                placeholder="Guest name"
                                value={form.customerName}
                                onChange={e => setForm(f => ({ ...f, customerName: e.target.value }))}
                              />
                            </label>
                            <label className="block">
                              <span className="text-[12px] font-medium text-fg-2">Phone</span>
                              <input
                                className={`input-field text-sm mt-1.5 ${formError.includes('phone') ? 'input-error' : ''}`}
                                inputMode="numeric"
                                placeholder="10 digits"
                                value={form.customerPhone}
                                onChange={e => setForm(f => ({ ...f, customerPhone: e.target.value.replace(/\D/g, '').slice(0, 10) }))}
                              />
                            </label>
                            <label className="block sm:col-span-2">
                              <span className="text-[12px] font-medium text-fg-2">Email <span className="text-fg-muted font-normal">(optional)</span></span>
                              <input
                                className="input-field text-sm mt-1.5"
                                placeholder="For confirmation"
                                value={form.customerEmail}
                                onChange={e => setForm(f => ({ ...f, customerEmail: e.target.value }))}
                              />
                            </label>
                          </>
                        )}
                      </div>
                    </section>
                  )}
                  </div>

                  {isCustomer && (
                    <section className="rounded-xl p-4 sm:p-5 lg:col-span-2 flex items-center" style={{ background: 'var(--bg-2)', border: '1px solid var(--border)' }}>
                      <p className="text-[13px] text-fg-2">Choose a salon and service, then continue to pick your time slot.</p>
                    </section>
                  )}
                </div>

                <div className="flex justify-end pt-1" style={{ borderTop: '1px solid var(--border)' }}>
                  <div className="pt-4">
                    <button
                      type="button"
                      className="btn-primary px-6 py-2.5 rounded-xl text-sm"
                      onClick={() => {
                        const message = detailsError()
                        if (message) { setFormError(message); return }
                        setFormError('')
                        setChosen(null)
                        setStep(2)
                      }}
                    >
                      Continue to time
                    </button>
                  </div>
                </div>
              </div>
            )}

            {step === 2 && (
              <div className="space-y-5">
                <div className="grid grid-cols-1 md:grid-cols-4 gap-4 items-end">
                  <label className="block md:col-span-1">
                    <span className="text-[12px] font-medium text-fg-2">Date</span>
                    <SearchSelect
                      className="mt-1.5"
                      value={slotDay}
                      onChange={day => { setSlotDay(day); setChosen(null) }}
                      options={dayOptions().map(day => ({ value: day.key, label: day.label }))}
                      placeholder="Date"
                    />
                  </label>
                  <div className="md:col-span-3 flex md:justify-end items-center gap-2 text-[12.5px] text-fg-muted pb-1">
                    <span>{slots.filter(slot => slot.bookable !== false).length} open slot{slots.filter(slot => slot.bookable !== false).length === 1 ? '' : 's'}</span>
                    {chosen && <span className="text-fg font-medium">· Selected {chosen.label} · {chosen.staffName}</span>}
                  </div>
                </div>

                <div>
                  <p className="text-[12px] font-medium text-fg-2 mb-2.5">
                    {form.place === 'home' ? 'Stylists free at each time' : 'Available slots'}
                  </p>
                  {form.place === 'home' && (
                    <p className="text-[12px] text-fg-muted -mt-1 mb-2.5">Only stylists marked available for home, and only when they are free, including the 30 minute travel buffer. Passed and already booked times stay closed.</p>
                  )}
                  {form.place !== 'home' && (
                    <p className="text-[12px] text-fg-muted -mt-1 mb-2.5">Times that have already passed, or are already booked, stay closed.</p>
                  )}
                  {slots.length === 0 ? (
                    <div className="rounded-xl px-4 py-12 text-center text-[13px] text-fg-muted" style={{ background: 'var(--bg-2)', border: '1px dashed var(--border)' }}>
                      No free slots this day. Try another date or stylist.
                    </div>
                  ) : (
                    <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-5 xl:grid-cols-6 gap-2.5">
                      {slots.map(slot => {
                        const closed = slot.bookable === false
                        const key = `${slot.startsAt}-${slot.staffUserId}-${slot.closedReason || 'open'}`
                        if (closed) {
                          return (
                            <div
                              key={key}
                              aria-disabled="true"
                              className="rounded-xl px-3 py-3 text-left select-none"
                              style={{
                                background: 'linear-gradient(165deg, rgba(255,255,255,0.55), rgba(148,163,184,0.22))',
                                border: '1px solid rgba(255,255,255,0.45)',
                                boxShadow: 'inset 0 1px 0 rgba(255,255,255,0.75), 0 6px 14px rgba(15,23,42,0.05)',
                                backdropFilter: 'blur(8px)',
                                WebkitBackdropFilter: 'blur(8px)',
                                color: 'var(--text-muted)',
                                cursor: 'not-allowed',
                                opacity: 0.8,
                              }}
                            >
                              <span className="block text-[13px] font-semibold">{slot.label}</span>
                              <span className="block text-[11px] mt-0.5 truncate">
                                {slot.closedReason === 'passed' ? 'Passed' : 'Already booked'}
                                {slot.staffName ? ` · ${slot.staffName}` : ''}
                              </span>
                            </div>
                          )
                        }
                        const on = chosen?.startsAt === slot.startsAt && chosen?.staffUserId === slot.staffUserId
                        return (
                          <button
                            type="button"
                            key={key}
                            onClick={() => { setChosen(slot); setFormError('') }}
                            className="rounded-xl px-3 py-3 text-left transition-all"
                            style={on
                              ? { background: 'var(--brand-soft)', border: '1px solid var(--border-brand)', color: 'var(--text-primary)', boxShadow: 'inset 0 0 0 1px var(--brand)' }
                              : { background: 'var(--input-bg)', border: '1px solid var(--border)', color: 'var(--text-primary)' }}
                          >
                            <span className="block text-[13px] font-semibold">{slot.label}</span>
                            <span className="block text-[11px] text-fg-muted mt-0.5 truncate">{slot.staffName}</span>
                          </button>
                        )
                      })}
                    </div>
                  )}
                </div>

                <div className="flex justify-between gap-2.5 pt-4" style={{ borderTop: '1px solid var(--border)' }}>
                  <button type="button" className="btn-ghost px-4 py-2.5 rounded-xl text-sm" onClick={() => setStep(1)}>Back</button>
                  <button
                    type="button"
                    className="btn-primary px-6 py-2.5 rounded-xl text-sm"
                    onClick={() => { if (!chosen || chosen.bookable === false) { setFormError('Pick an open time'); return } setFormError(''); setStep(3) }}
                  >
                    Review booking
                  </button>
                </div>
              </div>
            )}

            {step === 3 && (
              <div className="space-y-5">
                <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-3.5">
                  {[
                    {
                      label: 'Service',
                      value: selectedServices.map(s => s.name).join(', ') || '—',
                      sub: form.serviceIds.length > 1
                        ? `${form.serviceIds.length} services · one visit row`
                        : undefined,
                    },
                    { label: 'When', value: chosen?.label || '—', sub: dayOptions().find(day => day.key === slotDay)?.label },
                    { label: 'Stylist', value: chosen?.staffName || '—' },
                    { label: 'Customer', value: form.customerId ? options.customers.find(c => c.id === form.customerId)?.fullName : form.customerName || user.fullName },
                  ].map(card => (
                    <div key={card.label} className="rounded-xl p-4" style={{ background: 'var(--bg-2)', border: '1px solid var(--border)' }}>
                      <p className="text-[11px] uppercase tracking-[0.08em] text-fg-muted font-semibold">{card.label}</p>
                      <p className="text-[14px] font-semibold text-fg mt-1.5">{card.value}</p>
                      {card.sub && <p className="text-[12px] text-fg-muted mt-0.5">{card.sub}</p>}
                    </div>
                  ))}
                </div>

                <label className="block">
                  <span className="text-[12px] font-medium text-fg-2">Notes <span className="text-fg-muted font-normal">(optional)</span></span>
                  <input
                    className="input-field text-sm mt-1.5"
                    placeholder="Any special request"
                    value={form.notes}
                    onChange={e => setForm(f => ({ ...f, notes: e.target.value }))}
                  />
                </label>

                <div className="flex justify-between gap-2.5 pt-4" style={{ borderTop: '1px solid var(--border)' }}>
                  <button type="button" className="btn-ghost px-4 py-2.5 rounded-xl text-sm" onClick={() => setStep(2)}>Back</button>
                  <button type="submit" disabled={saving} className="btn-primary px-6 py-2.5 rounded-xl text-sm">
                    {saving ? 'Booking…' : 'Confirm booking'}
                  </button>
                </div>
              </div>
            )}
          </div>
        </form>
      )}

      {done && !open && (
        <div
          className="fixed inset-0 z-50 bg-black/50 flex items-center justify-center p-4"
          onClick={() => setDone(null)}
        >
          <div
            role="dialog"
            aria-modal="true"
            aria-labelledby="booking-done-title"
            onClick={e => e.stopPropagation()}
            className="w-full max-w-sm rounded-xl p-5 space-y-4"
            style={{ background: 'var(--card-bg)', border: '1px solid var(--card-border)' }}
          >
            <div
              className="w-10 h-10 rounded-full flex items-center justify-center text-[13px] font-semibold"
              style={{ background: 'var(--success-soft)', color: 'var(--success)' }}
            >
              ✓
            </div>
            <div>
              <h3 id="booking-done-title" className="text-[15px] font-semibold text-fg">Booking confirmed</h3>
              <p className="text-[13px] text-fg-2 mt-1.5">
                {done.reused
                  ? `${done.customer} is already a customer. This visit was added to that profile.`
                  : `${done.customer} is booked for ${done.service}.`}
              </p>
              <p className="text-[12.5px] text-fg-muted mt-2">{done.when} · {done.staff}</p>
            </div>
            <div className="flex justify-end">
              <button
                type="button"
                className="btn-primary px-4 py-2 rounded-lg text-[13px] font-medium"
                onClick={() => setDone(null)}
              >
                Done
              </button>
            </div>
          </div>
        </div>
      )}
      {moving && <MoveDialog row={moving} onClose={() => setMoving(null)} onSaved={() => { setMoving(null); load() }} />}
    </div>
  )
}
