import { useCallback, useEffect, useState } from 'react'
import { Loader2, Plus, X } from 'lucide-react'
import { del, download, get, patch, post, put } from '../../lib/api'
import DataTable from '../../components/ui/DataTable'
import SearchSelect from '../../components/ui/SearchSelect'
import { ROLE_LABELS, useAuth } from '../../store/auth'
import { SalonPicker, inr, useDeskSalon } from './useDeskSalon.jsx'

const DAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']
const emptyInvite = { fullName: '', email: '', phone: '', jobTitle: '', role: 'staff' }

function monthKey() {
  const now = new Date()
  return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}`
}

export default function StaffPage() {
  const role = useAuth(s => s.user?.role)
  const homeOn = useAuth(s => s.user?.featureFlags?.homeService) !== false
  const canEdit = ['super_admin', 'admin', 'manager', 'employee'].includes(role)
  const canManage = ['platform_admin', 'super_admin', 'admin', 'manager'].includes(role)
  const roleChoices = (
    {
      platform_admin: ['staff', 'employee'],
      super_admin: ['staff', 'employee'],
      admin: ['staff', 'employee'],
      manager: ['staff', 'employee'],
    }[role] || []
  )
  const desk = useDeskSalon()
  const [rows, setRows] = useState(null)
  const [services, setServices] = useState([])
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [leaveDay, setLeaveDay] = useState('')
  const [selectedId, setSelectedId] = useState(null)
  const [open, setOpen] = useState(false)
  const [form, setForm] = useState(emptyInvite)
  const [fieldErrors, setFieldErrors] = useState({})
  const [saving, setSaving] = useState(false)

  const load = useCallback(() => {
    if (!desk.salonId) return
    get(`/staff?salonId=${desk.salonId}`).then(setRows).catch(e => setError(e.message))
    get(`/services?salonId=${desk.salonId}`).then(setServices).catch(() => setServices([]))
  }, [desk.salonId])
  useEffect(load, [load])

  const savePlan = async (person, extra) => {
    try {
      await patch(`/staff/${person.userId}?salonId=${desk.salonId}`, extra)
      load()
    } catch (err) {
      setError(err.message)
    }
  }

  const saveShift = async (person, weekday, startTime, endTime) => {
    const clip = value => String(value).slice(0, 5)
    const shifts = (person.shifts || []).filter(s => s.weekday !== weekday)
    if (startTime && endTime) shifts.push({ weekday, startTime: clip(startTime), endTime: clip(endTime) })
    try {
      await put(`/staff/${person.userId}/shifts`, { salonId: desk.salonId, shifts })
      load()
    } catch (err) {
      setError(err.message)
    }
  }

  const saveBreak = async (person, weekday, startTime, endTime) => {
    const clip = value => String(value).slice(0, 5)
    const breaks = (person.breaks || []).filter(s => s.weekday !== weekday)
    if (startTime && endTime) breaks.push({ weekday, startTime: clip(startTime), endTime: clip(endTime) })
    try {
      await put(`/staff/${person.userId}/breaks`, { salonId: desk.salonId, breaks })
      load()
    } catch (err) {
      setError(err.message)
    }
  }

  const saveSkills = async (person, serviceIds) => {
    try {
      await put(`/staff/${person.userId}/skills`, { salonId: desk.salonId, serviceIds })
      load()
    } catch (err) {
      setError(err.message)
    }
  }

  const addLeave = async (person) => {
    if (!leaveDay) return
    try {
      await post(`/staff/${person.userId}/leave`, { salonId: desk.salonId, day: leaveDay })
      setLeaveDay('')
      load()
    } catch (err) {
      setError(err.message)
    }
  }

  const payMonth = async (person) => {
    try {
      await post(`/staff/${person.userId}/payout`, { salonId: desk.salonId, month: monthKey() })
      load()
    } catch (err) {
      setError(err.message)
    }
  }

  const inviteStaff = async (e) => {
    e.preventDefault()
    const errs = {}
    if (!form.fullName.trim()) errs.fullName = 'Required'
    if (!/\S+@\S+\.\S+/.test(form.email)) errs.email = 'Enter a valid email'
    if (form.phone && !/^\d{10}$/.test(form.phone)) errs.phone = 'Enter a 10-digit number'
    if (!desk.salonId) errs.salon = 'Pick a salon first'
    setFieldErrors(errs)
    if (Object.keys(errs).length) return
    setSaving(true)
    setError('')
    try {
      const created = await post('/users', {
        fullName: form.fullName.trim(),
        email: form.email.trim(),
        phone: form.phone || null,
        role: form.role,
        jobTitle: form.jobTitle.trim() || null,
        salonIds: [desk.salonId],
      })
      setOpen(false)
      setForm(emptyInvite)
      setFieldErrors({})
      setNotice(`Invite sent to ${created.email}`)
      setTimeout(() => setNotice(''), 3500)
      load()
    } catch (err) {
      setFieldErrors(err.code === 'email_taken' ? { email: err.message } : (err.fields || {}))
      setError(err.message)
    } finally {
      setSaving(false)
    }
  }

  const people = rows || []
  const person = people.find(p => p.userId === selectedId) || null

  return (
    <div className="space-y-5">
      <p className="text-[13px] text-fg-muted">People who do the work, and how they are paid. Tick Available for home so they appear on a home booking. Commission is counted from paid service and product lines on bills.</p>
      <div className="flex flex-wrap items-center gap-3">
        <SalonPicker {...desk} />
        {canManage && (
          <button
            type="button"
            disabled={!desk.salonId}
            onClick={() => {
              setForm({ ...emptyInvite, role: roleChoices[0] || 'staff' })
              setFieldErrors({})
              setError('')
              setOpen(true)
            }}
            className="btn-primary ml-auto px-3 py-2 rounded-xl text-sm inline-flex items-center gap-1.5"
          >
            <Plus size={15} /> Add staff
          </button>
        )}
      </div>
      {error && <p className="text-sm" style={{ color: 'var(--danger)' }}>{error}</p>}
      {notice && <p className="text-sm text-fg-2">{notice}</p>}
      <DataTable
        loading={rows === null}
        rows={people}
        keyField="userId"
        empty="No staff assigned to this salon yet."
        onRowClick={row => setSelectedId(row.userId)}
        columns={[
          {
            key: 'fullName',
            label: 'Name',
            render: row => (
              <div>
                <p className="text-fg font-semibold">{row.fullName}</p>
                <p className="text-[12px] text-fg-muted">{row.jobTitle || 'Team'}</p>
              </div>
            ),
          },
          { key: 'role', label: 'Role', render: row => row.jobTitle || 'Team' },
          {
            key: 'monthPay',
            label: 'Month pay',
            align: 'right',
            render: row => row.monthPay != null ? inr.format(row.monthPay) : '—',
          },
          {
            key: 'commission',
            label: 'Commission',
            align: 'right',
            render: row => {
              const earned = (Number(row.servicePay) || 0) + (Number(row.productPay) || 0)
              if (row.servicePay != null || row.productPay != null) {
                return <span className="tabular-nums">{inr.format(earned)}</span>
              }
              if (row.commissionPercent == null) return '—'
              if (row.commissionKind === 'fixed') {
                return <span className="tabular-nums">{inr.format(row.fixedAmount || 0)} / service</span>
              }
              if (row.commissionKind === 'slab') {
                return (
                  <span className="tabular-nums">
                    {row.slabPercent}% → {row.slabAfterPercent}%
                  </span>
                )
              }
              return (
                <span className="tabular-nums">
                  {row.commissionPercent}% svc
                  {row.productCommissionPercent != null ? ` · ${row.productCommissionPercent}% prod` : ''}
                </span>
              )
            },
          },
          {
            key: 'payoutStatus',
            label: 'Status',
            render: row => row.payoutStatus || '—',
          },
          ...(homeOn ? [{
            key: 'home',
            label: 'Home',
            render: row => row.availableForHome ? 'Available' : '—',
          }] : []),
          {
            key: 'actions',
            label: 'Actions',
            render: row => (
              <div onClick={e => e.stopPropagation()}>
                <button type="button" className="btn-ghost px-2.5 py-1 rounded-lg text-[12px]" onClick={() => setSelectedId(row.userId)}>
                  {selectedId === row.userId ? 'Editing' : 'Edit'}
                </button>
              </div>
            ),
          },
        ]}
      />
      {person && (
          <div className="glass rounded-2xl p-4 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <p className="text-fg font-semibold">{person.fullName}</p>
                <p className="text-[12.5px] text-fg-muted">{person.jobTitle || 'Team'}</p>
              </div>
              {person.monthPay != null && (
                <div className="text-right">
                  <p className="text-fg font-semibold">{inr.format(person.monthPay)}</p>
                  <p className="text-[12px] text-fg-muted">This month · {person.payoutStatus}</p>
                  {person.servicePay != null && <p className="text-[11px] text-fg-muted">Service {inr.format(person.servicePay)} · Product {inr.format(person.productPay)} · Salary {inr.format(person.salaryPay)}</p>}
                  {canEdit && person.payoutStatus !== 'paid' && (
                    <button className="btn-ghost mt-1 px-2 py-1 rounded-lg text-[12px]" onClick={() => payMonth(person)}>Mark month paid</button>
                  )}
                  <button className="btn-ghost mt-1 ml-1 px-2 py-1 rounded-lg text-[12px]" onClick={() => download(`/staff/${person.userId}/payslip?salonId=${desk.salonId}&month=${monthKey()}`, `payslip-${monthKey()}.pdf`).catch(err => setError(err.message))}>Payslip</button>
                </div>
              )}
            </div>
            {homeOn && (
              <label className="text-[12.5px] text-fg-muted flex items-start gap-2">
                <input type="checkbox" className="mt-0.5" checked={Boolean(person.availableForHome)} disabled={!canEdit}
                  onChange={e => savePlan(person, { availableForHome: e.target.checked })} />
                <span>
                  Available for home
                  <span className="block text-[11px]">Only ticked stylists can be chosen for a home visit, and only when they are free.</span>
                </span>
              </label>
            )}
            {person.commissionPercent != null && (
              <div className="space-y-2">
              <p className="text-[12px] text-fg-muted">Commission is a share of paid bill lines. Percent is a flat share. Slab changes the percent after a sales level. Fixed amount is a set rupee amount per service.</p>
              <div className="flex flex-wrap gap-3">
                <label className="text-[12.5px] text-fg-muted flex items-center gap-2">Plan
                  <SearchSelect
                    className="min-w-[140px]"
                    disabled={!canEdit}
                    value={person.commissionKind || 'percent'}
                    onChange={commissionKind => savePlan(person, { commissionKind })}
                    options={[{ value: 'percent', label: 'Percent' }, { value: 'slab', label: 'Slab' }, { value: 'fixed', label: 'Fixed amount' }]}
                  />
                </label>
                <label className="text-[12.5px] text-fg-muted flex items-center gap-2">
                  Service %
                  <input defaultValue={person.commissionPercent} disabled={!canEdit} key={`${person.userId}-svc-${person.commissionPercent}`}
                    onBlur={e => canEdit && e.target.value !== String(person.commissionPercent) && savePlan(person, { commissionPercent: Number(e.target.value) })}
                    className="input-field text-sm w-20 py-1.5" />
                </label>
                <label className="text-[12.5px] text-fg-muted flex items-center gap-2">
                  Product %
                  <input defaultValue={person.productCommissionPercent} disabled={!canEdit} key={`${person.userId}-prd-${person.productCommissionPercent}`}
                    onBlur={e => canEdit && e.target.value !== String(person.productCommissionPercent) && savePlan(person, { productCommissionPercent: Number(e.target.value) })}
                    className="input-field text-sm w-20 py-1.5" />
                </label>
                {person.commissionKind === 'slab' && (
                  <>
                    <label className="text-[12.5px] text-fg-muted flex items-center gap-2">Up to ₹
                      <input defaultValue={person.slabUpto} key={`${person.userId}-upto`} className="input-field text-sm w-24 py-1.5" disabled={!canEdit}
                        onBlur={e => savePlan(person, { slabUpto: Number(e.target.value) })} />
                    </label>
                    <label className="text-[12.5px] text-fg-muted flex items-center gap-2">Then %
                      <input defaultValue={person.slabPercent} key={`${person.userId}-low`} className="input-field text-sm w-16 py-1.5" disabled={!canEdit}
                        onBlur={e => savePlan(person, { slabPercent: Number(e.target.value) })} />
                    </label>
                    <label className="text-[12.5px] text-fg-muted flex items-center gap-2">After %
                      <input defaultValue={person.slabAfterPercent} key={`${person.userId}-high`} className="input-field text-sm w-16 py-1.5" disabled={!canEdit}
                        onBlur={e => savePlan(person, { slabAfterPercent: Number(e.target.value) })} />
                    </label>
                  </>
                )}
                {person.commissionKind === 'fixed' && (
                  <label className="text-[12.5px] text-fg-muted flex items-center gap-2">₹ per service
                    <input defaultValue={person.fixedAmount} key={`${person.userId}-fix`} className="input-field text-sm w-20 py-1.5" disabled={!canEdit}
                      onBlur={e => savePlan(person, { fixedAmount: Number(e.target.value) })} />
                  </label>
                )}
                <label className="text-[12.5px] text-fg-muted flex items-center gap-2">Salary
                  <input defaultValue={person.baseSalary || 0} key={`${person.userId}-sal`} className="input-field text-sm w-24 py-1.5" disabled={!canEdit}
                    onBlur={e => savePlan(person, { baseSalary: Number(e.target.value) })} />
                </label>
                <label className="text-[12.5px] text-fg-muted flex items-center gap-2">Incentive
                  <input defaultValue={person.incentive || 0} key={`${person.userId}-inc`} className="input-field text-sm w-20 py-1.5" disabled={!canEdit}
                    onBlur={e => savePlan(person, { incentive: Number(e.target.value) })} />
                </label>
                <label className="text-[12.5px] text-fg-muted flex items-center gap-2">Advance
                  <input defaultValue={person.advance || 0} key={`${person.userId}-adv`} className="input-field text-sm w-20 py-1.5" disabled={!canEdit}
                    onBlur={e => savePlan(person, { advance: Number(e.target.value) })} />
                </label>
              </div>
              </div>
            )}
            {canEdit && (
              <div className="flex flex-wrap gap-2">
                {services.filter(row => row.isActive).map(service => {
                  const on = (person.serviceIds || []).includes(service.id)
                  return (
                    <button key={service.id} type="button"
                      onClick={() => saveSkills(person, on ? person.serviceIds.filter(id => id !== service.id) : [...(person.serviceIds || []), service.id])}
                      className="px-2.5 py-1 rounded-lg text-[12px] font-medium"
                      style={on
                        ? { background: 'var(--brand)', color: 'var(--invert-text, #fff)' }
                        : { background: 'var(--surface)', color: 'var(--text-secondary)', border: '1px solid var(--border)' }}
                    >
                      {service.name}
                    </button>
                  )
                })}
              </div>
            )}
            {canEdit && (
              <div className="grid sm:grid-cols-2 lg:grid-cols-4 gap-2">
                {DAYS.map((day, weekday) => {
                  const shift = (person.shifts || []).find(s => s.weekday === weekday)
                  const brk = (person.breaks || []).find(s => s.weekday === weekday)
                  return (
                    <div key={day} className="text-[12px]">
                      <p className="text-fg-muted mb-1">{day} shift</p>
                      <div className="flex gap-1">
                        <input type="time" defaultValue={shift?.startTime || ''} key={`${person.userId}-ss-${weekday}-${shift?.startTime || ''}`} className="input-field text-xs py-1"
                          onBlur={e => {
                            const end = e.target.parentElement.querySelector('[data-end]').value
                            if (e.target.value && end) saveShift(person, weekday, e.target.value, end)
                          }} />
                        <input type="time" data-end defaultValue={shift?.endTime || ''} key={`${person.userId}-se-${weekday}-${shift?.endTime || ''}`} className="input-field text-xs py-1"
                          onBlur={e => {
                            const start = e.target.parentElement.querySelector('input').value
                            if (start && e.target.value) saveShift(person, weekday, start, e.target.value)
                          }} />
                      </div>
                      <p className="text-fg-muted mt-2 mb-1">Break</p>
                      <div className="flex gap-1">
                        <input type="time" defaultValue={brk?.startTime || ''} key={`${person.userId}-bs-${weekday}-${brk?.startTime || ''}`} className="input-field text-xs py-1"
                          onBlur={e => {
                            const end = e.target.parentElement.querySelector('[data-bend]').value
                            saveBreak(person, weekday, e.target.value, end)
                          }} />
                        <input type="time" data-bend defaultValue={brk?.endTime || ''} key={`${person.userId}-be-${weekday}-${brk?.endTime || ''}`} className="input-field text-xs py-1"
                          onBlur={e => {
                            const start = e.target.parentElement.querySelector('input').value
                            saveBreak(person, weekday, start, e.target.value)
                          }} />
                      </div>
                    </div>
                  )
                })}
              </div>
            )}
            {!canEdit && person.shifts?.length > 0 && (
              <p className="text-[12.5px] text-fg-muted">
                {person.shifts.map(s => `${DAYS[s.weekday]} ${s.startTime}–${s.endTime}`).join(' · ')}
              </p>
            )}
            {(person.leave || []).length > 0 && (
              <div className="flex flex-wrap gap-2 text-[12.5px]">
                {person.leave.map(item => (
                  <span key={item.id} className="glass rounded-lg px-2 py-1 text-fg-2">
                    Leave {item.day}
                    {canEdit && (
                      <button type="button" className="ml-2 text-fg-muted" onClick={() => del(`/staff/${person.userId}/leave/${item.id}`).then(load).catch(err => setError(err.message))}>Remove</button>
                    )}
                  </span>
                ))}
              </div>
            )}
            {canEdit && (
              <div className="flex gap-2 items-center">
                <input type="date" className="input-field text-sm py-1.5" value={leaveDay} onChange={e => setLeaveDay(e.target.value)} />
                <button type="button" className="btn-ghost px-2.5 py-1.5 rounded-lg text-sm" onClick={() => addLeave(person)}>Add leave</button>
              </div>
            )}
          </div>
      )}

      {open && (
        <div
          className="fixed inset-0 z-50 bg-black/50 backdrop-blur-[2px] flex items-end sm:items-center justify-center p-0 sm:p-4"
          onClick={() => { setOpen(false); setFieldErrors({}) }}
        >
          <form
            onSubmit={inviteStaff}
            noValidate
            onClick={e => e.stopPropagation()}
            className="w-full sm:max-w-[480px] rounded-t-2xl sm:rounded-2xl overflow-hidden flex flex-col max-h-[92vh]"
            style={{ background: 'var(--card-bg)', border: '1px solid var(--card-border)', boxShadow: '0 24px 64px rgba(0,0,0,0.28)' }}
          >
            <div className="flex items-start justify-between gap-3 px-5 pt-5 pb-3" style={{ borderBottom: '1px solid var(--border)' }}>
              <div>
                <p className="text-[16px] font-semibold text-fg leading-tight">Add staff</p>
                <p className="text-[12px] text-fg-muted mt-1">Invite them to this salon. They set a password from the email link.</p>
              </div>
              <button
                type="button"
                aria-label="Close"
                className="btn-icon-close mt-0.5"
                onClick={() => { setOpen(false); setFieldErrors({}) }}
              >
                <X size={17} strokeWidth={2.25} />
              </button>
            </div>

            <div className="px-5 py-4 space-y-3 overflow-y-auto flex-1">
              <label className="block">
                <span className="text-[12px] font-medium text-fg">Full name</span>
                <input
                  autoFocus
                  value={form.fullName}
                  onChange={e => setForm(f => ({ ...f, fullName: e.target.value }))}
                  className={`input-field text-sm mt-1.5 ${fieldErrors.fullName ? 'input-error' : ''}`}
                  placeholder="Name"
                />
                {fieldErrors.fullName && <p className="text-[11px] mt-1" style={{ color: 'var(--danger)' }}>{fieldErrors.fullName}</p>}
              </label>
              <label className="block">
                <span className="text-[12px] font-medium text-fg">Email</span>
                <input
                  type="email"
                  value={form.email}
                  onChange={e => setForm(f => ({ ...f, email: e.target.value }))}
                  className={`input-field text-sm mt-1.5 ${fieldErrors.email ? 'input-error' : ''}`}
                  placeholder="name@email.com"
                />
                {fieldErrors.email && <p className="text-[11px] mt-1" style={{ color: 'var(--danger)' }}>{fieldErrors.email}</p>}
              </label>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <label className="block">
                  <span className="text-[12px] font-medium text-fg">Phone</span>
                  <input
                    inputMode="numeric"
                    value={form.phone}
                    onChange={e => setForm(f => ({ ...f, phone: e.target.value.replace(/\D/g, '').slice(0, 10) }))}
                    className={`input-field text-sm mt-1.5 ${fieldErrors.phone ? 'input-error' : ''}`}
                    placeholder="10 digits"
                  />
                  {fieldErrors.phone && <p className="text-[11px] mt-1" style={{ color: 'var(--danger)' }}>{fieldErrors.phone}</p>}
                </label>
                <label className="block">
                  <span className="text-[12px] font-medium text-fg">Job title <span className="text-fg-muted font-normal">(optional)</span></span>
                  <input
                    value={form.jobTitle}
                    onChange={e => setForm(f => ({ ...f, jobTitle: e.target.value }))}
                    className="input-field text-sm mt-1.5"
                    placeholder="e.g. Stylist"
                  />
                </label>
              </div>
              {roleChoices.length > 1 && (
                <label className="block">
                  <span className="text-[12px] font-medium text-fg">Role</span>
                  <SearchSelect
                    className="mt-1.5"
                    value={form.role}
                    onChange={next => setForm(f => ({ ...f, role: next }))}
                    options={roleChoices.map(r => ({ value: r, label: ROLE_LABELS[r] }))}
                    placeholder="Role"
                  />
                </label>
              )}
            </div>

            <div className="flex justify-end gap-2 px-5 py-4" style={{ borderTop: '1px solid var(--border)' }}>
              <button
                type="button"
                className="btn-ghost px-3 py-2 rounded-xl text-sm"
                onClick={() => { setOpen(false); setFieldErrors({}) }}
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={saving || !desk.salonId}
                className="btn-primary px-3.5 py-2 rounded-xl text-sm inline-flex items-center gap-1.5"
              >
                {saving && <Loader2 size={14} className="animate-spin" />}
                Send invite
              </button>
            </div>
          </form>
        </div>
      )}
    </div>
  )
}
