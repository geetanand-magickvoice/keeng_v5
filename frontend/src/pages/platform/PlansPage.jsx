import { useState } from 'react'
import { Plus, Pencil } from 'lucide-react'
import { usePlatform } from '../../store/platform'
import { Panel } from '../../components/dashboard/widgets'
import { inr } from '../../components/dashboard/chart'
import { Modal, Field, TextInput, Toggle, ModalActions } from '../../components/ui/Modal'
import DataTable from '../../components/ui/DataTable'

const EMPTY = { name: '', price: '', maxBranches: '', maxStaff: '', smsCredits: '', description: '', features: '', popular: false, active: true }

function PlanModal({ plan, onClose }) {
  const savePlan = usePlatform(s => s.savePlan)
  const [form, setForm] = useState(() => plan ? { ...plan, features: plan.features.join('\n') } : EMPTY)
  const [errors, setErrors] = useState({})
  const set = (k, v) => { setForm(f => ({ ...f, [k]: v })); setErrors(e => ({ ...e, [k]: '' })) }
  const num = k => e => set(k, e.target.value.replace(/\D/g, ''))

  const submit = ev => {
    ev.preventDefault()
    const e = {}
    if (!form.name.trim()) e.name = 'Required'
    for (const k of ['price', 'maxBranches', 'maxStaff', 'smsCredits']) if (form[k] === '') e[k] = 'Required'
    if (Object.keys(e).length) { setErrors(e); return }
    savePlan({
      ...form, name: form.name.trim(), description: form.description.trim(),
      price: +form.price, maxBranches: +form.maxBranches, maxStaff: +form.maxStaff, smsCredits: +form.smsCredits,
      features: form.features.split('\n').map(f => f.trim()).filter(Boolean),
    })
    onClose()
  }

  return (
    <Modal title={plan ? `Edit ${plan.name}` : 'New subscription plan'} subtitle="Salons already on this plan get the new limits immediately." width="max-w-lg" onClose={onClose}>
      <form onSubmit={submit} noValidate className="space-y-4">
        <div className="grid grid-cols-2 gap-4">
          <Field label="Plan name" error={errors.name}><TextInput value={form.name} onChange={e => set('name', e.target.value)} error={errors.name} autoFocus /></Field>
          <Field label="Price (₹ / month)" error={errors.price}><TextInput inputMode="numeric" value={form.price} onChange={num('price')} error={errors.price} /></Field>
          <Field label="Branches allowed" error={errors.maxBranches}><TextInput inputMode="numeric" value={form.maxBranches} onChange={num('maxBranches')} error={errors.maxBranches} /></Field>
          <Field label="Staff seats" error={errors.maxStaff}><TextInput inputMode="numeric" value={form.maxStaff} onChange={num('maxStaff')} error={errors.maxStaff} /></Field>
          <Field label="SMS credits / month" error={errors.smsCredits}><TextInput inputMode="numeric" value={form.smsCredits} onChange={num('smsCredits')} error={errors.smsCredits} /></Field>
          <Field label="Short description"><TextInput value={form.description} onChange={e => set('description', e.target.value)} /></Field>
        </div>
        <Field label="Features" hint="One per line">
          <textarea value={form.features} onChange={e => set('features', e.target.value)} rows={4}
            className="w-full bg-fg/5 border border-line rounded-xl px-4 py-2.5 text-fg text-sm focus:outline-none focus:border-violet-500 resize-none" />
        </Field>
        <div className="flex items-center justify-between gap-3 py-1">
          <span className="text-sm text-fg-2">Highlight as “Most popular”</span>
          <Toggle checked={form.popular} onChange={v => set('popular', v)} label="Most popular" />
        </div>
        <ModalActions onCancel={onClose} submitLabel={plan ? 'Save plan' : 'Create plan'} />
      </form>
    </Modal>
  )
}

export default function PlansPage() {
  const plans = usePlatform(s => s.plans)
  const businesses = usePlatform(s => s.businesses)
  const togglePlan = usePlatform(s => s.togglePlan)
  const [editing, setEditing] = useState(null)

  const active = businesses.filter(b => b.status === 'active')
  const rows = plans.map(p => {
    const salons = active.filter(b => b.plan === p.id).length
    return { ...p, salons, mrr: salons * p.price }
  })
  const totalMrr = rows.reduce((s, r) => s + r.mrr, 0)

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-[20px] font-bold text-fg">Subscription plans</h2>
          <p className="text-[13px] text-fg-muted">What salons pay and what each plan allows. {inr.format(totalMrr)} billed every month.</p>
        </div>
        <button onClick={() => setEditing('new')} className="btn-primary px-4 py-2 rounded-xl text-[13px] flex items-center gap-1.5">
          <Plus size={15} /> New plan
        </button>
      </div>

      <DataTable
        rows={rows}
        keyField="id"
        empty="No plans yet."
        columns={[
          {
            key: 'name',
            label: 'Plan',
            render: p => (
              <div>
                <p className="font-semibold text-fg">
                  {p.name}
                  {p.popular && (
                    <span className="ml-2 text-[10.5px] font-semibold px-2 py-0.5 rounded-full" style={{ background: 'var(--brand-soft)', color: 'var(--brand)' }}>
                      Popular
                    </span>
                  )}
                </p>
                <p className="text-[12px] text-fg-muted">{p.description}</p>
              </div>
            ),
          },
          { key: 'price', label: 'Price / mo', align: 'right', render: p => inr.format(p.price) },
          { key: 'maxBranches', label: 'Branches', align: 'right' },
          { key: 'maxStaff', label: 'Staff', align: 'right' },
          { key: 'smsCredits', label: 'SMS', align: 'right', render: p => p.smsCredits.toLocaleString('en-IN') },
          { key: 'salons', label: 'Salons', align: 'right' },
          { key: 'mrr', label: 'MRR', align: 'right', render: p => inr.format(p.mrr) },
          {
            key: 'status',
            label: 'Status',
            render: p => (
              <span className="inline-flex items-center gap-2 text-[12.5px] text-fg-2" onClick={e => e.stopPropagation()}>
                <Toggle checked={p.active} onChange={() => togglePlan(p.id)} label={`${p.name} available`} />
                {p.active ? 'Available' : 'Hidden'}
              </span>
            ),
          },
          {
            key: 'actions',
            label: 'Actions',
            render: p => (
              <button type="button" onClick={() => setEditing(p)} className="btn-ghost px-3 py-1.5 rounded-lg text-[12.5px] font-medium inline-flex items-center gap-1.5">
                <Pencil size={13} /> Edit
              </button>
            ),
          },
        ]}
      />

      <Panel title="Subscription revenue by plan" subtitle="Active salons only" delay={0.1} bodyClassName="">
        <DataTable
          rows={rows}
          keyField="id"
          empty="No revenue yet."
          columns={[
            { key: 'name', label: 'Plan' },
            { key: 'salons', label: 'Salons', align: 'right', render: r => `${r.salons} × ${inr.format(r.price)}` },
            { key: 'mrr', label: 'MRR', align: 'right', render: r => inr.format(r.mrr) },
            {
              key: 'share',
              label: 'Share',
              align: 'right',
              render: r => `${totalMrr ? Math.round(r.mrr / totalMrr * 100) : 0}%`,
            },
          ]}
        />
      </Panel>

      {editing && <PlanModal plan={editing === 'new' ? null : editing} onClose={() => setEditing(null)} />}
    </div>
  )
}
