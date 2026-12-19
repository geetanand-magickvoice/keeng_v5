import { useCallback, useEffect, useMemo, useState } from 'react'
import QRCode from 'qrcode'
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { Copy, ExternalLink, FileText, FolderPlus, Plus, Search, Sparkles, Trash2, X } from 'lucide-react'
import { del, get, patch, post } from '../../lib/api'
import { categoryIcon, categoryShortName, DEMO_CATEGORY_NAMES } from '../../data/serviceCatalogue'
import { catalogueOpenUrl, cataloguePublicUrl } from '../../lib/paths'
import { useAuth } from '../../store/auth'
import { SalonPicker, inr, useDeskSalon } from './useDeskSalon.jsx'

const emptyService = { name: '', categoryId: '', durationMinutes: 30, price: '', gstRate: 5, gstIncluded: true }
const EXCLUDED_GST = [0, 5, 12, 18]
const emptyCategory = { name: '', icon: 'sparkles', sortOrder: 0 }

const REPORT_KINDS = {
  scan: 'QR scan',
  service_view: 'Opened a service',
  booking: 'Booked',
}

const chartTip = {
  background: 'var(--card-bg)',
  border: '1px solid var(--border)',
  borderRadius: 12,
  fontSize: 12,
}

function dayLabel(iso) {
  const [year, month, day] = iso.split('-').map(Number)
  return new Date(year, month - 1, day).toLocaleDateString('en-IN', { day: 'numeric', month: 'short' })
}

function whenLabel(iso) {
  return new Date(iso).toLocaleString('en-IN', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })
}

function CatalogueReport({ report, error, days, onDays }) {
  const [feed, setFeed] = useState('all')
  const chart = (report?.byDay || []).map(day => ({
    ...day,
    label: dayLabel(day.day),
  }))
  const activeDays = [...chart].reverse().filter(day => day.scans || day.views || day.bookings)
  const top = report?.topServices || []
  const topMax = Math.max(1, ...top.map(row => row.views))
  const recent = (report?.recent || []).filter(row => feed === 'all' || row.kind === feed)
  const counts = {
    all: report?.recent?.length || 0,
    scan: report?.recent?.filter(row => row.kind === 'scan').length || 0,
    service_view: report?.recent?.filter(row => row.kind === 'service_view').length || 0,
    booking: report?.recent?.filter(row => row.kind === 'booking').length || 0,
  }

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-[22px] font-semibold text-fg tracking-tight">Catalogue report</h2>
          <p className="text-[13px] text-fg-muted mt-0.5">QR scans and the people behind them, then the services they opened and the visits they booked.</p>
        </div>
        <div className="flex gap-1.5">
          {[[7, '7 days'], [30, '30 days'], [90, '90 days']].map(([value, label]) => (
            <button
              key={value}
              type="button"
              onClick={() => onDays(value)}
              className="px-3 py-1.5 rounded-full text-[12.5px] font-medium whitespace-nowrap"
              style={days === value
                ? { background: 'var(--brand)', color: 'var(--invert-text, #fff)' }
                : { background: 'var(--surface)', color: 'var(--text-secondary)', border: '1px solid var(--border)' }}
            >
              {label}
            </button>
          ))}
        </div>
      </div>

      {error && <p className="text-sm" style={{ color: 'var(--danger)' }}>{error}</p>}
      {!report && !error && <div className="rounded-2xl h-40 animate-pulse" style={{ background: 'var(--surface)' }} />}

      {report && (
        <>
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
            {[
              ['QR scans', report.scans, 'Times the catalogue was opened'],
              ['People', report.people, 'Different visitors'],
              ['Services opened', report.serviceViews, 'Times a service was added'],
              ['Online bookings', report.bookings, report.people ? `${report.bookings} of ${report.people} people booked` : 'Booked from the catalogue'],
            ].map(([label, value, hint]) => (
              <div key={label} className="rounded-2xl p-4" style={{ background: 'var(--card-bg)', border: '1px solid var(--card-border)' }}>
                <p className="text-[22px] font-semibold text-fg tracking-tight tabular-nums">{value}</p>
                <p className="text-[12.5px] text-fg mt-1">{label}</p>
                <p className="text-[11px] text-fg-muted mt-1">{hint}</p>
              </div>
            ))}
          </div>

          <div className="rounded-2xl p-5" style={{ background: 'var(--card-bg)', border: '1px solid var(--card-border)' }}>
            <p className="text-[15px] font-semibold text-fg mb-4">Traffic by day</p>
            {report.scans + report.serviceViews + report.bookings === 0 ? (
              <p className="text-sm text-fg-muted py-8">No scans yet. A customer opening the QR shows up on this chart.</p>
            ) : (
              <ResponsiveContainer width="100%" height={240}>
                <BarChart data={chart} margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
                  <CartesianGrid stroke="var(--border)" vertical={false} />
                  <XAxis dataKey="label" tick={{ fill: 'var(--text-muted)', fontSize: 11 }} axisLine={false} tickLine={false} interval="preserveStartEnd" minTickGap={28} />
                  <YAxis allowDecimals={false} tick={{ fill: 'var(--text-muted)', fontSize: 11 }} axisLine={false} tickLine={false} width={28} />
                  <Tooltip contentStyle={chartTip} />
                  <Legend wrapperStyle={{ fontSize: 12 }} />
                  <Bar dataKey="scans" name="QR scans" fill="var(--text-primary)" radius={[4, 4, 0, 0]} maxBarSize={16} />
                  <Bar dataKey="views" name="Services opened" fill="var(--brand)" fillOpacity={0.55} radius={[4, 4, 0, 0]} maxBarSize={16} />
                  <Bar dataKey="bookings" name="Bookings" fill="var(--success)" radius={[4, 4, 0, 0]} maxBarSize={16} />
                </BarChart>
              </ResponsiveContainer>
            )}
          </div>

          <div className="grid lg:grid-cols-2 gap-4">
            <div className="rounded-2xl p-5" style={{ background: 'var(--card-bg)', border: '1px solid var(--card-border)' }}>
              <p className="text-[15px] font-semibold text-fg">Services people opened</p>
              {top.length === 0 ? (
                <p className="text-sm text-fg-muted py-8">No service opens in this range.</p>
              ) : (
                <ul className="mt-4 space-y-3">
                  {top.map(row => (
                    <li key={row.name}>
                      <div className="flex items-center justify-between gap-3 text-[13px]">
                        <span className="text-fg truncate">{row.name}</span>
                        <span className="text-fg-muted tabular-nums">{row.views}</span>
                      </div>
                      <div className="mt-1.5 h-1.5 rounded-full" style={{ background: 'var(--surface)' }}>
                        <div className="h-full rounded-full" style={{ width: `${(row.views / topMax) * 100}%`, background: 'var(--text-primary)' }} />
                      </div>
                    </li>
                  ))}
                </ul>
              )}
            </div>

            <div className="rounded-2xl p-5" style={{ background: 'var(--card-bg)', border: '1px solid var(--card-border)' }}>
              <div className="flex items-center justify-between gap-3">
                <p className="text-[15px] font-semibold text-fg">Activity</p>
                <p className="text-[12px] text-fg-muted tabular-nums">{recent.length}</p>
              </div>
              <div className="flex flex-wrap gap-1.5 mt-3">
                {[
                  ['all', 'All'],
                  ['scan', 'Scans'],
                  ['service_view', 'Opens'],
                  ['booking', 'Bookings'],
                ].map(([id, label]) => (
                  <button
                    key={id}
                    type="button"
                    onClick={() => setFeed(id)}
                    className="px-2.5 py-1 rounded-full text-[12px] font-medium"
                    style={feed === id
                      ? { background: 'var(--brand)', color: 'var(--invert-text, #fff)' }
                      : { background: 'var(--surface)', color: 'var(--text-secondary)', border: '1px solid var(--border)' }}
                  >
                    {label} {counts[id]}
                  </button>
                ))}
              </div>
              {recent.length === 0 ? (
                <p className="text-sm text-fg-muted py-8">No activity in this range.</p>
              ) : (
                <ul className="mt-3 divide-y" style={{ borderColor: 'var(--border)' }}>
                  {recent.map((row, index) => (
                    <li key={`${row.at}-${index}`} className="flex items-baseline justify-between gap-3 py-2.5">
                      <p className="text-[13px] text-fg min-w-0 truncate">{REPORT_KINDS[row.kind] || row.kind}{row.serviceName ? ` · ${row.serviceName}` : ''}</p>
                      <p className="text-[11px] text-fg-muted whitespace-nowrap">{whenLabel(row.at)}</p>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </div>

          <div className="rounded-2xl p-5" style={{ background: 'var(--card-bg)', border: '1px solid var(--card-border)' }}>
            <p className="text-[15px] font-semibold text-fg mb-3">Days with traffic</p>
            {activeDays.length === 0 ? (
              <p className="text-sm text-fg-muted py-6">Nothing recorded in this range.</p>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-[13px]">
                  <thead>
                    <tr className="text-[11px] text-fg-muted">
                      <th className="font-medium py-2 pr-3">Day</th>
                      <th className="font-medium py-2 pr-3">QR scans</th>
                      <th className="font-medium py-2 pr-3">Services opened</th>
                      <th className="font-medium py-2">Bookings</th>
                    </tr>
                  </thead>
                  <tbody>
                    {activeDays.map(day => (
                      <tr key={day.day} style={{ borderTop: '1px solid var(--border)' }}>
                        <td className="py-2 pr-3 text-fg">{day.label}</td>
                        <td className="py-2 pr-3 tabular-nums text-fg">{day.scans}</td>
                        <td className="py-2 pr-3 tabular-nums text-fg">{day.views}</td>
                        <td className="py-2 tabular-nums text-fg">{day.bookings}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </>
      )}
    </div>
  )
}

function Field({ label, hint, children }) {
  return (
    <label className="block">
      <span className="flex items-baseline justify-between gap-2 mb-1.5">
        <span className="text-[12px] font-medium text-fg">{label}</span>
        {hint && <span className="text-[11px] text-fg-muted">{hint}</span>}
      </span>
      {children}
    </label>
  )
}

export default function ServicesPage() {
  const user = useAuth(s => s.user)
  const role = user?.role
  const desk = useDeskSalon()
  const salon = desk.salons.find(item => item.id === desk.salonId) || desk.salons[0]
  const publicUrl = cataloguePublicUrl(salon?.slug)
  const openUrl = catalogueOpenUrl(salon?.slug)
  const [qr, setQr] = useState('')
  const [copied, setCopied] = useState(false)

  useEffect(() => {
    if (!publicUrl) { setQr(''); return }
    let live = true
    QRCode.toDataURL(publicUrl, { width: 168, margin: 1 }).then(url => { if (live) setQr(url) }).catch(() => { if (live) setQr('') })
    return () => { live = false }
  }, [publicUrl])
  const catalogue = role !== 'staff'
  const [categories, setCategories] = useState(null)
  const [rows, setRows] = useState(null)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [formError, setFormError] = useState('')
  const [open, setOpen] = useState(false)
  const [catOpen, setCatOpen] = useState(false)
  const [editing, setEditing] = useState(null)
  const [form, setForm] = useState(emptyService)
  const [catForm, setCatForm] = useState(emptyCategory)
  const [saving, setSaving] = useState(false)
  const [installing, setInstalling] = useState(false)
  const [clearing, setClearing] = useState(false)
  const [reportOpen, setReportOpen] = useState(false)
  const [reportDays, setReportDays] = useState(30)
  const [report, setReport] = useState(null)
  const [reportError, setReportError] = useState('')
  const [filterCategory, setFilterCategory] = useState('all')
  const [query, setQuery] = useState('')

  const load = useCallback(() => {
    if (!desk.salonId) return
    const q = `salonId=${desk.salonId}`
    Promise.all([
      get(`/service-categories?${q}`).catch(() => []),
      get(`/services?${q}`),
    ]).then(([cats, services]) => {
      setCategories(cats || [])
      setRows(services || [])
      setError('')
    }).catch(e => setError(e.message))
  }, [desk.salonId])
  useEffect(load, [load])

  useEffect(() => {
    if (!reportOpen || !desk.salonId) return
    let live = true
    setReport(null)
    setReportError('')
    get(`/catalogue-report?salonId=${desk.salonId}&days=${reportDays}`)
      .then(data => { if (live) setReport(data) })
      .catch(err => { if (live) setReportError(err.message) })
    return () => { live = false }
  }, [reportOpen, reportDays, desk.salonId])

  const demoCategoryNames = useMemo(
    () => new Set(DEMO_CATEGORY_NAMES.map(name => name.toLowerCase())),
    [],
  )
  const hasDemoCatalogue = (categories || []).some(cat => demoCategoryNames.has((cat.name || '').trim().toLowerCase()))

  const preview = useMemo(() => {
    const price = Number(form.price) || 0
    const gst = Number(form.gstRate) || 0
    if (form.gstIncluded) {
      const tax = Math.round((price * gst) / (100 + gst))
      return { price: price - tax, tax, total: price }
    }
    const tax = Math.round((price * gst) / 100)
    return { price, tax, total: price + tax }
  }, [form.price, form.gstRate, form.gstIncluded])

  const categoryFilters = useMemo(() => {
    const fromApi = (categories || [])
      .filter(cat => cat.isActive !== false)
      .map(cat => ({
        key: String(cat.id),
        name: cat.name,
        sortOrder: cat.sortOrder ?? 0,
      }))
    if (fromApi.length) {
      return fromApi.sort((a, b) => a.sortOrder - b.sortOrder || a.name.localeCompare(b.name))
    }
    // Fallback: derive chips from loaded services when categories API is empty.
    const seen = new Map()
    for (const row of rows || []) {
      if (row.isActive === false) continue
      const name = (row.category || '').trim() || 'General'
      const key = row.categoryId ? String(row.categoryId) : `name:${name}`
      if (!seen.has(key)) seen.set(key, { key, name, sortOrder: 999 })
    }
    return [...seen.values()].sort((a, b) => a.name.localeCompare(b.name))
  }, [categories, rows])

  const removeCategory = async (cat) => {
    if (!cat?.key || String(cat.key).startsWith('name:')) return
    const ok = window.confirm(`Remove category “${cat.name}” and its services from this salon?`)
    if (!ok) return
    setError('')
    try {
      await del(`/service-categories/${cat.key}`)
      if (String(filterCategory) === String(cat.key)) setFilterCategory('all')
      load()
    } catch (err) {
      setError(err.message)
    }
  }

  const removeService = async (row) => {
    const ok = window.confirm(`Remove “${row.name}” from the catalogue?`)
    if (!ok) return
    setError('')
    try {
      await del(`/services/${row.id}`)
      load()
    } catch (err) {
      setError(err.message)
    }
  }

  const filtered = useMemo(() => {
    const list = rows || []
    if (filterCategory === 'all') return list
    return list.filter(row => {
      if (row.categoryId && String(row.categoryId) === String(filterCategory)) return true
      if (String(filterCategory).startsWith('name:')) {
        return ((row.category || '').trim() || 'General') === filterCategory.slice(5)
      }
      return ((row.category || '').trim() || 'General') === String(filterCategory)
    })
  }, [rows, filterCategory])

  const visible = useMemo(() => {
    const q = query.trim().toLowerCase()
    if (!q) return filtered
    return filtered.filter(row => `${row.name} ${row.category || ''}`.toLowerCase().includes(q))
  }, [filtered, query])

  const sections = useMemo(() => {
    const map = new Map()
    for (const cat of categoryFilters) {
      const icon = (categories || []).find(c => String(c.id) === String(cat.key))?.icon
      map.set(String(cat.key), { key: cat.key, name: cat.name, icon, items: [] })
    }
    for (const row of visible) {
      const key = row.categoryId ? String(row.categoryId) : `name:${(row.category || '').trim() || 'General'}`
      if (!map.has(key)) map.set(key, { key, name: (row.category || '').trim() || 'General', icon: 'sparkles', items: [] })
      map.get(key).items.push(row)
    }
    const built = [...map.values()].filter(section => section.items.length)
    const own = []
    const demo = []
    for (const section of built) {
      const cat = (categories || []).find(item => String(item.id) === String(section.key))
      const isDemo = cat && demoCategoryNames.has((cat.name || '').trim().toLowerCase())
      ;(isDemo ? demo : own).push(section)
    }
    return [...own, ...demo]
  }, [visible, categoryFilters, categories, demoCategoryNames])

  const openEdit = (row) => {
    setEditing(row.id)
    setForm({
      name: row.name,
      categoryId: row.categoryId || '',
      durationMinutes: row.durationMinutes,
      price: row.price,
      gstRate: row.gstIncluded ? 5 : (row.gstRate ?? 18),
      gstIncluded: Boolean(row.gstIncluded),
    })
    setFormError('')
    setOpen(true)
  }

  const close = () => {
    setOpen(false)
    setEditing(null)
    setForm(emptyService)
    setFormError('')
  }

  const closeCat = () => {
    setCatOpen(false)
    setCatForm(emptyCategory)
    setFormError('')
  }

  const saveCategory = async (e) => {
    e.preventDefault()
    if (!desk.salonId) return
    setSaving(true)
    setFormError('')
    try {
      await post('/service-categories', {
        salonId: desk.salonId,
        name: catForm.name.trim(),
        icon: catForm.icon || 'sparkles',
        sortOrder: Number(catForm.sortOrder) || 0,
      })
      closeCat()
      load()
    } catch (err) {
      setFormError(err.message)
    } finally {
      setSaving(false)
    }
  }

  const save = async (e) => {
    e.preventDefault()
    setSaving(true)
    setFormError('')
    setError('')
    try {
      const selected = (categories || []).find(c => String(c.id) === String(form.categoryId))
      const body = {
        name: form.name.trim(),
        categoryId: form.categoryId || null,
        category: selected?.name || 'General',
        durationMinutes: Number(form.durationMinutes),
        price: Number(form.price),
        gstRate: form.gstIncluded ? 5 : Number(form.gstRate),
        gstIncluded: Boolean(form.gstIncluded),
      }
      if (editing) await patch(`/services/${editing}`, body)
      else await post('/services', { ...body, salonId: desk.salonId })
      close()
      load()
    } catch (err) {
      setFormError(err.message)
    } finally {
      setSaving(false)
    }
  }

  const toggle = async (row) => {
    try {
      await patch(`/services/${row.id}`, { isActive: !row.isActive })
      load()
    } catch (err) {
      setError(err.message)
    }
  }

  const installSample = async () => {
    if (!desk.salonId) return
    setInstalling(true)
    setError('')
    setNotice('')
    try {
      const result = await post(`/services/install-sample?salonId=${desk.salonId}`, {})
      setNotice(
        `Added ${result.categoriesCreated} categories and ${result.servicesCreated} services.`
        + (result.categoriesCreated + result.servicesCreated === 0 ? ' Everything from the sample list is already here.' : ''),
      )
      load()
    } catch (err) {
      setError(err.message)
    } finally {
      setInstalling(false)
    }
  }

  const clearCatalogue = async () => {
    if (!desk.salonId || !hasDemoCatalogue) return
    const ok = window.confirm('Remove the demo catalogue? Services you added yourself will stay.')
    if (!ok) return
    setClearing(true)
    setError('')
    setNotice('')
    try {
      await del(`/services/sample?salonId=${desk.salonId}`)
      setFilterCategory('all')
      setNotice('Demo catalogue removed.')
      load()
    } catch (err) {
      setError(err.message)
      load()
    } finally {
      setClearing(false)
    }
  }

  return (
    <div className="space-y-4">
      <p className="text-[13px] text-fg-muted">The catalogue price is the salon list price, before GST.</p>
      {publicUrl && (
        <div className="rounded-2xl p-4 flex flex-wrap items-center gap-4" style={{ background: 'var(--card-bg)', border: '1px solid var(--card-border)' }}>
          {qr ? <img src={qr} alt="Customer catalogue QR" className="w-[84px] h-[84px] rounded-xl" /> : <div className="w-[84px] h-[84px] rounded-xl" style={{ background: 'var(--surface)' }} />}
          <div className="min-w-0 flex-1">
            <p className="text-[14px] font-semibold text-fg">Customer catalogue</p>
            <p className="text-[12px] text-fg-muted mt-0.5">Customers scan this QR to open the catalogue. No login.</p>
            <p className="text-[12px] text-fg mt-1 break-all">{publicUrl}</p>
            <div className="flex flex-wrap gap-2 mt-2">
              <button
                type="button"
                className="btn-ghost px-3 py-1.5 rounded-lg text-[12px] inline-flex items-center gap-1.5"
                onClick={async () => {
                  try {
                    await navigator.clipboard.writeText(publicUrl)
                    setCopied(true)
                    setTimeout(() => setCopied(false), 1500)
                  } catch { /* clipboard may be blocked */ }
                }}
              >
                <Copy size={13} /> {copied ? 'Copied' : 'Copy link'}
              </button>
              <a href={openUrl || publicUrl} target="_blank" rel="noreferrer" className="btn-ghost px-3 py-1.5 rounded-lg text-[12px] inline-flex items-center gap-1.5">
                <ExternalLink size={13} /> Open catalogue
              </a>
              <button
                type="button"
                className="btn-ghost px-3 py-1.5 rounded-lg text-[12px] inline-flex items-center gap-1.5"
                aria-expanded={reportOpen}
                onClick={() => setReportOpen(open => !open)}
                style={reportOpen ? { background: 'var(--danger)', borderColor: 'var(--danger)', color: '#fff' } : undefined}
              >
                <FileText size={13} /> {reportOpen ? 'Close report' : 'Catalogue report'}
              </button>
            </div>
          </div>
        </div>
      )}
      {reportOpen ? (
        <CatalogueReport report={report} error={reportError} days={reportDays} onDays={setReportDays} />
      ) : (
      <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2">
        <SalonPicker {...desk} />
        {catalogue && hasDemoCatalogue ? (
          <button
            type="button"
            onClick={clearCatalogue}
            disabled={!desk.salonId || clearing}
            className="btn-ghost px-3 py-2 rounded-xl text-sm inline-flex items-center gap-1.5"
            style={{ color: 'var(--danger)' }}
          >
            <Trash2 size={15} /> {clearing ? 'Removing…' : 'Remove catalogue'}
          </button>
        ) : catalogue ? (
          <button
            type="button"
            onClick={installSample}
            disabled={!desk.salonId || installing}
            className="btn-ghost px-3 py-2 rounded-xl text-sm inline-flex items-center gap-1.5"
          >
            <Sparkles size={15} /> {installing ? 'Adding…' : 'Add demo Catalogue'}
          </button>
        ) : null}
        {catalogue && <button
          type="button"
          onClick={() => { setCatForm(emptyCategory); setFormError(''); setCatOpen(true) }}
          disabled={!desk.salonId}
          className="btn-ghost px-3 py-2 rounded-xl text-sm inline-flex items-center gap-1.5"
        >
          <FolderPlus size={15} /> Add category
        </button>}
        {catalogue && <button
          type="button"
          onClick={() => {
            setEditing(null)
            setForm({
              ...emptyService,
              categoryId: (categories || [])[0]?.id || '',
            })
            setFormError('')
            setOpen(true)
          }}
          disabled={!desk.salonId}
          className="btn-primary ml-auto px-3 py-2 rounded-xl text-sm inline-flex items-center gap-1.5"
        >
          <Plus size={15} /> Add service
        </button>}
      </div>

      {error && <p className="text-sm" style={{ color: 'var(--danger)' }}>{error}</p>}
      {notice && <p className="text-sm text-fg-2">{notice}</p>}

      <div className="relative">
        <Search size={15} className="absolute left-3 top-1/2 -translate-y-1/2 text-fg-muted pointer-events-none" />
        <input
          value={query}
          onChange={e => setQuery(e.target.value)}
          placeholder="Search services or categories"
          aria-label="Search catalogue"
          className="input-field pl-9 text-sm py-2 w-full"
        />
      </div>

      <div className="flex flex-wrap items-center gap-2">
        <div className="flex gap-1.5 overflow-x-auto pb-0.5 flex-1 min-w-0">
          <button
            type="button"
            onClick={() => setFilterCategory('all')}
            className="px-3 py-1.5 rounded-full text-[12.5px] font-medium whitespace-nowrap"
            style={filterCategory === 'all'
              ? { background: 'var(--brand)', color: '#fff' }
              : { background: 'var(--surface)', color: 'var(--text-secondary)', border: '1px solid var(--border)' }}
          >
            All
          </button>
          {categoryFilters.map(cat => {
            const active = String(filterCategory) === String(cat.key)
            return (
              <button
                key={cat.key}
                type="button"
                onClick={() => setFilterCategory(cat.key)}
                className="px-3 py-1.5 rounded-full text-[12.5px] font-medium whitespace-nowrap"
                style={active
                  ? { background: 'var(--brand)', color: '#fff' }
                  : { background: 'var(--surface)', color: 'var(--text-secondary)', border: '1px solid var(--border)' }}
              >
                {categoryShortName(cat.name)}
              </button>
            )
          })}
        </div>
        {catalogue && filterCategory !== 'all' && (
          <button
            type="button"
            onClick={() => {
              const cat = categoryFilters.find(c => String(c.key) === String(filterCategory))
              if (cat) removeCategory(cat)
            }}
            className="btn-ghost px-2.5 py-1.5 rounded-lg text-[12px] font-medium inline-flex items-center gap-1.5 flex-shrink-0"
            style={{ color: 'var(--danger)' }}
          >
            <Trash2 size={13} /> Remove category
          </button>
        )}
      </div>

      {rows === null ? (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-3" aria-busy="true">
          {[0, 1, 2, 3].map(i => <div key={i} className="h-[108px] rounded-2xl animate-pulse" style={{ background: 'var(--surface)' }} />)}
        </div>
      ) : sections.length === 0 ? (
        <div className="rounded-2xl px-6 py-14 text-center" style={{ background: 'var(--card-bg)', border: '1px solid var(--card-border)' }}>
          <p className="text-[15px] font-semibold text-fg">{query.trim() ? 'Nothing matches that' : 'No services yet'}</p>
          <p className="text-[13px] text-fg-muted mt-1">
            {query.trim() ? 'Try another service name or clear the search.' : 'Add the demo catalogue or add the first service.'}
          </p>
        </div>
      ) : (
        <div className="space-y-7">
          {sections.map((section, index) => {
            const Icon = categoryIcon(section.icon)
            return (
              <section key={section.key}>
                <div className="flex items-baseline gap-3 mb-3">
                  <span className="text-[15px] font-semibold tabular-nums text-fg-muted">{String(index + 1).padStart(2, '0')}</span>
                  <h2 className="text-[18px] font-semibold text-fg tracking-tight">{section.name}</h2>
                  <span className="flex-1 border-b border-dashed" style={{ borderColor: 'var(--border)' }} />
                  <span className="text-[12px] font-medium text-fg-muted whitespace-nowrap">
                    {section.items.length} {section.items.length === 1 ? 'service' : 'services'}
                  </span>
                </div>
                <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                  {section.items.map(row => (
                    <article
                      key={row.id}
                      className="rounded-2xl p-4 flex items-stretch gap-4"
                      style={{ background: 'var(--card-bg)', border: '1px solid var(--card-border)' }}
                    >
                      <div className="min-w-0 flex-1">
                        <p className="text-[11px] font-medium text-fg-muted">
                          {row.durationMinutes} min · {row.gstIncluded ? `GST included ${row.gstRate ?? 5}%` : `GST ${row.gstRate ?? 18}%`}
                          {catalogue && (
                            <>
                              {' · '}
                              <button
                                type="button"
                                onClick={() => toggle(row)}
                                className="font-semibold"
                                style={{ color: row.isActive ? 'var(--success)' : 'var(--danger)' }}
                              >
                                {row.isActive ? 'Active' : 'Hidden'}
                              </button>
                            </>
                          )}
                        </p>
                        <h3 className="text-[15px] font-semibold text-fg mt-1.5 leading-snug">{row.name}</h3>
                        <p className="text-[16px] font-bold text-fg mt-1 tabular-nums">{inr.format(row.price)}</p>
                        {catalogue && (
                          <div className="flex items-center gap-1.5 mt-3">
                            <button type="button" onClick={() => openEdit(row)} className="btn-ghost px-2.5 py-1 rounded-lg text-[12px]">
                              Edit
                            </button>
                            <button
                              type="button"
                              onClick={() => removeService(row)}
                              className="px-2.5 py-1 rounded-lg text-[12px] font-medium"
                              style={{ color: 'var(--danger)' }}
                            >
                              Remove
                            </button>
                          </div>
                        )}
                      </div>
                      <div
                        className="w-[72px] h-[72px] rounded-2xl flex items-center justify-center flex-shrink-0 self-center"
                        style={{ background: 'var(--surface)', color: 'var(--text-primary)' }}
                        aria-hidden="true"
                      >
                        <Icon size={26} strokeWidth={1.75} />
                      </div>
                    </article>
                  ))}
                </div>
              </section>
            )
          })}
        </div>
      )}
      </div>
      )}

      {catOpen && (
        <div className="fixed inset-0 z-50 bg-black/50 backdrop-blur-[2px] flex items-end sm:items-center justify-center p-0 sm:p-4" onClick={closeCat}>
          <form
            onSubmit={saveCategory}
            onClick={e => e.stopPropagation()}
            className="w-full sm:max-w-[400px] rounded-t-2xl sm:rounded-2xl overflow-hidden"
            style={{ background: 'var(--card-bg)', border: '1px solid var(--card-border)', boxShadow: '0 24px 64px rgba(0,0,0,0.28)' }}
          >
            <div className="flex items-start justify-between gap-3 px-5 pt-5 pb-3" style={{ borderBottom: '1px solid var(--border)' }}>
              <div>
                <p className="text-[16px] font-semibold text-fg">New category</p>
                <p className="text-[12px] text-fg-muted mt-1">Master group for related services.</p>
              </div>
              <button type="button" aria-label="Close" className="btn-icon-close mt-0.5" onClick={closeCat}>
                <X size={17} strokeWidth={2.25} />
              </button>
            </div>
            <div className="px-5 py-4 space-y-4">
              <Field label="Category name">
                <input
                  required
                  autoFocus
                  className="input-field text-sm"
                  placeholder="e.g. Facial & Skin Care"
                  value={catForm.name}
                  onChange={e => setCatForm(f => ({ ...f, name: e.target.value }))}
                />
              </Field>
              {formError && <p className="text-[13px]" style={{ color: 'var(--danger)' }}>{formError}</p>}
            </div>
            <div className="px-5 py-4 flex gap-2" style={{ borderTop: '1px solid var(--border)' }}>
              <button type="button" onClick={closeCat} className="btn-ghost flex-1 py-2.5 rounded-xl text-sm font-semibold">Cancel</button>
              <button disabled={saving} className="btn-primary flex-[1.4] py-2.5 rounded-xl text-sm font-semibold">
                {saving ? 'Saving…' : 'Save category'}
              </button>
            </div>
          </form>
        </div>
      )}

      {open && (
        <div className="fixed inset-0 z-50 bg-black/50 backdrop-blur-[2px] flex items-end sm:items-center justify-center p-0 sm:p-4" onClick={close}>
          <form
            onSubmit={save}
            onClick={e => e.stopPropagation()}
            className="w-full sm:max-w-[420px] rounded-t-2xl sm:rounded-2xl overflow-hidden flex flex-col max-h-[92vh]"
            style={{ background: 'var(--card-bg)', border: '1px solid var(--card-border)', boxShadow: '0 24px 64px rgba(0,0,0,0.28)' }}
          >
            <div className="flex items-start justify-between gap-3 px-5 pt-5 pb-3" style={{ borderBottom: '1px solid var(--border)' }}>
              <div>
                <p className="text-[16px] font-semibold text-fg leading-tight">{editing ? 'Edit service' : 'New service'}</p>
                <p className="text-[12px] text-fg-muted mt-1">Sub-service under a master category.</p>
              </div>
              <button type="button" aria-label="Close" className="btn-icon-close mt-0.5" onClick={close}>
                <X size={17} strokeWidth={2.25} />
              </button>
            </div>

            <div className="px-5 py-4 space-y-4 overflow-y-auto flex-1">
              <Field label="Service name">
                <input
                  required
                  autoFocus
                  className="input-field text-sm"
                  placeholder="e.g. Basic Facial"
                  value={form.name}
                  onChange={e => setForm(f => ({ ...f, name: e.target.value }))}
                />
              </Field>

              <Field label="Category">
                <select
                  required
                  className="input-field text-sm"
                  value={form.categoryId}
                  onChange={e => setForm(f => ({ ...f, categoryId: e.target.value }))}
                >
                  <option value="" disabled>Select category</option>
                  {(categories || []).map(cat => (
                    <option key={cat.id} value={cat.id}>{cat.name}</option>
                  ))}
                </select>
              </Field>

              <div className="grid grid-cols-2 gap-3">
                <Field label="Duration" hint="minutes">
                  <input
                    required
                    type="number"
                    min="5"
                    step="5"
                    className="input-field text-sm"
                    value={form.durationMinutes}
                    onChange={e => setForm(f => ({ ...f, durationMinutes: e.target.value }))}
                  />
                </Field>
                <Field label="Price" hint={form.gstIncluded ? undefined : 'Salon list price, ₹ before GST. Not the home visit charge.'}>
                  <input
                    required
                    type="number"
                    min="0"
                    className="input-field text-sm"
                    placeholder="0"
                    value={form.price}
                    onChange={e => setForm(f => ({ ...f, price: e.target.value }))}
                  />
                </Field>
              </div>

              <Field label="GST" hint={form.gstIncluded ? 'Included, so the only rate is 5%' : 'Excluded, added on top of the price'}>
                <div className="flex gap-1.5">
                  <button
                    type="button"
                    onClick={() => setForm(f => ({ ...f, gstIncluded: false }))}
                    className="flex-1 py-2 rounded-md text-[12px] font-semibold"
                    style={!form.gstIncluded
                      ? { background: 'var(--text-primary)', color: 'var(--invert-text, #fff)' }
                      : { background: 'var(--surface)', color: 'var(--text-2)', border: '1px solid var(--border)' }}
                  >
                    Excluded
                  </button>
                  <button
                    type="button"
                    onClick={() => setForm(f => ({ ...f, gstIncluded: true, gstRate: 5 }))}
                    className="flex-1 py-2 rounded-md text-[12px] font-semibold"
                    style={form.gstIncluded
                      ? { background: 'var(--text-primary)', color: 'var(--invert-text, #fff)' }
                      : { background: 'var(--surface)', color: 'var(--text-2)', border: '1px solid var(--border)' }}
                  >
                    Included
                  </button>
                </div>
                {!form.gstIncluded && <div className="flex gap-1.5 mt-1.5">
                  {EXCLUDED_GST.map(rate => {
                    const active = Number(form.gstRate) === rate
                    return (
                      <button
                        key={rate}
                        type="button"
                        onClick={() => setForm(f => ({ ...f, gstRate: rate }))}
                        className="flex-1 py-2 rounded-md text-[12px] font-semibold transition-colors"
                        style={active
                          ? { background: 'var(--text-primary)', color: 'var(--invert-text, #fff)' }
                          : { background: 'var(--surface)', color: 'var(--text-2)', border: '1px solid var(--border)' }}
                      >
                        {rate}%
                      </button>
                    )
                  })}
                </div>}
              </Field>

              <div
                className="rounded-xl px-3.5 py-3 grid grid-cols-3 gap-2"
                style={{ background: 'var(--surface)', border: '1px solid var(--border)' }}
              >
                <div>
                  <p className="text-[10.5px] text-fg-muted mb-0.5">Base</p>
                  <p className="text-[13px] font-semibold text-fg">{inr.format(preview.price)}</p>
                </div>
                <div>
                  <p className="text-[10.5px] text-fg-muted mb-0.5">GST</p>
                  <p className="text-[13px] font-semibold text-fg">{inr.format(preview.tax)}</p>
                </div>
                <div>
                  <p className="text-[10.5px] text-fg-muted mb-0.5">Client pays</p>
                  <p className="text-[13px] font-semibold text-fg">{inr.format(preview.total)}</p>
                </div>
              </div>

              {formError && <p className="text-[13px]" style={{ color: 'var(--danger)' }}>{formError}</p>}
            </div>

            <div className="px-5 py-4 flex gap-2" style={{ borderTop: '1px solid var(--border)' }}>
              <button type="button" onClick={close} className="btn-ghost flex-1 py-2.5 rounded-xl text-sm font-semibold">
                Cancel
              </button>
              <button disabled={saving} className="btn-primary flex-[1.4] py-2.5 rounded-xl text-sm font-semibold">
                {saving ? 'Saving…' : editing ? 'Save changes' : 'Save service'}
              </button>
            </div>
          </form>
        </div>
      )}
    </div>
  )
}
