import { useEffect, useMemo, useState } from 'react'
import { Plus, Search, Trash2 } from 'lucide-react'
import { del, get, post } from '../../lib/api'
import DataTable from '../../components/ui/DataTable'

const licenseTone = {
  basic: { bg: 'rgba(138,138,135,0.14)', color: 'var(--ink-subtle)' },
  pro: { bg: 'rgba(6,118,71,0.12)', color: 'var(--success)' },
  plus: { bg: 'rgba(10,10,10,0.08)', color: 'var(--text-primary)' },
}

const emptyForm = { tenantId: '', name: '', city: '', address: '', phone: '' }

function fmtRenewal(value) {
  if (!value) return '—'
  return new Date(value).toLocaleDateString('en-IN', { month: 'long', year: 'numeric' })
}

export default function StoresArchive() {
  const [rows, setRows] = useState(null)
  const [query, setQuery] = useState('')
  const [error, setError] = useState('')
  const [showAdd, setShowAdd] = useState(false)
  const [form, setForm] = useState(emptyForm)
  const [formError, setFormError] = useState('')
  const [saving, setSaving] = useState(false)

  const load = () => {
    get('/salons?includeInactive=false')
      .then(setRows)
      .catch(e => setError(e.message))
  }

  useEffect(() => { load() }, [])

  const businesses = useMemo(() => {
    const map = new Map()
    for (const salon of rows || []) {
      if (salon.tenantId && !map.has(salon.tenantId)) {
        map.set(salon.tenantId, salon.businessName || salon.name)
      }
    }
    return [...map.entries()].map(([id, name]) => ({ id, name }))
  }, [rows])

  const stores = useMemo(() => {
    const list = (rows || []).filter(s => s.status === 'active')
    const q = query.trim().toLowerCase()
    if (!q) return list
    return list.filter(s => {
      const name = (s.name || '').toLowerCase()
      const biz = (s.businessName || '').toLowerCase()
      const city = (s.city || '').toLowerCase()
      return name.includes(q) || biz.includes(q) || city.includes(q)
    })
  }, [rows, query])

  const removeStore = async (s) => {
    if (!window.confirm(`Remove “${s.name}” from the archive? It will be deactivated.`)) return
    setError('')
    try {
      await del(`/salons/${s.id}`)
      setRows(list => (list || []).map(row => row.id === s.id ? { ...row, status: 'inactive' } : row))
    } catch (e) {
      setError(e.message)
    }
  }

  const addStore = async (e) => {
    e.preventDefault()
    setFormError('')
    if (!form.tenantId || !form.name.trim() || !form.city.trim() || !form.address.trim() || !/^\d{10}$/.test(form.phone)) {
      setFormError('Pick a business and enter the store name, city, address, and 10-digit phone.')
      return
    }
    setSaving(true)
    try {
      await post('/salons', {
        tenantId: form.tenantId,
        name: form.name.trim(),
        city: form.city.trim(),
        address: form.address.trim(),
        phone: form.phone,
      })
      setForm(emptyForm)
      setShowAdd(false)
      load()
    } catch (err) {
      setFormError(err.message)
    } finally {
      setSaving(false)
    }
  }

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 className="type-h2 text-fg">Store archive</h2>
          <p className="type-body text-fg-2 mt-1">Search by store name or city.</p>
        </div>
        <button type="button" className="btn-primary px-3 py-2 rounded-xl text-sm inline-flex items-center gap-1.5" onClick={() => setShowAdd(v => !v)}>
          <Plus size={14} /> Add store
        </button>
      </div>

      {showAdd && (
        <form onSubmit={addStore} className="rounded-2xl p-4 space-y-3" style={{ background: 'var(--card-bg)', border: '1px solid var(--card-border)' }}>
          <p className="text-sm font-semibold text-fg">Add a store to a client business</p>
          <select className="input-field text-sm" value={form.tenantId} onChange={e => setForm(f => ({ ...f, tenantId: e.target.value }))}>
            <option value="">Pick a business</option>
            {businesses.map(b => <option key={b.id} value={b.id}>{b.name}</option>)}
          </select>
          <input className="input-field text-sm" placeholder="Store name" value={form.name} onChange={e => setForm(f => ({ ...f, name: e.target.value }))} />
          <input className="input-field text-sm" placeholder="City" value={form.city} onChange={e => setForm(f => ({ ...f, city: e.target.value }))} />
          <input className="input-field text-sm" placeholder="Address" value={form.address} onChange={e => setForm(f => ({ ...f, address: e.target.value }))} />
          <input className="input-field text-sm" placeholder="10-digit phone" value={form.phone} onChange={e => setForm(f => ({ ...f, phone: e.target.value.replace(/\D/g, '').slice(0, 10) }))} />
          {formError && <p className="text-sm" style={{ color: 'var(--danger)' }}>{formError}</p>}
          <button disabled={saving} className="btn-primary px-3 py-2 rounded-xl text-sm">{saving ? 'Saving…' : 'Save store'}</button>
        </form>
      )}

      <div className="relative">
        <Search size={16} className="absolute left-4 top-1/2 -translate-y-1/2" style={{ color: 'var(--text-muted)' }} />
        <input
          value={query}
          onChange={e => setQuery(e.target.value)}
          placeholder="Store name or city…"
          className="input-field pl-11 text-[15px]"
          style={{ minHeight: 52, borderRadius: 14 }}
        />
      </div>

      {error && (
        <p role="alert" className="text-[13px] rounded-xl px-3 py-2.5" style={{ color: 'var(--danger)', background: 'var(--danger-soft)' }}>
          {error}
        </p>
      )}

      <DataTable
        loading={!rows && !error}
        rows={stores}
        keyField="id"
        empty="No store matches that name."
        columns={[
          {
            key: 'store',
            label: 'Store',
            render: s => (
              <div>
                <p className="font-semibold text-fg">{s.name}</p>
                <p className="text-fg-muted text-xs">{[s.businessName, s.address, s.city].filter(Boolean).join(' · ') || '—'}</p>
              </div>
            ),
          },
          {
            key: 'license',
            label: 'License',
            render: s => {
              const plan = (s.licensePlan || 'basic').toLowerCase()
              const tone = licenseTone[plan] || licenseTone.basic
              return <span className="badge capitalize" style={{ background: tone.bg, color: tone.color }}>{plan}</span>
            },
          },
          { key: 'staff', label: 'Staff', render: s => s.staff ?? 0 },
          {
            key: 'status',
            label: 'Status',
            render: s => (
              <span
                className="badge capitalize"
                style={s.status === 'active'
                  ? { background: 'var(--success-soft)', color: 'var(--success)' }
                  : { background: 'var(--surface)', color: 'var(--text-muted)' }}
              >
                {s.status}
              </span>
            ),
          },
          { key: 'renewal', label: 'Renewal', render: s => fmtRenewal(s.renewalAt) },
          {
            key: 'actions',
            label: '',
            align: 'right',
            render: s => (
              <button
                type="button"
                title={`Remove ${s.name}`}
                onClick={e => { e.stopPropagation(); removeStore(s) }}
                className="inline-flex items-center gap-1 px-2 py-1 rounded-lg text-[12px] font-medium"
                style={{ color: 'var(--danger)' }}
              >
                <Trash2 size={13} /> Remove
              </button>
            ),
          },
        ]}
      />
    </div>
  )
}
