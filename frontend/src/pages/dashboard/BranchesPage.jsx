import { useCallback, useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { motion } from 'framer-motion'
import { Plus, X, Loader2, Power, LayoutDashboard } from 'lucide-react'
import { del, get, patch, post } from '../../lib/api'
import { deskPath } from '../../lib/paths'
import CitySelect from '../../components/ui/CitySelect'
import DataTable from '../../components/ui/DataTable'
import { useAuth } from '../../store/auth'
import StoresArchive from './StoresArchive'

const emptyForm = { name: '', city: '', address: '', phone: '' }
const inr = new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR', maximumFractionDigits: 0 })

export default function BranchesPage() {
  const user = useAuth(s => s.user)
  const bootstrap = useAuth(s => s.bootstrap)
  const setSalon = useAuth(s => s.setSalon)
  const navigate = useNavigate()
  const isOwner = user?.role === 'platform_admin'
  const isSuper = user?.role === 'super_admin'
  const [branches, setBranches] = useState(null)
  const [loadError, setLoadError] = useState('')
  const [showModal, setShowModal] = useState(false)
  const [form, setForm] = useState(emptyForm)
  const [errors, setErrors] = useState({})
  const [formError, setFormError] = useState('')
  const [saving, setSaving] = useState(false)

  const load = useCallback(() => {
    setLoadError('')
    get('/salons').then(setBranches).catch(e => setLoadError(e.message))
  }, [])
  useEffect(load, [load])

  const validate = () => {
    const e = {}
    if (!form.name.trim()) e.name = 'Required'
    if (!form.city.trim()) e.city = 'Required'
    if (!form.address.trim()) e.address = 'Required'
    if (!form.phone.trim()) e.phone = 'Required'
    else if (!/^\d{10}$/.test(form.phone)) e.phone = 'Enter a 10-digit number'
    return e
  }

  const close = () => { setShowModal(false); setErrors({}); setFormError(''); setForm(emptyForm) }

  const handleAdd = async (e) => {
    e.preventDefault()
    const errs = validate()
    setErrors(errs)
    if (Object.keys(errs).length) return
    setSaving(true); setFormError('')
    try {
      const created = await post('/salons', form)
      setBranches(b => [...(b || []), created])
      close()
      bootstrap()
    } catch (err) {
      setFormError(err.message); setErrors(err.fields || {})
    } finally {
      setSaving(false)
    }
  }

  const toggleStatus = async (b) => {
    try {
      const updated = b.status === 'active'
        ? (await del(`/salons/${b.id}`), { ...b, status: 'inactive' })
        : await patch(`/salons/${b.id}`, { status: 'active' })
      setBranches(list => list.map(x => x.id === b.id ? { ...x, ...updated } : x))
    } catch (err) {
      setLoadError(err.message)
    }
  }

  if (isOwner) return <StoresArchive />

  if (!branches && !loadError) {
    return <div className="grid md:grid-cols-2 xl:grid-cols-3 gap-4">{[0, 1, 2].map(i => <div key={i} className="glass rounded-2xl h-44 animate-pulse" />)}</div>
  }

  const list = branches || []
  const showRevenue = list.some(b => b.revenue !== null && b.revenue !== undefined)
  const totalRevenue = list.reduce((s, b) => s + (b.revenue || 0), 0)
  const totalStaff = list.reduce((s, b) => s + b.staff, 0)

  return (
    <div className="space-y-6">
      <p className="text-[13px] text-fg-muted">Each branch is one salon. Bookings, bills, staff, and stock belong to that branch and are not shared with the others.</p>
      {loadError && (
        <div role="alert" className="rounded-xl px-4 py-3 text-sm flex items-center justify-between" style={{ background: 'var(--danger-soft)', color: 'var(--danger)' }}>
          {loadError} <button onClick={load} className="underline">Retry</button>
        </div>
      )}
      <div className="flex items-center justify-between flex-wrap gap-4">
        <div className="flex gap-4 flex-wrap">
          {[
            { label: 'Branches', value: list.length },
            { label: 'Team', value: totalStaff },
            ...(showRevenue ? [{ label: 'Revenue', value: inr.format(totalRevenue) }] : []),
          ].map(s => (
            <div key={s.label} className="glass rounded-xl px-6 py-3.5 min-w-[140px] sm:min-w-[160px]">
              <p className="text-xl font-black text-fg">{s.value}</p>
              <p className="text-fg-muted text-xs">{s.label}</p>
            </div>
          ))}
        </div>
        {isSuper && (user.branchLimit == null || list.length < user.branchLimit) && (
          <button
            type="button"
            onClick={() => setShowModal(true)}
            className="btn-primary px-3.5 py-2 rounded-xl text-[13px] inline-flex items-center gap-1.5"
          >
            <Plus size={15} /> Add branch
          </button>
        )}
      </div>

      <DataTable
        loading={branches === null}
        rows={list}
        keyField="id"
        empty="No branches yet."
        columns={[
          {
            key: 'name',
            label: 'Name',
            render: b => (
              <div className={b.status !== 'active' ? 'opacity-60' : undefined}>
                <p className="font-bold text-fg">{b.name}</p>
                {b.address && <p className="text-[12px] text-fg-muted truncate">{b.address}</p>}
              </div>
            ),
          },
          { key: 'city', label: 'City' },
          { key: 'phone', label: 'Phone', render: b => b.phone || '—' },
          { key: 'staff', label: 'Team', align: 'right' },
          { key: 'appointments', label: 'Appts', align: 'right' },
          ...(showRevenue ? [{
            key: 'revenue',
            label: 'Revenue',
            align: 'right',
            render: b => inr.format(b.revenue || 0),
          }] : []),
          {
            key: 'status',
            label: 'Status',
            render: b => (
              <span className="text-xs px-2 py-1 rounded-full capitalize"
                style={b.status === 'active' ? { background: 'var(--success-soft)', color: 'var(--success)' } : { background: 'var(--surface)', color: 'var(--text-muted)' }}>
                {b.status}
              </span>
            ),
          },
          {
            key: 'actions',
            label: 'Actions',
            render: b => (
              <div className="flex flex-wrap gap-2" onClick={e => e.stopPropagation()}>
                <button
                  type="button"
                  onClick={() => { setSalon(b.id); navigate(deskPath(user)) }}
                  className="btn-ghost text-[12px] px-2 py-1 rounded-lg inline-flex items-center gap-1"
                >
                  <LayoutDashboard size={12} /> Dashboard
                </button>
                {isOwner && (
                  <button type="button" onClick={() => toggleStatus(b)} className="btn-ghost text-[12px] px-2 py-1 rounded-lg inline-flex items-center gap-1">
                    <Power size={12} /> {b.status === 'active' ? 'Deactivate' : 'Reactivate'}
                  </button>
                )}
              </div>
            ),
          },
        ]}
      />

      {showModal && (
        <div className="fixed inset-0 bg-black/60 backdrop-blur-sm z-50 flex items-center justify-center p-4" role="dialog" aria-modal="true">
          <motion.div initial={{ opacity: 0, scale: 0.95 }} animate={{ opacity: 1, scale: 1 }}
            className="rounded-2xl p-6 w-full max-w-md" style={{ background: 'var(--panel)', border: '1px solid var(--border)' }}>
            <div className="flex items-center justify-between mb-6">
              <h2 className="text-lg font-bold text-fg">Add branch</h2>
              <button type="button" onClick={close} className="btn-icon-close" aria-label="Close"><X size={17} strokeWidth={2.25} /></button>
            </div>
            <form onSubmit={handleAdd} className="space-y-4" noValidate>
              {formError && <p className="text-sm" style={{ color: 'var(--danger)' }}>{formError}</p>}
              {[
                { key: 'name', label: 'Branch name', placeholder: 'e.g. Glow Salon - Juhu' },
                { key: 'address', label: 'Address', placeholder: 'Full address' },
              ].map(f => (
                <div key={f.key}>
                  <label className="text-sm text-fg-2 block mb-1" htmlFor={`b-${f.key}`}>{f.label}</label>
                  <input id={`b-${f.key}`} value={form[f.key]} onChange={e => setForm({ ...form, [f.key]: e.target.value })}
                    placeholder={f.placeholder} className={`input-field text-sm ${errors[f.key] ? 'input-error' : ''}`} />
                  {errors[f.key] && <p className="text-xs mt-1" style={{ color: 'var(--danger)' }}>{errors[f.key]}</p>}
                </div>
              ))}
              <div>
                <label className="text-sm text-fg-2 block mb-1">City</label>
                <CitySelect value={form.city} onChange={city => setForm({ ...form, city })} />
                {errors.city && <p className="text-xs mt-1" style={{ color: 'var(--danger)' }}>{errors.city}</p>}
              </div>
              <div>
                <label className="text-sm text-fg-2 block mb-1" htmlFor="b-phone">Phone</label>
                <input id="b-phone" inputMode="numeric" value={form.phone} placeholder="10-digit number"
                  onChange={e => setForm({ ...form, phone: e.target.value.replace(/\D/g, '').slice(0, 10) })}
                  className={`input-field text-sm ${errors.phone ? 'input-error' : ''}`} />
                {errors.phone && <p className="text-xs mt-1" style={{ color: 'var(--danger)' }}>{errors.phone}</p>}
              </div>
              <div className="flex gap-3 pt-2">
                <button type="button" onClick={close} className="flex-1 btn-ghost py-2.5 rounded-xl text-sm font-medium">Cancel</button>
                <button type="submit" disabled={saving} className="flex-1 btn-primary py-2.5 rounded-xl text-sm font-medium flex items-center justify-center gap-2">
                  {saving && <Loader2 size={15} className="animate-spin" />} Add branch
                </button>
              </div>
            </form>
          </motion.div>
        </div>
      )}
    </div>
  )
}
