import { useCallback, useEffect, useMemo, useState } from 'react'
import { Plus, X } from 'lucide-react'
import { get, patch, post } from '../../lib/api'
import { useAuth } from '../../store/auth'
import DataTable from '../../components/ui/DataTable'
import { SalonPicker, inr, useDeskSalon } from './useDeskSalon.jsx'

const empty = { fullName: '', phone: '', email: '', notes: '', dateOfBirth: '', allergies: '', preferences: '' }
const when = value => value ? new Date(value).toLocaleString('en-IN', { day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' }) : '—'
const day = value => value ? new Date(value).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' }) : '—'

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

export default function CustomersPage() {
  const desk = useDeskSalon()
  const role = useAuth(s => s.user?.role)
  const canShare = ['admin', 'manager', 'platform_admin'].includes(role)
  const [rows, setRows] = useState(null)
  const [error, setError] = useState('')
  const [formError, setFormError] = useState('')
  const [open, setOpen] = useState(false)
  const [form, setForm] = useState(empty)
  const [saving, setSaving] = useState(false)
  const [filter, setFilter] = useState('all')
  const [file, setFile] = useState(null)
  const [visits, setVisits] = useState(null)

  const load = useCallback(() => {
    if (!desk.salonId) return
    setError('')
    get(`/customers?salonId=${desk.salonId}`).then(setRows).catch(e => setError(e.message))
  }, [desk.salonId])
  useEffect(load, [load])

  const shown = useMemo(() => {
    const list = rows || []
    const filtered = list.filter(row => {
      if (filter === 'birthday') return row.birthdaySoon
      if (filter === 'due') return row.dueBack
      if (filter === 'recent') return row.daysSinceVisit != null && row.daysSinceVisit <= 7
      return true
    })
    return filtered.sort((a, b) => {
      const rank = row => row.birthdaySoon ? 0 : row.dueBack ? 1 : 2
      return rank(a) - rank(b) || (a.daysSinceVisit ?? 999) - (b.daysSinceVisit ?? 999)
    })
  }, [rows, filter])

  const save = async (e) => {
    e.preventDefault()
    setSaving(true)
    setFormError('')
    try {
      await post('/customers', {
        salonId: desk.salonId,
        fullName: form.fullName.trim(),
        phone: form.phone || null,
        email: form.email || null,
        notes: form.notes || null,
        dateOfBirth: form.dateOfBirth || null,
        allergies: form.allergies.trim() || null,
        preferences: form.preferences.trim() || null,
      })
      setOpen(false)
      setForm(empty)
      load()
    } catch (err) {
      setFormError(err.message)
    } finally {
      setSaving(false)
    }
  }

  const openFile = async (row) => {
    setFile({ ...row, dateOfBirth: row.dateOfBirth || '' })
    setVisits(null)
    try {
      setVisits(await get(`/customers/${row.id}/visits`))
    } catch (err) {
      setError(err.message)
    }
  }

  const saveFile = async (e) => {
    e.preventDefault()
    setSaving(true)
    try {
      const saved = await patch(`/customers/${file.id}`, {
        notes: file.notes || null,
        shareAcrossBranches: file.shareAcrossBranches !== false,
        dateOfBirth: file.dateOfBirth || null,
        allergies: file.allergies || null,
        preferences: file.preferences || null,
      })
      setFile(current => ({ ...current, ...saved, dateOfBirth: saved.dateOfBirth || '' }))
      load()
    } catch (err) {
      setError(err.message)
    } finally {
      setSaving(false)
    }
  }

  return (
    <div className="space-y-4">
      <p className="text-[13px] text-fg-muted">Guest profiles for this salon. Allergies, preferences, and visit history stay on the customer. Search before you add someone so the same phone is not created twice.</p>
      <div className="flex flex-wrap items-center gap-2">
        <SalonPicker {...desk} />
        {['all', 'recent', 'due', 'birthday'].map(key => (
          <button key={key} onClick={() => setFilter(key)}
            className={`px-3 py-1.5 rounded-lg text-sm capitalize ${filter === key ? 'bg-violet-600 text-white' : 'glass text-fg-2'}`}>
            {key === 'due' ? 'Due back' : key === 'recent' ? 'Seen this week' : key === 'birthday' ? 'Birthday soon' : 'All'}
          </button>
        ))}
        <button onClick={() => {
          setFormError('')
          setForm({ ...empty })
          setOpen(true)
        }} disabled={!desk.salonId} className="btn-primary ml-auto px-3 py-2 rounded-xl text-sm inline-flex items-center gap-1.5">
          <Plus size={15} /> Add customer
        </button>
      </div>
      {error && <p className="text-sm" style={{ color: 'var(--danger)' }}>{error}</p>}
      <DataTable
        loading={rows === null}
        rows={shown}
        keyField="id"
        onRowClick={openFile}
        empty="No customers in this view."
        columns={[
          {
            key: 'fullName',
            label: 'Name',
            render: row => (
              <div>
                <p className="text-fg font-semibold">{row.fullName}</p>
                {row.email && <p className="text-[12px] text-fg-muted">{row.email}</p>}
              </div>
            ),
          },
          { key: 'phone', label: 'Phone', render: row => row.phone || 'No phone' },
          { key: 'visits', label: 'Visits', align: 'right' },
          { key: 'loyaltyPoints', label: 'Points', align: 'right' },
          { key: 'walletBalance', label: 'Wallet', align: 'right', render: row => inr.format(row.walletBalance || 0) },
          {
            key: 'lastVisit',
            label: 'Last visit',
            render: row => row.daysSinceVisit == null
              ? 'No completed visit'
              : `${row.daysSinceVisit} ${row.daysSinceVisit === 1 ? 'day' : 'days'} ago`,
          },
          {
            key: 'flags',
            label: 'Flags',
            render: row => (
              <div className="flex flex-wrap gap-1">
                {row.birthdaySoon && <span className="text-[11px] px-2 py-0.5 rounded-md" style={{ background: 'var(--gold-soft)', color: 'var(--gold-text)' }}>Birthday in {row.daysUntilBirthday}d</span>}
                {row.dueBack && <span className="text-[11px] px-2 py-0.5 rounded-md" style={{ background: 'var(--danger-soft)', color: 'var(--danger)' }}>Due back</span>}
                {row.allergies && <span className="text-[11px] px-2 py-0.5 rounded-md" style={{ background: 'var(--warning-soft)', color: 'var(--warning)' }}>Allergy</span>}
              </div>
            ),
          },
          { key: 'usualStaff', label: 'Usual stylist', render: row => row.usualStaff || 'Not yet' },
        ]}
      />

      {open && (
        <div
          className="fixed inset-0 z-50 bg-black/50 backdrop-blur-[2px] flex items-end sm:items-center justify-center p-0 sm:p-4"
          onClick={() => setOpen(false)}
        >
          <form
            onSubmit={save}
            onClick={e => e.stopPropagation()}
            className="w-full sm:max-w-[480px] rounded-t-2xl sm:rounded-2xl overflow-hidden flex flex-col max-h-[92vh]"
            style={{ background: 'var(--card-bg)', border: '1px solid var(--card-border)', boxShadow: '0 24px 64px rgba(0,0,0,0.28)' }}
          >
            <div className="flex items-start justify-between gap-3 px-5 pt-5 pb-3" style={{ borderBottom: '1px solid var(--border)' }}>
              <div>
                <p className="text-[16px] font-semibold text-fg leading-tight">New customer</p>
                <p className="text-[12px] text-fg-muted mt-1">Contact details and care notes for the desk</p>
              </div>
              <button type="button" aria-label="Close" className="btn-icon-close mt-0.5" onClick={() => setOpen(false)}>
                <X size={17} strokeWidth={2.25} />
              </button>
            </div>

            <div className="px-5 py-4 space-y-5 overflow-y-auto flex-1">
              <section className="space-y-3">
                <p className="text-[12px] font-semibold text-fg-muted uppercase tracking-wide">Contact</p>
                <Field label="Full name">
                  <input
                    required
                    autoFocus
                    className="input-field text-sm"
                    placeholder="e.g. Priya Sharma"
                    value={form.fullName}
                    onChange={e => setForm(f => ({ ...f, fullName: e.target.value }))}
                  />
                </Field>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                  <Field label="Phone" hint="10 digits">
                    <input
                      required
                      className="input-field text-sm"
                      inputMode="numeric"
                      placeholder="98765 43210"
                      value={form.phone}
                      onChange={e => setForm(f => ({ ...f, phone: e.target.value.replace(/\D/g, '').slice(0, 10) }))}
                    />
                  </Field>
                  <Field label="Email" hint="optional">
                    <input
                      type="email"
                      className="input-field text-sm"
                      placeholder="name@email.com"
                      value={form.email}
                      onChange={e => setForm(f => ({ ...f, email: e.target.value }))}
                    />
                  </Field>
                </div>
                <Field label="Date of birth" hint="optional">
                  <input
                    type="date"
                    className="input-field text-sm"
                    value={form.dateOfBirth}
                    onChange={e => setForm(f => ({ ...f, dateOfBirth: e.target.value }))}
                  />
                </Field>
              </section>

              <section className="space-y-3 pt-1" style={{ borderTop: '1px solid var(--border)' }}>
                <p className="text-[12px] font-semibold text-fg-muted uppercase tracking-wide pt-3">Care notes</p>
                <Field label="Allergies" hint="optional">
                  <textarea
                    className="input-field text-sm min-h-[72px] resize-y"
                    placeholder="e.g. Sensitive to ammonia colour"
                    value={form.allergies}
                    onChange={e => setForm(f => ({ ...f, allergies: e.target.value }))}
                  />
                </Field>
                <Field label="Preferences" hint="optional">
                  <textarea
                    className="input-field text-sm min-h-[72px] resize-y"
                    placeholder="How they like their service"
                    value={form.preferences}
                    onChange={e => setForm(f => ({ ...f, preferences: e.target.value }))}
                  />
                </Field>
                <Field label="Notes" hint="optional">
                  <textarea
                    className="input-field text-sm min-h-[72px] resize-y"
                    placeholder="Anything else the team should know"
                    value={form.notes}
                    onChange={e => setForm(f => ({ ...f, notes: e.target.value }))}
                  />
                </Field>
              </section>

              {formError && <p className="text-[13px]" style={{ color: 'var(--danger)' }}>{formError}</p>}
            </div>

            <div className="px-5 py-4 flex gap-2" style={{ borderTop: '1px solid var(--border)' }}>
              <button type="button" onClick={() => setOpen(false)} className="btn-ghost flex-1 py-2.5 rounded-xl text-sm font-semibold">
                Cancel
              </button>
              <button disabled={saving} className="btn-primary flex-[1.4] py-2.5 rounded-xl text-sm font-semibold">
                {saving ? 'Saving…' : 'Save customer'}
              </button>
            </div>
          </form>
        </div>
      )}

      {file && (
        <div className="fixed inset-0 z-50 bg-black/50 flex items-center justify-center p-4" onClick={() => setFile(null)}>
          <form onSubmit={saveFile} onClick={e => e.stopPropagation()} className="glass-card rounded-2xl p-5 w-full max-w-lg space-y-3 max-h-[85vh] overflow-auto">
            <div className="flex justify-between gap-3">
              <div>
                <p className="font-semibold text-fg">{file.fullName}</p>
                <p className="text-[12.5px] text-fg-muted">{file.phone}{file.email ? ` · ${file.email}` : ''}</p>
              </div>
              <button type="button" aria-label="Close" className="btn-icon-close" onClick={() => setFile(null)}><X size={17} strokeWidth={2.25} /></button>
            </div>
            <div className="grid grid-cols-2 gap-2 text-[12.5px] text-fg-2">
              <p>First visit<br /><span className="text-fg">{day(file.firstVisitAt)}</span></p>
              <p>Last completed<br /><span className="text-fg">{day(file.lastVisitAt)}</span></p>
              <p>Next booking<br /><span className="text-fg">{day(file.nextVisitAt)}</span></p>
              <p>Usual stylist<br /><span className="text-fg">{file.usualStaff || 'Not yet'}</span></p>
            </div>
            {canShare && (
              <label className="flex items-center gap-2 text-sm text-fg-2">
                <input type="checkbox" checked={file.shareAcrossBranches !== false}
                  onChange={e => setFile(current => ({ ...current, shareAcrossBranches: e.target.checked }))} />
                Share this customer with other branches
              </label>
            )}
            <label className="block text-[12px] text-fg-muted">Date of birth
              <input type="date" className="input-field text-sm mt-1" value={file.dateOfBirth || ''} onChange={e => setFile(f => ({ ...f, dateOfBirth: e.target.value }))} />
            </label>
            <label className="block text-[12px] text-fg-muted">Allergies
              <textarea className="input-field text-sm mt-1 min-h-[64px]" value={file.allergies || ''} onChange={e => setFile(f => ({ ...f, allergies: e.target.value }))} />
            </label>
            <label className="block text-[12px] text-fg-muted">How they like their service
              <textarea className="input-field text-sm mt-1 min-h-[64px]" value={file.preferences || ''} onChange={e => setFile(f => ({ ...f, preferences: e.target.value }))} />
            </label>
            <label className="block text-[12px] text-fg-muted">Notes (optional)
              <textarea className="input-field text-sm mt-1 min-h-[64px]" value={file.notes || ''} onChange={e => setFile(f => ({ ...f, notes: e.target.value }))} />
            </label>
            <button disabled={saving} className="btn-primary px-3 py-2 rounded-xl text-sm">Save file</button>
            <p className="text-[13px] font-semibold text-fg pt-2">Every visit, from the first</p>
            <DataTable
              rows={visits || []}
              keyField="id"
              empty="No visits yet."
              loading={visits === null}
              columns={[
                { key: 'serviceName', label: 'Service' },
                {
                  key: 'when',
                  label: 'When',
                  render: visit => when(visit.startsAt),
                },
                { key: 'staffName', label: 'Staff', render: visit => visit.staffName || 'Unassigned' },
                { key: 'status', label: 'Status', render: visit => visit.status.replaceAll('_', ' ') },
                { key: 'price', label: 'Price', align: 'right', render: visit => inr.format(visit.price) },
              ]}
            />
          </form>
        </div>
      )}
    </div>
  )
}
