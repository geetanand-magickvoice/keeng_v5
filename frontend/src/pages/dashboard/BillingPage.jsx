import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { Plus, Printer, Search, X } from 'lucide-react'
import { get, patch, post } from '../../lib/api'
import useDeskPath from '../../hooks/useDeskPath'
import DataTable from '../../components/ui/DataTable'
import SearchSelect from '../../components/ui/SearchSelect'
import ServicePicker from '../../components/ui/ServicePicker'
import RowMenu from '../../components/ui/RowMenu'
import { SalonPicker, inr, useDeskSalon } from './useDeskSalon.jsx'

const empty = {
  customerId: '',
  customerName: '',
  customerPhone: '',
  discount: 0,
  payMethod: 'upi',
  payNow: true,
  staffUserId: '',
  splitUserId: '',
  splitPercent: '',
  redeemPoints: '',
  walletAmount: '',
  showWallet: false,
  packageSessions: '',
  showPackage: false,
}

const VISIT_NOTE = /^__visit:([0-9a-f-]{36})__(?:\n)?/i
const visitKey = notes => String(notes || '').match(VISIT_NOTE)?.[1] || null

/** Same visit grouping as Appointments — one bill row for multi-service visits. */
function groupVisitAppointments(list) {
  const sorted = [...(list || [])].sort((a, b) => new Date(a.startsAt) - new Date(b.startsAt))
  const used = new Set()
  const groups = []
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
    groups.push(parts.map(p => String(p.id)))
  }
  return groups
}

function mergeBillParts(parts) {
  const ordered = [...parts].sort((a, b) => String(a.number || '').localeCompare(String(b.number || '')))
  const primary = ordered[0]
  const lines = ordered.flatMap(p => p.lines || [])
  const status = ordered.every(p => p.status === primary.status)
    ? primary.status
    : (ordered.some(p => p.status === 'unpaid') ? 'unpaid' : primary.status)
  return {
    ...primary,
    ids: ordered.map(p => p.id),
    // One visit = one bill number in the list (same idea as appointments).
    number: primary.number,
    lines,
    subtotal: ordered.reduce((sum, p) => sum + Number(p.subtotal || 0), 0),
    discount: ordered.reduce((sum, p) => sum + Number(p.discount || 0), 0),
    gst: ordered.reduce((sum, p) => sum + Number(p.gst || 0), 0),
    total: ordered.reduce((sum, p) => sum + Number(p.total || 0), 0),
    status,
    _parts: ordered,
  }
}

function groupBillRows(invoices, appointments) {
  const visitGroups = groupVisitAppointments(appointments)
  const visitOfAppt = new Map()
  visitGroups.forEach((ids, index) => {
    const key = `v${index}`
    ids.forEach(id => visitOfAppt.set(id, key))
  })

  const used = new Set()
  const out = []
  for (const inv of invoices || []) {
    if (used.has(String(inv.id))) continue
    const vkey = inv.appointmentId ? visitOfAppt.get(String(inv.appointmentId)) : null
    const parts = [inv]
    used.add(String(inv.id))
    if (vkey) {
      for (const other of invoices || []) {
        if (used.has(String(other.id))) continue
        if (!other.appointmentId) continue
        if (visitOfAppt.get(String(other.appointmentId)) !== vkey) continue
        parts.push(other)
        used.add(String(other.id))
      }
    }
    out.push(mergeBillParts(parts))
  }
  return out
}

function walletSplit(bill) {
  const parts = bill?._parts?.length ? bill._parts : (bill ? [bill] : [])
  return parts.reduce((sum, part) => {
    const settlement = part?.settlement || {}
    return {
      actual: sum.actual + Number(settlement.realWallet || 0),
      bonus: sum.bonus + Number(settlement.bonus || 0),
    }
  }, { actual: 0, bonus: 0 })
}

function escapeHtml(value) {
  return String(value ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
}

/** Build receipt HTML, then print via a hidden iframe (no new tab). */
function printBillReceipt(bill, salon = {}) {
  if (!bill) return false
  const lines = bill.lines || []
  const rows = lines.map(line => {
    const qty = Number(line.qty || 1)
    const amount = Number(line.lineTotal ?? (line.price || line.amount || 0) * qty)
    return `<tr>
      <td>${escapeHtml(line.name)}${qty > 1 ? ` × ${qty}` : ''}</td>
      <td style="text-align:right">${escapeHtml(inr.format(amount))}</td>
    </tr>`
  }).join('')
  const status = bill.status || 'saved'
  const method = bill.payMethod ? ` · ${bill.payMethod}` : ''
  const split = walletSplit(bill)
  const when = new Date().toLocaleString('en-IN', {
    day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit',
  })
  const html = `<!DOCTYPE html>
<html><head><meta charset="utf-8"><title>${escapeHtml(bill.number || 'Bill')}</title>
<style>
  * { box-sizing: border-box; }
  body { font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; margin: 0; padding: 16px; color: #111; }
  .wrap { max-width: 320px; margin: 0 auto; }
  h1 { font-size: 16px; margin: 0 0 4px; text-align: center; }
  .meta { font-size: 11px; color: #444; text-align: center; margin: 0 0 12px; line-height: 1.4; }
  table { width: 100%; border-collapse: collapse; font-size: 12px; }
  td { padding: 4px 0; vertical-align: top; }
  .rule { border-top: 1px dashed #999; margin: 10px 0; }
  .total { font-size: 14px; font-weight: 700; }
  .foot { font-size: 11px; text-align: center; color: #555; margin-top: 14px; }
  @media print { body { padding: 0; } }
</style></head><body>
<div class="wrap">
  <h1>${escapeHtml(salon.name || 'Salon')}</h1>
  <p class="meta">
    ${salon.address ? `${escapeHtml(salon.address)}<br>` : ''}
    ${salon.phone ? `Ph ${escapeHtml(salon.phone)}<br>` : ''}
    GST invoice${bill.number ? ` · ${escapeHtml(bill.number)}` : ''}<br>
    ${escapeHtml(when)}
  </p>
  <p class="meta" style="text-align:left;margin-bottom:8px">
    Bill to: <strong>${escapeHtml(bill.customerName || 'Guest')}</strong>
    ${bill.customerPhone ? `<br>${escapeHtml(bill.customerPhone)}` : ''}
  </p>
  <div class="rule"></div>
  <table>
    <tbody>${rows || '<tr><td colspan="2">No items</td></tr>'}</tbody>
  </table>
  <div class="rule"></div>
  <table>
    <tr><td>Subtotal</td><td style="text-align:right">${escapeHtml(inr.format(Number(bill.subtotal || 0)))}</td></tr>
    ${Number(bill.discount || 0) > 0 ? `<tr><td>Discount</td><td style="text-align:right">−${escapeHtml(inr.format(Number(bill.discount)))}</td></tr>` : ''}
    <tr><td>CGST + SGST</td><td style="text-align:right">${escapeHtml(inr.format(Number(bill.gst || 0)))}</td></tr>
    <tr class="total"><td>Total</td><td style="text-align:right">${escapeHtml(inr.format(Number(bill.total || 0)))}</td></tr>
    ${split.bonus > 0 ? `<tr><td>Wallet bonus</td><td style="text-align:right">−${escapeHtml(inr.format(split.bonus))}</td></tr>` : ''}
    ${split.actual > 0 ? `<tr><td>Wallet actual amount</td><td style="text-align:right">−${escapeHtml(inr.format(split.actual))}</td></tr>` : ''}
  </table>
  <div class="rule"></div>
  <p class="meta" style="text-align:left">Status: ${escapeHtml(status)}${escapeHtml(method)}</p>
  <p class="foot">Thank you · Powered by Keeng</p>
</div>
</body></html>`

  let frame = document.getElementById('keeng-bill-print')
  if (!frame) {
    frame = document.createElement('iframe')
    frame.id = 'keeng-bill-print'
    frame.title = 'Print bill'
    frame.setAttribute('aria-hidden', 'true')
    Object.assign(frame.style, {
      position: 'fixed',
      right: '0',
      bottom: '0',
      width: '0',
      height: '0',
      border: '0',
      opacity: '0',
      pointerEvents: 'none',
    })
    document.body.appendChild(frame)
  }

  const doc = frame.contentDocument || frame.contentWindow?.document
  const win = frame.contentWindow
  if (!doc || !win) return false

  doc.open()
  doc.write(html)
  doc.close()

  const trigger = () => {
    try {
      win.focus()
      win.print()
    } catch { /* ignore */ }
  }
  // Wait a tick so the iframe finishes painting before the print dialog.
  if (typeof win.requestAnimationFrame === 'function') {
    win.requestAnimationFrame(() => setTimeout(trigger, 50))
  } else {
    setTimeout(trigger, 100)
  }
  return true
}

function priceBeforeGst(row) {
  const price = Number(row?.price) || 0
  const rate = Number(row?.gstRate) || 0
  if (!row?.gstIncluded || !rate) return price
  const tax = Math.round((price * rate) / (100 + rate) * 100) / 100
  return Math.round((price - tax) * 100) / 100
}

export default function BillingPage() {
  const desk = useDeskSalon()
  const deskTo = useDeskPath()
  const navigate = useNavigate()
  const [params] = useSearchParams()
  const billId = params.get('billId') || ''
  const appointmentId = params.get('appointmentId') || ''
  const openedAppointment = useRef('')

  const [tab, setTab] = useState(billId ? 'editor' : 'bills')
  const [services, setServices] = useState([])
  const [categories, setCategories] = useState([])
  const [products, setProducts] = useState([])
  const [customers, setCustomers] = useState([])
  const [invoices, setInvoices] = useState(null)
  const [cart, setCart] = useState([])
  const [form, setForm] = useState(empty)
  const [staff, setStaff] = useState([])
  const [visits, setVisits] = useState([])
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [saving, setSaving] = useState(false)
  const [query, setQuery] = useState('')
  const [viewing, setViewing] = useState(null)
  const [omittedServices, setOmittedServices] = useState([])
  const [filter, setFilter] = useState('all')
  const [savedConfirm, setSavedConfirm] = useState(null)
  const [payConfirm, setPayConfirm] = useState(null)
  const [heldPackages, setHeldPackages] = useState([])

  const load = useCallback(() => {
    if (!desk.salonId) return
    const q = `salonId=${desk.salonId}`
    Promise.all([
      get(`/services?${q}`).catch(() => []),
      get(`/service-categories?${q}`).catch(() => []),
      get(`/products?${q}`).catch(() => []),
      get(`/customers?${q}`).catch(() => []),
      get(`/invoices?${q}`).catch(err => { setError(err.message); return [] }),
      get(`/staff?${q}`).catch(() => []),
      get(`/appointments?${q}`).catch(() => []),
      get(`/customer-packages?${q}`).catch(() => []),
    ]).then(([svc, cats, prod, cust, bills, people, bookings, packs]) => {
      setServices((svc || []).filter(row => row.isActive))
      setCategories(cats || [])
      setProducts((prod || []).filter(row => row.isActive))
      setCustomers(cust || [])
      setInvoices(bills || [])
      setStaff(people || [])
      setVisits(bookings || [])
      setHeldPackages(packs || [])
      if (Array.isArray(bills)) setError('')
    })
  }, [desk.salonId])

  useEffect(load, [load])

  useEffect(() => {
    if (viewing || !form.customerId) return
    setCart(list => {
      let changed = false
      const next = list.map(item => {
        if (item.kind !== 'service' && item.kind !== 'home') return item
        const pinned = item.appointmentId
          ? visits.find(row => String(row.id) === String(item.appointmentId))
          : null
        if (item.appointmentId && pinned?.place !== 'home') return item
        const visit = pinned?.place === 'home' ? pinned : homeVisitFor(form.customerId, item.refId, form.staffUserId)
        if (!visit || billedAppointmentIds.has(String(visit.id))) return item
        const priced = Boolean(visit.homeChargeSet)
        const price = priced ? (Number(visit.homeCharge) || 0) : (item.appointmentId === visit.id && item.price !== '' ? item.price : '')
        if (
          item.kind === 'home'
          && item.appointmentId === visit.id
          && item.needsAmount === !priced
          && item.price === price
          && item.gstRate === 0
        ) return item
        changed = true
        return {
          ...item,
          kind: 'home',
          price,
          gstRate: 0,
          needsAmount: !priced,
          appointmentId: visit.id,
          when: visit.startsAt,
        }
      })
      return changed ? next : list
    })
  }, [visits, invoices, form.customerId, form.staffUserId, viewing])

  useEffect(() => {
    if (!billId || !invoices) return
    const found = invoices.find(row => String(row.id) === String(billId))
    if (!found) {
      setError('Bill not found')
      return
    }
    setViewing(found)
    setOmittedServices([])
    setTab('editor')
    setCart([])
    setForm({
      ...empty,
      customerId: found.customerId || '',
      customerName: found.customerName || '',
      payMethod: found.payMethod || 'upi',
      payNow: found.status !== 'paid',
    })
  }, [billId, invoices])

  useEffect(() => {
    if (!appointmentId) {
      openedAppointment.current = ''
      return
    }
    if (billId || !visits.length || invoices === null) return
    if (openedAppointment.current === appointmentId) return
    const visit = visits.find(row => String(row.id) === String(appointmentId))
    if (!visit) return
    const key = visitKey(visit.notes)
    const parts = key
      ? visits.filter(row => visitKey(row.notes) === key && String(row.customerId) === String(visit.customerId))
      : [visit]
    const ids = new Set(parts.map(row => String(row.id)))
    const existing = (invoices || []).find(row => ids.has(String(row.appointmentId)))
    openedAppointment.current = appointmentId
    if (existing) {
      navigate(`${deskTo('/billing')}?billId=${existing.id}`, { replace: true })
      return
    }
    const whenOf = row => new Date(row.startsAt).toLocaleString('en-IN', { day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit' })
    setViewing(null)
    setOmittedServices([])
    setTab('editor')
    setCart(parts.map(row => {
      const service = services.find(item => String(item.id) === String(row.serviceId))
      const name = row.serviceName || service?.name || 'Service'
      if (row.place === 'home') {
        const priced = Boolean(row.homeChargeSet)
        return {
          kind: 'home',
          refId: row.serviceId,
          name: `${name} · ${whenOf(row)}`,
          price: priced ? (Number(row.homeCharge) || 0) : '',
          gstRate: 0,
          qty: 1,
          needsAmount: !priced,
          appointmentId: row.id,
          when: row.startsAt,
        }
      }
      return {
        kind: 'service',
        refId: row.serviceId,
        name,
        price: service?.gstIncluded ? priceBeforeGst(service) : (service?.price ?? row.price ?? 0),
        gstRate: service?.gstRate ?? 0,
        qty: 1,
        appointmentId: row.id,
      }
    }))
    setForm({
      ...empty,
      customerId: visit.customerId || '',
      customerName: visit.customerName || '',
      staffUserId: visit.staffUserId || '',
      payNow: true,
    })
    setError('')
    setNotice('')
  }, [appointmentId, billId, visits, invoices, services, deskTo, navigate])

  useEffect(() => {
    if (!viewing) return
    const visit = viewing.appointmentId
      ? visits.find(row => String(row.id) === String(viewing.appointmentId))
      : null
    const lineStaff = (viewing.lines || []).find(line => line.staffName)?.staffName
    const byName = lineStaff
      ? staff.find(person => person.fullName === lineStaff)
      : null
    const assigned = visit?.staffUserId || byName?.userId || ''
    if (!assigned) return
    setForm(f => (f.staffUserId ? f : { ...f, staffUserId: assigned }))
  }, [viewing, visits, staff])

  const billedAppointmentIds = useMemo(() => {
    const ids = new Set()
    for (const invoice of invoices || []) {
      if (invoice.appointmentId) ids.add(String(invoice.appointmentId))
      for (const part of invoice._parts || []) {
        if (part.appointmentId) ids.add(String(part.appointmentId))
      }
    }
    return ids
  }, [invoices])

  const homeVisitFor = (customerId, serviceId, staffUserId) => {
    if (!customerId || !serviceId) return null
    const matches = visits.filter(item => (
      String(item.customerId) === String(customerId)
      && String(item.serviceId) === String(serviceId)
      && item.place === 'home'
      && !['cancelled', 'no_show', 'billed'].includes(item.status)
      && !billedAppointmentIds.has(String(item.id))
    ))
    if (!matches.length) return null
    const pool = staffUserId
      ? matches.filter(item => String(item.staffUserId) === String(staffUserId))
      : matches
    const list = pool.length ? pool : matches
    return [...list].sort((a, b) => new Date(a.startsAt) - new Date(b.startsAt))[0]
  }

  const add = (kind, row, visit) => {
    const home = kind === 'service'
      ? (visit?.place === 'home' && !billedAppointmentIds.has(String(visit.id)) && !['cancelled', 'no_show', 'billed'].includes(visit.status)
        ? visit
        : homeVisitFor(form.customerId, row.id, form.staffUserId))
      : null
    const priced = Boolean(home?.homeChargeSet)
    const when = home?.startsAt
      ? new Date(home.startsAt).toLocaleString('en-IN', { day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit' })
      : ''
    const item = home
      ? {
          kind: 'home',
          refId: row.id,
          name: when ? `${row.name} · ${when}` : row.name,
          price: priced ? (Number(home.homeCharge) || 0) : '',
          gstRate: 0,
          qty: 1,
          needsAmount: !priced,
          appointmentId: home.id,
          when: home.startsAt,
        }
      : { kind, refId: row.id, name: row.name, price: row.gstIncluded ? priceBeforeGst(row) : row.price, gstRate: row.gstRate, qty: 1 }
    setCart(list => {
      const found = list.find(entry => entry.kind === item.kind && String(entry.refId) === String(row.id))
      if (found) return list
      return [...list, item]
    })
  }

  const toggleService = id => {
    const row = services.find(item => String(item.id) === String(id))
    if (!row) return
    const inCart = cart.some(item => (item.kind === 'service' || item.kind === 'home') && String(item.refId) === String(id))
    if (inCart) {
      setCart(list => list.filter(item => !((item.kind === 'service' || item.kind === 'home') && String(item.refId) === String(id))))
      return
    }
    const onBill = (viewing?.lines || []).some(line => line.kind === 'service' && line.name === row.name)
    if (onBill) {
      setOmittedServices(list => (
        list.includes(row.name)
          ? list.filter(name => name !== row.name)
          : [...list, row.name]
      ))
      return
    }
    add('service', row)
  }

  const chargeMissing = cart.some(item => item.needsAmount && item.price === '')
  const subtotal = cart.reduce((sum, item) => sum + (Number(item.price) || 0) * item.qty, 0)
  const discount = Math.round(subtotal * Number(form.discount || 0) / 100)
  const taxable = subtotal - discount
  const gst = subtotal === 0 ? 0 : Math.round(cart.reduce((sum, item) => {
    const share = (item.price * item.qty) / subtotal * taxable
    return sum + share * item.gstRate / 100
  }, 0))
  const total = taxable + gst
  const picked = customers.find(row => row.id === form.customerId)
  const customerLabel = viewing?.customerName || picked?.fullName || form.customerName.trim() || 'Guest'
  const customerId = form.customerId || viewing?.customerId || ''
  const customerPacks = useMemo(() => {
    if (!customerId) return []
    const now = Date.now()
    return heldPackages.filter(row => (
      String(row.customerId) === String(customerId)
      && row.status === 'active'
      && new Date(row.expiresAt).getTime() > now
      && Number(row.sessionsUsed || 0) < Number(row.sessionsTotal || 0)
    ))
  }, [heldPackages, customerId])
  const realWallet = picked && picked.realWallet != null ? Number(picked.realWallet) : Number(picked?.walletBalance || 0)
  const bonusWallet = Number(picked?.bonusWallet || 0)
  const walletBalance = realWallet
  const loyaltyPoints = Number(picked?.loyaltyPoints || 0)
  const memberPercent = Number(picked?.membershipDiscountPercent || 0)
  const sessionsLeft = customerPacks.reduce(
    (sum, pack) => sum + Math.max(0, Number(pack.sessionsTotal || 0) - Number(pack.sessionsUsed || 0)),
    0,
  )

  const savedLines = (viewing?.lines || []).filter(line => (
    line.kind !== 'service' || !omittedServices.includes(line.name)
  ))
  const omittedGst = (viewing?.lines || [])
    .filter(line => line.kind === 'service' && omittedServices.includes(line.name))
    .reduce((sum, line) => sum + (Number(line.lineTotal) || 0) * (Number(line.gstRate) || 0) / (100 + (Number(line.gstRate) || 0)), 0)
  const omittedAmount = (viewing?.lines || [])
    .filter(line => line.kind === 'service' && omittedServices.includes(line.name))
    .reduce((sum, line) => sum + (Number(line.lineTotal) || 0), 0)

  const billLines = viewing
    ? [
        ...savedLines.map((line, i) => ({
          id: `saved-${i}-${line.name}`,
          name: line.name,
          kind: line.kind,
          qty: line.qty,
          amount: line.lineTotal,
        })),
        ...cart.map((item, i) => ({
          id: `cart-${item.kind}-${item.refId}-${i}`,
          name: item.name,
          kind: item.kind,
          qty: item.qty,
          amount: item.price === '' ? 0 : (Number(item.price) || 0) * item.qty,
          pending: item.price === '',
          gstRate: item.gstRate,
          onRemove: () => setCart(list => list.filter(row => !(row.kind === item.kind && row.refId === item.refId))),
        })),
      ]
    : cart.map((item, i) => ({
        id: `${item.kind}-${item.refId}-${i}`,
        name: item.name,
        kind: item.kind,
        qty: item.qty,
        amount: item.price === '' ? 0 : (Number(item.price) || 0) * item.qty,
        pending: item.price === '',
        gstRate: item.gstRate,
        onRemove: () => setCart(list => list.filter(row => !(row.kind === item.kind && row.refId === item.refId))),
      }))

  const displayGst = viewing && !cart.length
    ? Math.max(0, Number(viewing.gst || 0) - omittedGst)
    : (viewing ? Math.max(0, Number(viewing.gst || 0) - omittedGst) + gst : gst)
  const displayTotal = viewing && !cart.length
    ? Math.max(0, Number(viewing.total || 0) - omittedAmount)
    : (viewing ? Math.max(0, Number(viewing.total || 0) - omittedAmount) + total : total)
  const serviceUnits = useMemo(() => {
    const units = []
    for (const line of billLines.filter(row => !row.kind || row.kind === 'service')) {
      const qty = Math.max(1, Number(line.qty || 1))
      const gross = line.gstRate == null
        ? Number(line.amount || 0)
        : Number(line.amount || 0) * (1 + Number(line.gstRate) / 100)
      const each = gross / qty
      for (let i = 0; i < qty; i += 1) units.push(each)
    }
    // Match backend: cover highest-value services first.
    return units.filter(v => v > 0).sort((a, b) => b - a)
  }, [billLines])
  const packageUse = Math.min(
    Math.max(0, Number(form.packageSessions || 0)),
    sessionsLeft,
    serviceUnits.length,
  )
  const packageOff = serviceUnits.slice(0, packageUse).reduce((sum, v) => sum + v, 0)
  const serviceGross = billLines.filter(line => line.kind === 'service').reduce((sum, line) => {
    const base = Number(line.amount || 0)
    return sum + (line.gstRate == null ? base : base * (1 + Number(line.gstRate) / 100))
  }, 0)
  const memberBase = Math.max(0, Math.min(serviceGross, displayTotal) - packageOff)
  const memberOff = Math.round(memberBase * memberPercent) / 100
  const afterMember = Math.max(0, displayTotal - packageOff - memberOff)
  const bonusUse = Math.min(bonusWallet, afterMember)
  const pointValue = 1
  const pointsAsked = Math.max(0, Number(form.redeemPoints || 0))
  const pointsUse = Math.min(pointsAsked, loyaltyPoints, Math.floor(Math.max(0, afterMember - bonusUse) / pointValue))
  const afterPoints = Math.max(0, afterMember - bonusUse - pointsUse * pointValue)
  const walletUse = Math.min(
    Math.max(0, Number(form.walletAmount || 0)),
    walletBalance,
    afterPoints,
  )
  const amountDue = Math.max(0, afterPoints - walletUse)

  const customerSuggestions = useMemo(() => {
    const text = query.trim().toLowerCase()
    if (text.length < 1) return null
    const digits = query.trim().replace(/\D/g, '')
    return customers.filter(row =>
      (row.fullName || '').toLowerCase().includes(text)
      || (digits.length >= 2 && (row.phone || '').includes(digits))
      || (row.email || '').toLowerCase().includes(text)
    ).slice(0, 8)
  }, [customers, query])

  const chooseCustomer = (row) => {
    const open = visits
      .filter(item => (
        item.customerId === row.id
        && !['cancelled', 'no_show', 'billed'].includes(item.status)
        && !billedAppointmentIds.has(String(item.id))
      ))
      .sort((a, b) => new Date(a.startsAt) - new Date(b.startsAt))
    const visit = open.find(item => item.place === 'home') || open[0]
    const service = visit && services.find(item => item.id === visit.serviceId)
    setForm(current => ({
      ...current,
      customerId: row.id,
      customerName: row.fullName || '',
      customerPhone: row.phone || '',
      staffUserId: visit?.staffUserId || current.staffUserId,
    }))
    if (service && !viewing) add('service', service, visit)
    setQuery('')
  }

  const openCreate = () => {
    setTab('editor')
    setViewing(null)
    setOmittedServices([])
    setCart([])
    setForm(empty)
    setError('')
    setNotice('')
    navigate(deskTo('/billing'), { replace: true })
  }

  const closeEditor = () => {
    setTab('bills')
    setViewing(null)
    setOmittedServices([])
    setCart([])
    setForm(empty)
    navigate(deskTo('/billing'), { replace: true })
  }

  const currentSalon = desk.salons.find(s => String(s.id) === String(desk.salonId)) || desk.salons[0] || {}

  const printBill = (bill) => {
    const ok = printBillReceipt(bill, currentSalon)
    if (!ok) setError('Could not open the print dialog. Try Print again.')
    return ok
  }

  const finishSaved = (bill, extra = {}) => {
    const shouldPrint = Boolean(extra.print)
    const { print: _print, ...rest } = extra
    setSavedConfirm({
      number: bill.number,
      customer: bill.customerName,
      total: bill.total,
      status: bill.status,
      bill,
      ...rest,
    })
    setTab('bills')
    setViewing(null)
    setOmittedServices([])
    setCart([])
    setForm(empty)
    setQuery('')
    navigate(deskTo('/billing'), { replace: true })
    load()
    if (shouldPrint) printBill(bill)
  }

  const openBill = (row) => {
    // Multi-service visit bills open as one combined view (same as appointments).
    if (row._parts?.length > 1) {
      setViewing(mergeBillParts(row._parts))
      setOmittedServices([])
      setTab('editor')
      setCart([])
      setForm({
        ...empty,
        customerId: row.customerId || '',
        customerName: row.customerName || '',
        payMethod: row.payMethod || 'upi',
        payNow: row.status !== 'paid',
      })
      navigate(deskTo('/billing'), { replace: true })
      return
    }
    navigate(`${deskTo('/billing')}?billId=${row.id}`)
  }

  const checkout = async () => {
    if (viewing) {
      if (cart.some(item => item.kind === 'service' || item.kind === 'home') && !form.staffUserId) {
        setError('Choose who did the service. Their commission is counted from that.')
        return
      }
      const needsPay = viewing.status !== 'paid'
        || (viewing._parts || []).some(part => part.status !== 'paid')
      // Paid bill, nothing new — just print.
      if (!cart.length && !needsPay) {
        finishSaved(viewing, { print: true })
        return
      }
      if (needsPay && !form.payMethod) {
        setError('Choose how this bill is paid')
        return
      }
      if (needsPay && packagePayload() > sessionsLeft) {
        setError(`Only ${sessionsLeft} prepaid visit${sessionsLeft === 1 ? '' : 's'} left`)
        return
      }
      if (needsPay && walletPayload() > walletBalance) {
        setError(`Wallet only has ${inr.format(walletBalance)}`)
        return
      }
      if (needsPay && amountDue > 0 && !['upi', 'cash', 'card'].includes(form.payMethod)) {
        setError('Choose UPI, cash, or card for the remaining amount')
        return
      }
      setSaving(true)
      setError('')
      try {
        let bill = viewing
        if (cart.length) {
          bill = await post(`/invoices/${viewing.id}/lines`, {
            staffUserId: form.staffUserId || null,
            lines: cart.map(item => ({ kind: item.kind, refId: item.refId, qty: item.qty })),
          })
        }
        if (needsPay) {
          const ids = viewing.ids || [viewing.id]
          let last = bill
          const walletAmount = walletPayload()
          const packageSessions = packagePayload()
          const method = amountDue <= 0
            ? (packageSessions > 0 ? 'package' : (walletAmount > 0 ? 'wallet' : form.payMethod))
            : form.payMethod
          for (const id of ids) {
            const target = (viewing._parts || [viewing]).find(p => String(p.id) === String(id)) || viewing
            if (target.status === 'paid') continue
            const body = { payMethod: method }
            // Apply membership only on the primary bill part.
            if (String(id) === String(viewing.id)) {
              if (walletAmount > 0) body.walletAmount = walletAmount
              if (bonusWallet > 0) body.bonusAmount = bonusUse
              if (pointsUse > 0) body.redeemPoints = pointsUse
              if (packageSessions > 0) body.packageSessions = packageSessions
            }
            last = await post(`/invoices/${id}/pay`, body)
          }
          const printed = {
            ...(last || bill),
            number: viewing.number || last?.number,
            customerName: viewing.customerName || last?.customerName,
            customerPhone: viewing.customerPhone || last?.customerPhone,
            lines: bill.lines || viewing.lines || last?.lines,
            subtotal: viewing.subtotal ?? bill.subtotal ?? last?.subtotal,
            discount: last?.discount ?? viewing.discount ?? bill.discount,
            gst: viewing.gst ?? bill.gst ?? last?.gst,
            total: last?.total ?? amountDue,
            status: 'paid',
            payMethod: method,
          }
          finishSaved(printed, { print: true, paid: true, added: Boolean(cart.length) })
        } else {
          finishSaved(bill, { added: true, print: true })
        }
      } catch (err) {
        setError(err.message)
      } finally {
        setSaving(false)
      }
      return
    }

    if (!cart.length) return
    if (cart.some(item => item.needsAmount && item.price === '')) {
      setError('Enter the home charge for this visit')
      return
    }
    if (cart.some(item => item.kind === 'service' || item.kind === 'home') && !form.staffUserId) {
      setError('Choose who did the service. Their commission is counted from that.')
      return
    }
    const homeAppointmentId = cart.find(item => item.appointmentId)?.appointmentId
    const existingHomeBill = homeAppointmentId
      ? (invoices || []).find(row => String(row.appointmentId) === String(homeAppointmentId))
      : null
    if (existingHomeBill && cart.every(item => item.kind !== 'product')) {
      if (!form.payNow || existingHomeBill.status === 'paid') {
        openBill(existingHomeBill)
        return
      }
      setSaving(true)
      setError('')
      try {
        const paid = await post(`/invoices/${existingHomeBill.id}/pay`, {
          payMethod: amountDue <= 0 ? (walletPayload() > 0 ? 'wallet' : form.payMethod) : form.payMethod,
          ...(walletPayload() > 0 ? { walletAmount: walletPayload() } : {}),
          ...(bonusWallet > 0 ? { bonusAmount: bonusUse } : {}),
          ...(pointsUse > 0 ? { redeemPoints: pointsUse } : {}),
          ...(packagePayload() > 0 ? { packageSessions: packagePayload() } : {}),
        })
        finishSaved(paid, { print: true, paid: true })
      } catch (err) {
        setError(err.message)
      } finally {
        setSaving(false)
      }
      return
    }
    setSaving(true)
    setError('')
    setNotice('')
    try {
      const split = Number(form.splitPercent)
      const body = {
        salonId: desk.salonId,
        discountPercent: Number(form.discount || 0),
        payNow: form.payNow,
        lines: cart.map(item => {
          const line = { kind: item.kind === 'home' ? 'service' : item.kind, refId: item.refId, qty: item.qty }
          if (item.kind === 'service' && form.splitUserId && split > 0 && split < 100 && form.staffUserId) {
            line.shares = [
              { staffUserId: form.staffUserId, percent: 100 - split },
              { staffUserId: form.splitUserId, percent: split },
            ]
          }
          return line
        }),
      }
      if (form.payNow) {
        const walletAmount = walletPayload()
        const packageSessions = packagePayload()
        body.payMethod = amountDue <= 0
          ? (packageSessions > 0 ? 'package' : (walletAmount > 0 ? 'wallet' : form.payMethod))
          : form.payMethod
        const points = Number(form.redeemPoints || 0)
        if (points > 0) body.redeemPoints = pointsUse || points
        if (bonusWallet > 0) body.bonusAmount = bonusUse
        if (walletAmount > 0) body.walletAmount = walletAmount
        if (packageSessions > 0) body.packageSessions = packageSessions
      }
      if (form.staffUserId) body.staffUserId = form.staffUserId
      if (homeAppointmentId) body.appointmentId = homeAppointmentId
      for (const item of cart.filter(row => row.needsAmount && row.appointmentId)) {
        await patch(`/appointments/${item.appointmentId}`, { homeCharge: Number(item.price) })
      }
      const typedName = form.customerName.trim()
      const known = !form.customerId ? customers.find(row => row.phone && row.phone === form.customerPhone) : null
      if (form.customerId) body.customerId = form.customerId
      else if (known) body.customerId = known.id
      else {
        if (!typedName) { setError('Enter the customer name'); setSaving(false); return }
        if (!/^\d{10}$/.test(form.customerPhone)) { setError('Enter a 10-digit phone number'); setSaving(false); return }
        body.customerName = typedName
        body.customerPhone = form.customerPhone
      }
      const saved = await post('/invoices', body)
      const reused = !form.customerId && saved.customerName && typedName && saved.customerName.toLowerCase() !== typedName.toLowerCase()
      if (reused) {
        setNotice(`${saved.customerName} is already a customer. This bill was added to that profile.`)
      } else setNotice('')
      finishSaved(saved, { reused, print: Boolean(form.payNow), paid: Boolean(form.payNow) })
    } catch (err) {
      if (err.code === 'already_billed' && homeAppointmentId) {
        const fresh = await get(`/invoices?salonId=${desk.salonId}`).catch(() => [])
        const found = (fresh || []).find(row => String(row.appointmentId) === String(homeAppointmentId))
        if (found) {
          openBill(found)
          return
        }
      }
      setError(err.message)
    } finally {
      setSaving(false)
    }
  }

  const payLabel = (method) => (
    method === 'upi' ? 'UPI'
      : method === 'card' ? 'card'
        : method === 'wallet' ? 'wallet'
          : method === 'package' ? 'package'
            : 'cash'
  )

  const payMethodOptions = [
    ['upi', 'UPI'],
    ['cash', 'Cash'],
    ['card', 'Card'],
  ]

  const walletPayload = () => {
    const amount = Math.min(
      Math.max(0, Number(form.walletAmount || 0)),
      walletBalance,
      Math.max(0, displayTotal - packageOff),
    )
    return amount > 0 ? amount : 0
  }

  const packagePayload = () => {
    const sessions = Math.min(
      Math.max(0, Number(form.packageSessions || 0)),
      sessionsLeft,
      serviceUnits.length,
    )
    return sessions > 0 ? sessions : 0
  }

  const askPay = (row, payMethod) => {
    const methodLabel = payLabel(payMethod)
    setPayConfirm({
      row,
      payMethod,
      title: `Collect ${methodLabel} payment?`,
      body: `Mark ${row.number || 'this bill'} for ${row.customerName || 'this guest'} as paid by ${methodLabel}?`,
      amount: row.total,
      ok: `Pay ${methodLabel}`,
    })
  }

  const changePayment = async (row, payMethod) => {
    setError('')
    try {
      const ids = row.ids || [row.id]
      for (const id of ids) {
        await patch(`/invoices/${id}/payment`, { payMethod })
      }
      setNotice(`${row.number || 'Bill'} is now recorded as ${payLabel(payMethod)}. The amount is unchanged.`)
      if (viewing && ids.some(id => String(id) === String(viewing.id))) {
        setViewing(current => current ? { ...current, payMethod, status: 'paid' } : current)
      }
      load()
    } catch (err) {
      setError(err.message)
    }
  }

  const collect = async (row, payMethod) => {
    setError('')
    const ids = row.ids || [row.id]
    try {
      let last = null
      let paidTotal = 0
      for (const id of ids) {
        const target = (row._parts || [row]).find(p => String(p.id) === String(id)) || row
        if (target.status === 'paid') continue
        last = await post(`/invoices/${id}/pay`, { payMethod })
        paidTotal += Number(target.total || last?.total || 0)
      }
      const amount = paidTotal || Number(row.total || last?.total || 0)
      const methodLabel = payLabel(payMethod)
      const printed = {
        ...(last || row),
        number: row.number || last?.number,
        customerName: row.customerName || last?.customerName,
        customerPhone: row.customerPhone || last?.customerPhone,
        lines: row.lines || last?.lines,
        subtotal: row.subtotal ?? last?.subtotal,
        discount: row.discount ?? last?.discount,
        gst: row.gst ?? last?.gst,
        total: amount,
        status: 'paid',
        payMethod,
      }
      setSavedConfirm({
        number: printed.number,
        customer: printed.customerName,
        total: amount,
        status: `paid · ${methodLabel}`,
        paid: true,
        bill: printed,
      })
      setViewing(null)
      setTab('bills')
      navigate(deskTo('/billing'), { replace: true })
      load()
      printBill(printed)
    } catch (err) {
      setError(err.message)
    }
  }

  const shareWhatsApp = (bill) => {
    const lines = (bill?.lines || cart).map(line =>
      `${line.name}${line.qty > 1 ? ` × ${line.qty}` : ''} — ${inr.format(line.lineTotal ?? line.price * (line.qty || 1))}`
    ).join('\n')
    const name = bill?.customerName || customerLabel
    const amount = bill ? bill.total : displayTotal
    const tax = bill ? bill.gst : displayGst
    const split = walletSplit(bill)
    const walletLines = [
      split.bonus > 0 ? `Wallet bonus ${inr.format(split.bonus)}` : '',
      split.actual > 0 ? `Wallet actual amount ${inr.format(split.actual)}` : '',
    ].filter(Boolean).join('\n')
    const text = encodeURIComponent(
      `GST invoice for ${name}\n${lines}\nGST ₹${tax.toLocaleString('en-IN')}\nTotal ${inr.format(amount)}${walletLines ? `\n${walletLines}` : ''}`
    )
    window.open(`https://wa.me/?text=${text}`, '_blank', 'noopener,noreferrer')
  }

  const filtered = useMemo(
    () => groupBillRows(
      (invoices || []).filter(row => filter === 'all' || row.status === filter),
      visits,
    ),
    [invoices, visits, filter],
  )

  const billCard = (opts) => {
    const {
      title,
      lines,
      tax,
      taxLabel = 'CGST + SGST',
      amount,
      due = amount,
      walletOff = 0,
      bonusOff = 0,
      membershipOff = null,
      payMethods = null,
      walletPanel = null,
      footer,
      bill,
    } = opts
    const packageCut = Number(membershipOff?.package || 0)
    const walletCut = Number(membershipOff?.wallet || 0)
    const bonusCut = Number(bonusOff || 0)
    const anyCut = packageCut > 0 || walletCut > 0 || bonusCut > 0 || walletOff > 0
    return (
      <div className="glass-card rounded-2xl p-5 space-y-3.5">
        <div className="flex items-start justify-between gap-2">
          <div className="min-w-0">
            <p className="text-[15px] font-semibold text-fg">{title}</p>
            {bill?.number && <p className="text-[12px] text-fg-muted mt-0.5">{bill.number} · {bill.status}</p>}
          </div>
        </div>
        <DataTable
          compact
          rows={[
            ...lines.map((line, i) => ({ ...line, id: line.id || `${line.name}-${i}` })),
            ...(Number(tax) > 0 ? [{ id: '__gst__', name: taxLabel, amount: tax, muted: true }] : []),
          ]}
          keyField="id"
          empty="Add a service or product."
          columns={[
            {
              key: 'name',
              label: 'Item',
              render: row => (
                <div className="flex items-center justify-between gap-2 min-w-0">
                  <span className={`truncate ${row.muted ? 'text-fg-muted' : ''}`}>
                    {row.name}{row.qty > 1 ? ` × ${row.qty}` : ''}
                  </span>
                  {row.onRemove && (
                    <button type="button" className="text-[11px] text-fg-muted flex-shrink-0" onClick={row.onRemove}>Remove</button>
                  )}
                </div>
              ),
            },
            {
              key: 'amount',
              label: 'Amount',
              align: 'right',
              width: '30%',
              render: row => (
                <span className={`tabular-nums whitespace-nowrap ${row.muted || row.pending ? 'text-fg-muted' : ''}`}>
                  {row.pending ? 'Enter amount' : inr.format(Number(row.amount) || 0)}
                </span>
              ),
            },
          ]}
        />
        <div className="space-y-1 px-0.5">
          <div className="flex justify-between gap-3 items-baseline">
            <span className="text-[14px] font-semibold text-fg">Total</span>
            <span className="text-[22px] font-bold text-fg tracking-tight tabular-nums">{inr.format(amount)}</span>
          </div>
          {anyCut && (
            <>
              {packageCut > 0 && (
                <div className="flex justify-between gap-3 text-[13px]">
                  <span className="text-fg-muted">Prepaid visits used</span>
                  <span className="tabular-nums" style={{ color: 'var(--success)' }}>−{inr.format(packageCut)}</span>
                </div>
              )}
              {bonusCut > 0 && (
                <div className="flex justify-between gap-3 text-[13px]">
                  <span className="text-fg-muted">Wallet bonus</span>
                  <span className="tabular-nums" style={{ color: 'var(--success)' }}>−{inr.format(bonusCut)}</span>
                </div>
              )}
              {walletCut > 0 && (
                <div className="flex justify-between gap-3 text-[13px]">
                  <span className="text-fg-muted">Wallet actual amount</span>
                  <span className="tabular-nums" style={{ color: 'var(--success)' }}>−{inr.format(walletCut)}</span>
                </div>
              )}
              {!membershipOff && walletOff > 0 && (
                <div className="flex justify-between gap-3 text-[13px]">
                  <span className="text-fg-muted">Membership used</span>
                  <span className="tabular-nums" style={{ color: 'var(--success)' }}>−{inr.format(walletOff)}</span>
                </div>
              )}
              <div className="flex justify-between gap-3 items-baseline">
                <span className="text-[14px] font-semibold text-fg">To collect</span>
                <span className="text-[18px] font-bold text-fg tracking-tight tabular-nums">{inr.format(due)}</span>
              </div>
            </>
          )}
        </div>
        {walletPanel}
        {payMethods && (
          <div className={`grid gap-2 ${((payMethods.options || payMethodOptions).length > 4) ? 'grid-cols-3' : 'grid-cols-2 sm:grid-cols-3'}`}>
            {(payMethods.options || payMethodOptions).map(([value, label]) => (
              <button
                type="button"
                key={value}
                onClick={() => payMethods.onSelect(value)}
                className="px-2 py-2 rounded-xl text-sm font-medium"
                style={payMethods.active === value
                  ? { background: 'var(--brand)', color: '#fff' }
                  : { background: 'var(--surface)', color: 'var(--text-secondary)', border: '1px solid var(--border)' }}
              >
                {label}
              </button>
            ))}
          </div>
        )}
        {footer}
        <button
          type="button"
          onClick={() => shareWhatsApp(bill)}
          className="w-full rounded-xl py-2.5 text-[13px] font-semibold text-center transition-opacity hover:opacity-90"
          style={{ background: 'var(--text-primary)', color: 'var(--invert-text, #fff)' }}
        >
          GST invoice on WhatsApp
        </button>
      </div>
    )
  }

  const editor = (
    <div className="grid lg:grid-cols-2 gap-5">
      <div className="space-y-4">
        {(picked || customerId) && (walletBalance > 0 || loyaltyPoints > 0 || customerPacks.length > 0) && (
          <div className="rounded-xl px-4 py-3 space-y-1.5" style={{ background: 'var(--brand-soft)', border: '1px solid var(--border-brand)' }}>
            <p className="text-[12px] font-semibold text-fg">
              {picked?.fullName || form.customerName || 'Customer'} · membership
            </p>
            <div className="flex flex-wrap gap-x-3 gap-y-1 text-[12.5px] text-fg-2">
              {walletBalance > 0 && <span>Wallet {inr.format(walletBalance)}</span>}
              {loyaltyPoints > 0 && <span>{loyaltyPoints} loyalty points</span>}
              {customerPacks.map(pack => (
                <span key={pack.id}>
                  {pack.packageName}: {Math.max(0, pack.sessionsTotal - pack.sessionsUsed)} prepaid visits left
                </span>
              ))}
            </div>
          </div>
        )}

        <section className="rounded-xl p-4 sm:p-5 space-y-3.5" style={{ background: 'var(--bg-2)', border: '1px solid var(--border)' }}>
          <p className="text-[13px] font-semibold text-fg">Services</p>
          <ServicePicker
            services={services.map(service => {
              const visit = homeVisitFor(form.customerId || viewing?.customerId, service.id, form.staffUserId)
              if (!visit) return service
              if (!visit.homeChargeSet) return { ...service, priceLabel: 'Enter amount' }
              return { ...service, price: Number(visit.homeCharge) || 0, gstRate: 0 }
            })}
            categories={categories}
            selectedIds={[
              ...cart.filter(item => item.kind === 'service' || item.kind === 'home').map(item => item.refId),
              ...services
                .filter(svc => (
                  (viewing?.lines || []).some(line => (line.kind === 'service' || line.kind === 'home') && line.name === svc.name)
                  && !omittedServices.includes(svc.name)
                ))
                .map(svc => svc.id),
            ]}
            onChange={toggleService}
            emptyHint="No active services."
          />
          {cart.filter(item => item.needsAmount).map(item => (
            <label key={item.appointmentId} className="block text-[12px] text-fg-muted">
              Home charge for {item.name}
              <input
                type="number"
                min="0"
                className="input-field text-sm mt-1"
                placeholder="Enter the amount for this visit"
                value={item.price}
                onChange={e => setCart(list => list.map(row => (
                  row.appointmentId === item.appointmentId ? { ...row, price: e.target.value } : row
                )))}
              />
            </label>
          ))}
          <SearchSelect
            value={form.staffUserId}
            placeholder="Who did this service"
            onChange={staffUserId => setForm(f => ({ ...f, staffUserId }))}
            options={staff.map(person => ({ value: person.userId, label: person.fullName }))}
          />
        </section>

        <section className="rounded-xl p-4 sm:p-5 space-y-3.5" style={{ background: 'var(--bg-2)', border: '1px solid var(--border)' }}>
          <div>
            <p className="text-[13px] font-semibold text-fg">Add items</p>
            <p className="text-[12px] text-fg-muted mt-0.5">Products and discount</p>
          </div>

          {!viewing && (
            <div className="space-y-2.5">
              <p className="text-[12px] font-medium text-fg-2">Customer</p>
              {picked || form.customerId ? (
                <div className="flex items-center justify-between gap-2 rounded-xl px-3 py-2.5" style={{ background: 'var(--surface)', border: '1px solid var(--border)' }}>
                  <p className="text-[13px] text-fg min-w-0">
                    <span className="font-medium">{picked?.fullName || form.customerName || 'Customer'}</span>
                    <span className="block text-[12px] text-fg-muted">
                      {picked?.phone || form.customerPhone || 'No phone'}
                      {loyaltyPoints > 0 ? ` · ${loyaltyPoints} points` : ''}
                      {walletBalance > 0 ? ` · wallet ${inr.format(walletBalance)}` : ''}
                      {customerPacks[0]
                        ? ` · ${customerPacks[0].packageName} (${Math.max(0, customerPacks[0].sessionsTotal - customerPacks[0].sessionsUsed)} visits left)`
                        : ''}
                    </span>
                  </p>
                  <button
                    type="button"
                    className="text-[12px] font-medium flex-shrink-0"
                    style={{ color: 'var(--danger)' }}
                    onClick={() => {
                      setForm(f => ({ ...f, customerId: '', customerName: '', customerPhone: '' }))
                      setQuery('')
                    }}
                  >
                    Change
                  </button>
                </div>
              ) : (
                <>
                  <div className="relative">
                    <div className="flex gap-2">
                      <div className="relative flex-1">
                        <Search size={14} className="absolute left-3 top-1/2 -translate-y-1/2 text-fg-muted pointer-events-none" />
                        <input
                          className="input-field text-sm w-full pl-9"
                          placeholder="Search by name, phone, or email"
                          value={query}
                          onChange={e => setQuery(e.target.value)}
                          autoComplete="off"
                        />
                      </div>
                    </div>
                    {customerSuggestions && customerSuggestions.length > 0 && (
                      <div
                        className="absolute z-20 left-0 right-0 mt-1.5 rounded-xl overflow-hidden max-h-52 overflow-y-auto shadow-lg"
                        style={{ background: 'var(--card-bg)', border: '1px solid var(--border)' }}
                      >
                        {customerSuggestions.map(row => (
                          <button
                            type="button"
                            key={row.id}
                            onClick={() => chooseCustomer(row)}
                            className="w-full text-left px-3 py-2.5 text-sm transition-colors"
                            style={{ borderBottom: '1px solid var(--border)' }}
                          >
                            <span className="text-fg font-medium">{row.fullName}</span>
                            <span className="block text-[12px] text-fg-muted">
                              {row.phone || 'No phone'}{row.email ? ` · ${row.email}` : ''}
                            </span>
                          </button>
                        ))}
                      </div>
                    )}
                    {customerSuggestions && customerSuggestions.length === 0 && (
                      <p className="text-[12px] text-fg-muted mt-1.5">No match found. Enter a new customer below.</p>
                    )}
                  </div>
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                    <input
                      className="input-field text-sm"
                      placeholder="Customer name"
                      value={form.customerName}
                      onChange={e => setForm(f => ({ ...f, customerName: e.target.value }))}
                    />
                    <input
                      className="input-field text-sm"
                      inputMode="numeric"
                      placeholder="10-digit phone"
                      value={form.customerPhone}
                      onChange={e => setForm(f => ({ ...f, customerPhone: e.target.value.replace(/\D/g, '').slice(0, 10) }))}
                    />
                  </div>
                </>
              )}
            </div>
          )}

          <DataTable
            rows={products.filter(row => row.stock > 0)}
            keyField="id"
            empty="No products in stock."
            onRowClick={row => add('product', row)}
            columns={[
              { key: 'name', label: 'Product' },
              { key: 'price', label: 'Price', align: 'right', render: row => inr.format(row.price) },
              { key: 'stock', label: 'Stock', align: 'right' },
            ]}
          />
          {!viewing && (
            <>
              <label className="block text-[12px] text-fg-muted">Discount %
                <input type="number" min="0" max="100" className="input-field text-sm mt-1" value={form.discount} onChange={e => setForm(f => ({ ...f, discount: e.target.value }))} />
              </label>
              <label className="flex items-center gap-2 text-sm text-fg-2">
                <input type="checkbox" checked={form.payNow} onChange={e => setForm(f => ({ ...f, payNow: e.target.checked }))} />
                Take payment now
              </label>
            </>
          )}
        </section>
      </div>

      <div className="space-y-3">
        {viewing?.status === 'paid' && (
          <div className="rounded-xl p-4 space-y-2" style={{ background: 'var(--bg-2)', border: '1px solid var(--border)' }}>
            <p className="text-[13px] font-semibold text-fg">Payment mode</p>
            <p className="text-[12px] text-fg-muted">Recorded as {payLabel(viewing.payMethod)}. Changing this does not change the amount.</p>
            {(walletSplit(viewing).actual > 0 || walletSplit(viewing).bonus > 0) && (
              <div className="grid grid-cols-2 gap-2 pt-1">
                <div className="rounded-xl px-3 py-2" style={{ background: 'var(--surface)', border: '1px solid var(--border)' }}>
                  <p className="text-[11px] text-fg-muted">Wallet actual amount</p>
                  <p className="text-[14px] font-semibold text-fg tabular-nums">{inr.format(walletSplit(viewing).actual)}</p>
                </div>
                <div className="rounded-xl px-3 py-2" style={{ background: 'var(--surface)', border: '1px solid var(--border)' }}>
                  <p className="text-[11px] text-fg-muted">Wallet bonus</p>
                  <p className="text-[14px] font-semibold text-fg tabular-nums">{inr.format(walletSplit(viewing).bonus)}</p>
                </div>
              </div>
            )}
            <div className="grid grid-cols-3 gap-2">
              {payMethodOptions.map(([value, label]) => (
                <button
                  key={value}
                  type="button"
                  disabled={viewing.payMethod === value}
                  onClick={() => changePayment(viewing, value)}
                  className="px-2 py-2 rounded-xl text-sm font-medium disabled:opacity-60"
                  style={viewing.payMethod === value
                    ? { background: 'var(--brand)', color: '#fff' }
                    : { background: 'var(--surface)', color: 'var(--text-secondary)', border: '1px solid var(--border)' }}
                >
                  {label}
                </button>
              ))}
            </div>
          </div>
        )}
        {billCard({
          title: `Bill · ${customerLabel}`,
          bill: viewing || undefined,
          lines: billLines,
          tax: displayGst,
          taxLabel: !viewing && discount > 0 ? `GST (after ₹${discount} off)` : 'CGST + SGST',
          amount: displayTotal,
          due: viewing?.status === 'paid'
            ? (viewing._parts?.length ? viewing._parts : [viewing]).reduce((sum, part) => sum + Number(part.settlement?.tender || 0), 0)
            : amountDue,
          walletOff: (viewing?.status === 'paid' ? walletSplit(viewing).actual : ((viewing || form.payNow) ? walletUse : 0)) + packageOff,
          bonusOff: viewing?.status === 'paid' ? walletSplit(viewing).bonus : ((viewing || form.payNow) ? bonusUse : 0),
          membershipOff: {
            wallet: viewing?.status === 'paid' ? walletSplit(viewing).actual : ((viewing || form.payNow) ? walletUse : 0),
            package: packageOff,
          },
          walletPanel: (viewing ? viewing.status !== 'paid' : form.payNow) && (sessionsLeft > 0 || walletBalance > 0) ? (
            <div className="space-y-2">
              {sessionsLeft > 0 && (
                <div className="space-y-2">
                  <button
                    type="button"
                    onClick={() => setForm(f => {
                      const open = !f.showPackage
                      const maxUse = Math.min(sessionsLeft, serviceUnits.length)
                      return {
                        ...f,
                        showPackage: open,
                        packageSessions: open ? (f.packageSessions || String(maxUse)) : '',
                      }
                    })}
                    className="w-full px-3 py-2 rounded-xl text-sm font-medium text-left"
                    style={form.showPackage || packageUse > 0
                      ? { background: 'var(--brand-soft)', color: 'var(--brand)', border: '1px solid var(--border-brand)' }
                      : { background: 'var(--surface)', color: 'var(--text-primary)', border: '1px solid var(--border)' }}
                  >
                    Prepaid package · {sessionsLeft} visit{sessionsLeft === 1 ? '' : 's'} left
                    <span className="float-right text-[12px] opacity-80">{form.showPackage ? 'Hide' : 'Use'}</span>
                  </button>
                  {form.showPackage && (
                    <div className="rounded-xl p-3 space-y-2" style={{ background: 'var(--bg-2)', border: '1px solid var(--border)' }}>
                      <label className="block text-[12px] text-fg-muted">
                        Visits to use on this bill
                        <span className="block text-[11px] mt-0.5">Each visit covers one service at ₹0. This does not come out of the wallet.</span>
                        <input
                          type="number"
                          min="0"
                          step="1"
                          max={Math.min(sessionsLeft, serviceUnits.length)}
                          className="input-field text-sm mt-1"
                          value={form.packageSessions}
                          onChange={e => setForm(f => ({ ...f, packageSessions: e.target.value }))}
                        />
                      </label>
                      <p className="text-[12px] text-fg-muted">
                        {packageUse > 0
                          ? `These ${packageUse} visit${packageUse === 1 ? '' : 's'} cover about ${inr.format(packageOff)}, highest-priced services first.`
                          : 'Each visit covers one service on this bill at ₹0.'}
                      </p>
                      <div className="flex gap-2">
                        <button
                          type="button"
                          className="btn-ghost px-3 py-1.5 rounded-lg text-[12px] font-medium"
                          onClick={() => setForm(f => ({
                            ...f,
                            packageSessions: String(Math.min(sessionsLeft, serviceUnits.length)),
                          }))}
                        >
                          Use {Math.min(sessionsLeft, serviceUnits.length)} visit{Math.min(sessionsLeft, serviceUnits.length) === 1 ? '' : 's'}
                        </button>
                        <button
                          type="button"
                          className="btn-ghost px-3 py-1.5 rounded-lg text-[12px] font-medium"
                          onClick={() => setForm(f => ({ ...f, packageSessions: '', showPackage: false }))}
                        >
                          Clear
                        </button>
                      </div>
                    </div>
                  )}
                </div>
              )}
              {(walletBalance > 0 || bonusWallet > 0) && (
                <div className="space-y-2">
                  <button
                    type="button"
                    onClick={() => setForm(f => {
                      const open = !f.showWallet
                      const maxUse = Math.min(walletBalance, afterPoints)
                      return {
                        ...f,
                        showWallet: open,
                        walletAmount: open ? (f.walletAmount || String(maxUse)) : '',
                      }
                    })}
                    className="w-full px-3 py-2 rounded-xl text-sm font-medium text-left"
                    style={form.showWallet || walletUse > 0
                      ? { background: 'var(--brand-soft)', color: 'var(--brand)', border: '1px solid var(--border-brand)' }
                      : { background: 'var(--surface)', color: 'var(--text-primary)', border: '1px solid var(--border)' }}
                  >
                    Real wallet · available {inr.format(walletBalance)} · bonus {inr.format(bonusWallet)} is used first
                    <span className="float-right text-[12px] opacity-80">{form.showWallet ? 'Hide' : 'Use'}</span>
                  </button>
                  {form.showWallet && (
                    <div className="rounded-xl p-3 space-y-2" style={{ background: 'var(--bg-2)', border: '1px solid var(--border)' }}>
                      <label className="block text-[12px] text-fg-muted">
                        Amount to take from wallet
                        <input
                          type="number"
                          min="0"
                          step="1"
                          max={Math.min(walletBalance, afterPoints)}
                          className="input-field text-sm mt-1"
                          value={form.walletAmount}
                          onChange={e => setForm(f => ({ ...f, walletAmount: e.target.value }))}
                        />
                      </label>
                      <div className="flex gap-2">
                        <button
                          type="button"
                          className="btn-ghost px-3 py-1.5 rounded-lg text-[12px] font-medium"
                          onClick={() => setForm(f => ({
                            ...f,
                            walletAmount: String(Math.min(walletBalance, afterPoints)),
                          }))}
                        >
                          Use full {inr.format(Math.min(walletBalance, afterPoints))}
                        </button>
                        <button
                          type="button"
                          className="btn-ghost px-3 py-1.5 rounded-lg text-[12px] font-medium"
                          onClick={() => setForm(f => ({ ...f, walletAmount: '', showWallet: false }))}
                        >
                          Clear
                        </button>
                      </div>
                    </div>
                  )}
                </div>
              )}
              {loyaltyPoints > 0 && (
                <label className="block text-[12px] text-fg-muted">
                  Loyalty points · {loyaltyPoints} available · 1 point = ₹1 · can pay the rest
                  <input
                    type="number"
                    min="0"
                    max={loyaltyPoints}
                    className="input-field text-sm mt-1"
                    value={form.redeemPoints}
                    onChange={e => setForm(f => ({ ...f, redeemPoints: e.target.value }))}
                  />
                </label>
              )}
              <p className="text-[12px] text-fg-muted">
                Prepaid visits {inr.format(packageOff)} · Membership {inr.format(memberOff)} · Bonus {inr.format(bonusUse)} · Points {inr.format(pointsUse)} · Wallet {inr.format(walletUse)} · Due {inr.format(amountDue)}
              </p>
            </div>
          ) : null,
          payMethods: (viewing ? viewing.status !== 'paid' : form.payNow) && amountDue > 0
            ? {
                active: form.payMethod || 'upi',
                options: payMethodOptions,
                onSelect: value => setForm(f => ({ ...f, payMethod: value })),
              }
            : null,
          footer: (
            <button
              type="button"
              disabled={saving || (!viewing && !cart.length) || chargeMissing}
              onClick={checkout}
              className={`w-full py-2.5 rounded-xl text-[13px] font-semibold disabled:cursor-not-allowed ${viewing ? '' : 'btn-primary'}`}
              style={viewing
                ? { background: '#3B82F6', color: '#fff', border: '1px solid #3B82F6' }
                : undefined}
            >
              {saving
                ? 'Saving…'
                : viewing
                  ? 'Save & print'
                  : chargeMissing
                    ? 'Enter the home charge'
                    : (form.payNow
                      ? (amountDue > 0 ? `Collect ${inr.format(amountDue)} & print` : 'Save & print')
                      : 'Save unpaid bill')}
            </button>
          ),
        })}
      </div>
    </div>
  )

  return (
    <div className="space-y-5">
      {payConfirm && createPortal(
        <div
          className="fixed inset-0 z-[200] bg-black/50 flex items-center justify-center p-4"
          onClick={() => setPayConfirm(null)}
        >
          <div
            role="dialog"
            aria-modal="true"
            onClick={e => e.stopPropagation()}
            className="w-full max-w-sm rounded-xl p-5 space-y-4 shadow-2xl"
            style={{ background: 'var(--card-bg)', border: '1px solid var(--card-border)' }}
          >
            <div>
              <h3 className="text-[15px] font-semibold text-fg">{payConfirm.title}</h3>
              <p className="text-[13px] text-fg-2 mt-1.5">{payConfirm.body}</p>
              <p className="text-[12.5px] text-fg-muted mt-2">{inr.format(payConfirm.amount)}</p>
            </div>
            <div className="flex justify-end gap-2">
              <button type="button" onClick={() => setPayConfirm(null)} className="btn-ghost px-3 py-1.5 rounded-lg text-[13px] font-medium">
                Back
              </button>
              <button
                type="button"
                className="px-3.5 py-1.5 rounded-lg text-[13px] font-medium"
                style={{ background: 'var(--brand)', color: 'var(--invert-text, #fff)' }}
                onClick={() => {
                  const { row, payMethod } = payConfirm
                  setPayConfirm(null)
                  queueMicrotask(() => collect(row, payMethod))
                }}
              >
                {payConfirm.ok}
              </button>
            </div>
          </div>
        </div>,
        document.body,
      )}

      {savedConfirm && createPortal(
        <div
          className="fixed inset-0 z-[200] bg-black/50 flex items-center justify-center p-4"
          onClick={() => setSavedConfirm(null)}
        >
          <div
            role="dialog"
            aria-modal="true"
            aria-labelledby="bill-saved-title"
            onClick={e => e.stopPropagation()}
            className="w-full max-w-sm rounded-xl p-5 space-y-4 shadow-2xl"
            style={{ background: 'var(--card-bg)', border: '1px solid var(--card-border)' }}
          >
            <div
              className="w-10 h-10 rounded-full flex items-center justify-center text-[13px] font-semibold"
              style={{ background: 'var(--success-soft)', color: 'var(--success)' }}
            >
              ✓
            </div>
            <div>
              <h3 id="bill-saved-title" className="text-[15px] font-semibold text-fg">
                {savedConfirm.paid ? 'Payment collected' : 'Bill saved'}
              </h3>
              <p className="text-[13px] text-fg-2 mt-1.5">
                {savedConfirm.paid
                  ? `${savedConfirm.number} for ${savedConfirm.customer} is marked paid.`
                  : savedConfirm.added
                    ? `Items added to ${savedConfirm.number} for ${savedConfirm.customer}.`
                    : savedConfirm.reused
                      ? `${savedConfirm.customer} is already a customer. ${savedConfirm.number} was added to that profile.`
                      : `${savedConfirm.number} for ${savedConfirm.customer} is saved.`}
              </p>
              <p className="text-[12.5px] text-fg-muted mt-2 capitalize">
                {inr.format(savedConfirm.total)} · {savedConfirm.status}
              </p>
            </div>
            <div className="flex justify-end gap-2">
              {savedConfirm.bill && (
                <button
                  type="button"
                  className="btn-ghost px-3 py-2 rounded-lg text-[13px] font-medium inline-flex items-center gap-1.5"
                  onClick={() => printBill(savedConfirm.bill)}
                >
                  <Printer size={14} /> Print again
                </button>
              )}
              <button
                type="button"
                className="btn-primary px-4 py-2 rounded-lg text-[13px] font-medium"
                onClick={() => setSavedConfirm(null)}
              >
                Done
              </button>
            </div>
          </div>
        </div>,
        document.body,
      )}

      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-[13px] text-fg-muted">
          {tab === 'editor'
            ? (viewing ? `${viewing.number} · ${viewing.customerName}` : 'Create a GST bill. A salon service uses its list price plus GST. A home visit uses the amount typed on that visit, with no extra GST.')
            : 'Bills for this salon. A salon service is the list price plus GST. A home visit is the amount typed on that visit. Collect UPI, cash, or card, and print or send the invoice.'}
        </p>
        <div className="flex flex-wrap items-center gap-2">
          <SalonPicker {...desk} />
          {tab !== 'editor' && (
            <button type="button" onClick={openCreate} className="btn-primary px-3.5 py-2 rounded-xl text-[13px] inline-flex items-center gap-1.5">
              <Plus size={15} /> Create bill
            </button>
          )}
          {tab === 'editor' && (
            <button type="button" onClick={closeEditor} className="btn-ghost px-3 py-2 rounded-xl text-[13px] inline-flex items-center gap-1.5">
              <X size={15} /> Back to bills
            </button>
          )}
        </div>
      </div>

      {error && <p className="text-sm rounded-xl px-3 py-2.5" style={{ color: 'var(--danger)', background: 'var(--danger-soft)' }}>{error}</p>}
      {notice && <p className="text-sm text-fg-2">{notice}</p>}

      {tab === 'editor' && editor}

      {tab === 'bills' && (
        <>
          <div className="flex gap-1.5 overflow-x-auto pb-0.5">
            {['all', 'paid', 'unpaid'].map(key => (
              <button
                key={key}
                type="button"
                onClick={() => setFilter(key)}
                className="px-3 py-1.5 rounded-full text-[12.5px] font-medium capitalize whitespace-nowrap"
                style={filter === key
                  ? { background: 'var(--brand)', color: '#fff' }
                  : { background: 'var(--surface)', color: 'var(--text-secondary)', border: '1px solid var(--border)' }}
              >
                {key}
              </button>
            ))}
          </div>

          <DataTable
            loading={invoices === null}
            rows={filtered}
            keyField="id"
            empty="No bills yet. Create the first one."
            onRowClick={openBill}
            columns={[
              {
                key: 'customer',
                label: 'Customer',
                render: row => <span className="font-semibold text-fg">{row.customerName}</span>,
              },
              { key: 'number', label: 'Bill' },
              {
                key: 'items',
                label: 'Items',
                render: row => (row.lines || []).map(l => l.name).join(', ') || '—',
              },
              { key: 'total', label: 'Total', align: 'right', render: row => inr.format(row.total) },
              { key: 'gst', label: 'GST', align: 'right', render: row => inr.format(row.gst) },
              {
                key: 'status',
                label: 'Status',
                render: row => (
                  <span
                    className="text-[11px] font-medium capitalize px-2.5 py-1 rounded-full whitespace-nowrap"
                    style={{ background: 'var(--brand-soft)', color: 'var(--brand)', border: '1px solid var(--border-brand)' }}
                  >
                    {row.status}{row.payMethod ? ` · ${row.payMethod}` : ''}
                  </span>
                ),
              },
              {
                key: 'actions',
                label: 'Actions',
                render: row => {
                  const items = [
                    { label: 'Open bill', onClick: () => openBill(row) },
                    { label: 'Print bill', onClick: () => printBill(row) },
                    { label: 'WhatsApp invoice', onClick: () => shareWhatsApp(row) },
                  ]
                  if (row.status === 'unpaid') {
                    items.push(
                      { label: 'Pay UPI', onClick: () => askPay(row, 'upi') },
                      { label: 'Pay cash', onClick: () => askPay(row, 'cash') },
                      { label: 'Pay card', onClick: () => askPay(row, 'card') },
                    )
                  }
                  if (row.status === 'paid') {
                    for (const [value, label] of payMethodOptions) {
                      if (row.payMethod === value) continue
                      items.push({ label: `Record as ${label}`, onClick: () => changePayment(row, value) })
                    }
                  }
                  return (
                    <div className="flex justify-end" onClick={e => e.stopPropagation()}>
                      <RowMenu items={items} label={`Actions for ${row.number}`} />
                    </div>
                  )
                },
              },
            ]}
          />
        </>
      )}
    </div>
  )
}
