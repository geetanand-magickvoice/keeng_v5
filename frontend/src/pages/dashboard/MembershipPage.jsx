import { useCallback, useEffect, useState } from 'react'
import { Plus, X } from 'lucide-react'
import { get, post, put } from '../../lib/api'
import DataTable from '../../components/ui/DataTable'
import SearchSelect from '../../components/ui/SearchSelect'
import { useAuth } from '../../store/auth'
import { SalonPicker, inr, useDeskSalon } from './useDeskSalon.jsx'

const TABS = [
  { id: 'packages', label: 'Packages' },
  { id: 'membership', label: 'Membership' },
  { id: 'wallet', label: 'Wallet' },
  { id: 'loyalty', label: 'Loyalty points' },
]

const TAB_FLAG = { packages: 'packages', membership: 'membership', wallet: 'wallet', loyalty: 'loyalty' }

export default function MembershipPage() {
  const role = useAuth(s => s.user?.role)
  const flags = useAuth(s => s.user?.featureFlags) || {}
  const tabs = TABS.filter(item => flags[TAB_FLAG[item.id]] !== false)
  const canCreate = ['platform_admin', 'super_admin', 'admin', 'manager'].includes(role)
  const desk = useDeskSalon()
  const [tab, setTab] = useState('packages')
  const [packages, setPackages] = useState(null)
  const [held, setHeld] = useState([])
  const [customers, setCustomers] = useState([])
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [open, setOpen] = useState(false)
  const [form, setForm] = useState({ name: '', sessions: 6, price: '', validityDays: 180 })
  const [plans, setPlans] = useState([])
  const [memberships, setMemberships] = useState([])
  const [planForm, setPlanForm] = useState({ name: '', annualFee: '', discountPercent: '10' })
  const [memberSale, setMemberSale] = useState({ customerId: '', planId: '', payMethod: 'cash' })
  const [sale, setSale] = useState({ customerId: '', packageId: '' })
  const [topUp, setTopUp] = useState({ customerId: '', amount: '', bonusPercent: '0', payMethod: 'cash' })
  const [loyalty, setLoyalty] = useState(null)

  const load = useCallback(() => {
    if (!desk.salonId) return
    setError('')
    Promise.all([
      get(`/packages?salonId=${desk.salonId}`),
      get(`/customer-packages?salonId=${desk.salonId}`),
      get(`/customers?salonId=${desk.salonId}`),
      get(`/whatsapp/settings?salonId=${desk.salonId}`),
      get(`/membership-plans?salonId=${desk.salonId}`).catch(() => []),
      get(`/customer-memberships?salonId=${desk.salonId}`).catch(() => []),
    ]).then(([p, h, c, messaging, planRows, membershipRows]) => {
      setPackages(p)
      setHeld(h)
      setCustomers(c)
      setLoyalty(messaging)
      setPlans(planRows || [])
      setMemberships(membershipRows || [])
    }).catch(e => setError(e.message))
  }, [desk.salonId])
  useEffect(load, [load])

  const create = async (e) => {
    e.preventDefault()
    try {
      await post('/packages', {
        salonId: desk.salonId,
        name: form.name.trim(),
        sessions: Number(form.sessions),
        price: Number(form.price),
        validityDays: Number(form.validityDays),
      })
      setOpen(false)
      setForm({ name: '', sessions: 6, price: '', validityDays: 180 })
      setNotice('Package saved')
      load()
    } catch (err) {
      setError(err.message)
    }
  }

  const sell = async (e) => {
    e.preventDefault()
    try {
      await post('/customer-packages', sale)
      setSale({ customerId: '', packageId: '' })
      setNotice('Package sold')
      load()
    } catch (err) {
      setError(err.message)
    }
  }

  const creditWallet = async (e) => {
    e.preventDefault()
    setError('')
    setNotice('')
    if (!topUp.customerId) {
      setError('Choose a customer')
      return
    }
    try {
      const paid = Number(topUp.amount)
      const bonusPercent = Math.max(0, Math.min(100, Number(topUp.bonusPercent) || 0))
      const bonus = Math.round(paid * bonusPercent) / 100
      const credited = Math.round((paid + bonus) * 100) / 100
      await post(`/customers/${topUp.customerId}/wallet`, {
        amount: paid,
        bonusPercent,
        payMethod: topUp.payMethod,
      })
      setTopUp({ customerId: '', amount: '', bonusPercent: '0', payMethod: 'cash' })
      setNotice(
        bonusPercent > 0
          ? `Wallet topped up · paid ${inr.format(paid)}, credited ${inr.format(credited)} (+${bonusPercent}%)`
          : `Wallet topped up · ${inr.format(credited)}`,
      )
      load()
    } catch (err) {
      setError(err.message)
    }
  }

  const saveLoyalty = async (e) => {
    e.preventDefault()
    try {
      setLoyalty(await put(`/whatsapp/settings?salonId=${desk.salonId}`, {
        pointsPerHundred: Number(loyalty.pointsPerHundred),
        pointValue: Number(loyalty.pointValue),
      }))
      setNotice('Loyalty saved')
    } catch (err) {
      setError(err.message)
    }
  }

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center gap-3">
        <SalonPicker {...desk} />
        <div className="flex gap-1 p-1 rounded-xl" style={{ background: 'var(--bg-2)', border: '1px solid var(--border)' }}>
          {tabs.map(item => (
            <button
              key={item.id}
              type="button"
              onClick={() => { setTab(item.id); setError(''); setNotice('') }}
              className="px-3 py-1.5 rounded-lg text-[13px] font-medium"
              style={tab === item.id
                ? { background: 'var(--brand)', color: 'var(--invert-text, #fff)' }
                : { color: 'var(--text-secondary)' }}
            >
              {item.label}
            </button>
          ))}
        </div>
        {canCreate && tab === 'packages' && (
          <button onClick={() => setOpen(true)} className="btn-primary ml-auto px-3 py-2 rounded-xl text-sm inline-flex items-center gap-1.5">
            <Plus size={15} /> New package
          </button>
        )}
      </div>

      {error && <p className="text-sm" style={{ color: 'var(--danger)' }}>{error}</p>}
      {notice && <p className="text-sm" style={{ color: 'var(--success)' }}>{notice}</p>}

      {tab === 'membership' && (
        <div className="space-y-4">
          <p className="text-[13px] text-fg-muted">A membership is a status, not money. The yearly fee is income. The discount applies to services before wallet and points.</p>
          {canCreate && (
            <form className="glass-card rounded-2xl p-4 flex flex-wrap gap-2 items-end" onSubmit={async (e) => {
              e.preventDefault()
              try {
                await post('/membership-plans', { salonId: desk.salonId, name: planForm.name.trim(), annualFee: Number(planForm.annualFee), discountPercent: Number(planForm.discountPercent) })
                setPlanForm({ name: '', annualFee: '', discountPercent: '10' })
                setNotice('Membership saved')
                load()
              } catch (err) { setError(err.message) }
            }}>
              <label className="block text-[12px] text-fg-muted min-w-[140px]">Plan name
                <input required className="input-field text-sm mt-1" placeholder="Silver" value={planForm.name} onChange={e => setPlanForm(f => ({ ...f, name: e.target.value }))} />
              </label>
              <label className="block text-[12px] text-fg-muted">Yearly fee, ₹
                <span className="block text-[11px]">Paid once for the year. This is income.</span>
                <input required type="number" min="0" className="input-field text-sm mt-1 w-28" value={planForm.annualFee} onChange={e => setPlanForm(f => ({ ...f, annualFee: e.target.value }))} />
              </label>
              <label className="block text-[12px] text-fg-muted">Discount %
                <span className="block text-[11px]">Off services only, before wallet and points.</span>
                <input required type="number" min="0" max="100" className="input-field text-sm mt-1 w-24" value={planForm.discountPercent} onChange={e => setPlanForm(f => ({ ...f, discountPercent: e.target.value }))} />
              </label>
              <button className="btn-primary px-3 py-2 rounded-xl text-sm">Add plan</button>
            </form>
          )}
          <form className="glass-card rounded-2xl p-4 flex flex-wrap gap-2 items-end" onSubmit={async (e) => {
            e.preventDefault()
            try {
              await post('/customer-memberships', memberSale)
              setNotice('Membership sold')
              load()
            } catch (err) { setError(err.message) }
          }}>
            <SearchSelect value={memberSale.customerId} onChange={customerId => setMemberSale(f => ({ ...f, customerId }))} options={customers.map(c => ({ value: c.id, label: c.fullName }))} placeholder="Customer" />
            <SearchSelect value={memberSale.planId} onChange={planId => setMemberSale(f => ({ ...f, planId }))} options={plans.filter(p => p.isActive !== false).map(p => ({ value: p.id, label: `${p.name} · ${p.discountPercent}% off` }))} placeholder="Plan" />
            <button className="btn-primary px-3 py-2 rounded-xl text-sm">Sell for a year</button>
          </form>
          <div>
            <p className="text-[13px] font-semibold text-fg">Membership history</p>
            <p className="text-[12px] text-fg-muted mt-0.5 mb-2">Every year sold at this salon, including memberships that have expired. The fee was income when it was sold.</p>
            <DataTable
              rows={memberships}
              keyField="id"
              empty="No memberships sold yet."
              columns={[
                { key: 'customerName', label: 'Customer', render: row => <span className="font-semibold text-fg">{row.customerName}</span> },
                { key: 'planName', label: 'Plan', render: row => `${row.planName} · ${row.discountPercent}% off` },
                { key: 'fee', label: 'Fee paid', align: 'right', render: row => inr.format(row.fee) },
                { key: 'startsAt', label: 'Started', render: row => new Date(row.startsAt).toLocaleDateString('en-IN') },
                { key: 'expiresAt', label: 'Expires', render: row => new Date(row.expiresAt).toLocaleDateString('en-IN') },
                {
                  key: 'status',
                  label: 'Status',
                  render: row => (new Date(row.expiresAt).getTime() > Date.now() && row.status === 'active' ? 'Active' : 'Expired'),
                },
              ]}
            />
          </div>
        </div>
      )}

      {tab === 'packages' && (
        <div className="space-y-4">
          <p className="text-[13px] text-fg-muted">A package is a set of prepaid visits. The customer pays the package price once. That money is not added to their wallet. Each visit covers one service at ₹0 and skips the membership discount. Unused visits expire when the validity ends. The usual validity is 180 days, about 6 months. Loyalty points are earned on the price paid.</p>

          <form onSubmit={sell} className="glass-card rounded-2xl p-4 flex flex-wrap gap-2 items-end">
            <div className="min-w-[180px] flex-1">
              <p className="text-[12px] text-fg-muted mb-1">Customer</p>
              <SearchSelect
                value={sale.customerId}
                placeholder="Select customer"
                onChange={customerId => setSale(s => ({ ...s, customerId }))}
                options={customers.map(c => ({ value: c.id, label: c.fullName }))}
              />
            </div>
            <div className="min-w-[160px] flex-1">
              <p className="text-[12px] text-fg-muted mb-1">Package</p>
              <SearchSelect
                value={sale.packageId}
                placeholder="Select package"
                onChange={packageId => setSale(s => ({ ...s, packageId }))}
                options={(packages || []).filter(p => p.isActive).map(p => ({
                  value: p.id,
                  label: `${p.name} · ${p.sessions} visits · ${inr.format(p.price)} · valid ${p.validityDays} days`,
                }))}
              />
            </div>
            <button className="btn-primary px-4 py-2 rounded-xl text-sm">Sell package</button>
          </form>

          <DataTable
            loading={packages === null}
            rows={packages || []}
            keyField="id"
            empty="No packages yet. Create one to sell."
            columns={[
              { key: 'name', label: 'Package', render: row => <span className="text-fg font-semibold">{row.name}</span> },
              { key: 'sessions', label: 'Visits included', align: 'right', render: row => `${row.sessions} visits` },
              { key: 'price', label: 'Price paid', align: 'right', render: row => inr.format(row.price) },
              { key: 'validityDays', label: 'Valid for', align: 'right', render: row => `${row.validityDays} days` },
            ]}
          />

          <div>
            <p className="text-[13px] font-semibold text-fg mb-2">Sold to customers</p>
            <DataTable
              rows={held}
              keyField="id"
              empty="No packages sold yet."
              columns={[
                { key: 'customerName', label: 'Customer' },
                { key: 'packageName', label: 'Package' },
                {
                  key: 'used',
                  label: 'Visits left',
                  render: row => `${Math.max(0, row.sessionsTotal - row.sessionsUsed)} of ${row.sessionsTotal} visits`,
                },
                { key: 'status', label: 'Status', render: row => row.status },
                {
                  key: 'expiresAt',
                  label: 'Expires',
                  render: row => new Date(row.expiresAt).toLocaleDateString('en-IN'),
                },
              ]}
            />
          </div>
        </div>
      )}

      {tab === 'wallet' && (() => {
        const paid = Math.max(0, Number(topUp.amount) || 0)
        const bonusPercent = Math.max(0, Math.min(100, Number(topUp.bonusPercent) || 0))
        const bonus = Math.round(paid * bonusPercent) / 100
        const credited = Math.round((paid + bonus) * 100) / 100
        return (
        <div className="space-y-4">
          <p className="text-[13px] text-fg-muted">
            Add money the customer can spend later. The amount paid goes into the real wallet. Bonus % adds extra credit on top and is not salon income. A top-up is not a service bill.
          </p>

          <form onSubmit={creditWallet} className="glass-card rounded-2xl p-4 space-y-3 max-w-xl">
            <label className="block text-[12px] text-fg-muted">
              Customer
              <div className="mt-1">
                <SearchSelect
                  value={topUp.customerId}
                  placeholder="Select customer"
                  onChange={customerId => setTopUp(s => ({ ...s, customerId }))}
                  options={customers.map(c => ({
                    value: c.id,
                    label: `${c.fullName} · ${inr.format(c.walletBalance || 0)}`,
                  }))}
                />
              </div>
            </label>
            <div className="grid grid-cols-3 gap-2">
              <label className="block text-[12px] text-fg-muted">
                Amount paid (₹)
                <span className="block text-[11px] mt-0.5">Real money added to the wallet. The customer can spend this later.</span>
                <input
                  required
                  type="number"
                  min="1"
                  step="1"
                  className="input-field text-sm mt-1"
                  value={topUp.amount}
                  onChange={e => setTopUp(s => ({ ...s, amount: e.target.value }))}
                />
              </label>
              <label className="block text-[12px] text-fg-muted">
                Bonus %
                <span className="block text-[11px] mt-0.5">Extra credit on top. This is not salon income.</span>
                <input
                  type="number"
                  min="0"
                  max="100"
                  step="1"
                  className="input-field text-sm mt-1"
                  value={topUp.bonusPercent}
                  onChange={e => setTopUp(s => ({ ...s, bonusPercent: e.target.value }))}
                />
              </label>
              <label className="block text-[12px] text-fg-muted">
                Paid by
                <span className="block text-[11px] mt-0.5">How the customer paid this top-up.</span>
                <select
                  className="input-field text-sm mt-1"
                  value={topUp.payMethod}
                  onChange={e => setTopUp(s => ({ ...s, payMethod: e.target.value }))}
                >
                  <option value="cash">Cash</option>
                  <option value="upi">UPI</option>
                  <option value="card">Card</option>
                </select>
              </label>
            </div>
            {paid > 0 && (
              <div
                className="rounded-xl px-3 py-2.5 text-[13px]"
                style={{ background: 'var(--bg-2)', border: '1px solid var(--border)' }}
              >
                <p className="text-fg-muted">
                  Pays {inr.format(paid)}
                  <span className="text-fg font-medium"> → wallet gets {inr.format(credited)}</span>
                  {bonusPercent > 0 ? ` (+${inr.format(bonus)} at ${bonusPercent}%)` : ' (no bonus)'}
                </p>
              </div>
            )}
            <button className="btn-primary px-4 py-2.5 rounded-xl text-sm">Add to wallet</button>
          </form>

          <DataTable
            rows={[...customers].sort((a, b) => Number(b.walletBalance || 0) - Number(a.walletBalance || 0)).filter(c => Number(c.walletBalance || 0) > 0)}
            keyField="id"
            empty="No wallet balances yet."
            columns={[
              { key: 'fullName', label: 'Customer', render: row => <span className="text-fg font-semibold">{row.fullName}</span> },
              { key: 'phone', label: 'Phone', render: row => row.phone || '—' },
              { key: 'realWallet', label: 'Actual amount', align: 'right', render: row => inr.format(row.realWallet || 0) },
              { key: 'bonusWallet', label: 'Bonus', align: 'right', render: row => inr.format(row.bonusWallet || 0) },
              { key: 'walletBalance', label: 'Balance', align: 'right', render: row => inr.format(row.walletBalance || 0) },
            ]}
          />
        </div>
        )
      })()}

      {tab === 'loyalty' && loyalty && (() => {
        const earn = Number(loyalty.pointsPerHundred || 0)
        const worth = Number(loyalty.pointValue || 0)
        const sampleBill = 1000
        const samplePoints = Math.floor(sampleBill / 100) * earn
        const sampleOff = samplePoints * worth
        return (
          <div className="space-y-4 max-w-xl">
            <div>
              <p className="text-[15px] font-semibold text-fg">Loyalty points</p>
              <p className="text-[13px] text-fg-muted mt-1">
                Customer gets points after paying a bill. Those points can cut the next bill.
              </p>
            </div>

            <form onSubmit={saveLoyalty} className="glass-card rounded-2xl p-4 space-y-4">
              <label className="block">
                <span className="text-[13px] font-medium text-fg">How many points for every ₹100 spent?</span>
                <span className="block text-[12px] text-fg-muted mt-0.5">Example: 1 means ₹1,000 bill = 10 points</span>
                <input
                  required
                  type="number"
                  min="0"
                  max="100"
                  disabled={!canCreate}
                  className="input-field text-sm mt-2"
                  value={loyalty.pointsPerHundred}
                  onChange={e => setLoyalty(row => ({ ...row, pointsPerHundred: e.target.value }))}
                />
              </label>

              <label className="block">
                <span className="text-[13px] font-medium text-fg">How much ₹ off for 1 point?</span>
                <span className="block text-[12px] text-fg-muted mt-0.5">Example: 1 means 10 points = ₹10 off</span>
                <input
                  required
                  type="number"
                  min="0"
                  step="0.5"
                  disabled={!canCreate}
                  className="input-field text-sm mt-2"
                  value={loyalty.pointValue}
                  onChange={e => setLoyalty(row => ({ ...row, pointValue: e.target.value }))}
                />
              </label>

              <div className="rounded-xl px-3 py-2.5 text-[13px]" style={{ background: 'var(--bg-2)', border: '1px solid var(--border)' }}>
                <p className="font-medium text-fg">With these settings</p>
                <p className="text-fg-muted mt-1">
                  Pay ₹{sampleBill.toLocaleString('en-IN')} → earn <span className="text-fg font-medium">{samplePoints} points</span>.
                  {' '}Use those points later for <span className="text-fg font-medium">{inr.format(sampleOff)} off</span>.
                </p>
              </div>

              {canCreate && <button className="btn-primary px-4 py-2.5 rounded-xl text-sm">Save loyalty</button>}
            </form>
          </div>
        )
      })()}

      {open && (
        <div className="fixed inset-0 z-50 bg-black/50 flex items-center justify-center p-4" onClick={() => setOpen(false)}>
          <form onSubmit={create} onClick={e => e.stopPropagation()} className="glass-card rounded-2xl p-5 w-full max-w-md space-y-3">
            <div className="flex justify-between items-center gap-3">
              <p className="font-semibold text-fg">New package</p>
              <button type="button" aria-label="Close" className="btn-icon-close" onClick={() => setOpen(false)}>
                <X size={17} strokeWidth={2.25} />
              </button>
            </div>
            <label className="block text-[12px] text-fg-muted">
              Package name
              <input required className="input-field text-sm mt-1" placeholder="For example, 6-visit grooming" value={form.name} onChange={e => setForm(f => ({ ...f, name: e.target.value }))} />
            </label>
            <label className="block text-[12px] text-fg-muted">
              Visits included
              <span className="block text-[11px] mt-0.5">How many services the customer can redeem. Each one covers one service at ₹0.</span>
              <input required type="number" min="1" className="input-field text-sm mt-1" value={form.sessions} onChange={e => setForm(f => ({ ...f, sessions: e.target.value }))} />
            </label>
            <label className="block text-[12px] text-fg-muted">
              Price paid, ₹
              <span className="block text-[11px] mt-0.5">Paid once for the whole package. This is not added to the wallet. Loyalty points are earned on this amount.</span>
              <input required type="number" min="0" className="input-field text-sm mt-1" value={form.price} onChange={e => setForm(f => ({ ...f, price: e.target.value }))} />
            </label>
            <label className="block text-[12px] text-fg-muted">
              Valid for, days
              <span className="block text-[11px] mt-0.5">Unused visits expire after this many days. 180 days is about 6 months.</span>
              <input required type="number" min="1" className="input-field text-sm mt-1" value={form.validityDays} onChange={e => setForm(f => ({ ...f, validityDays: e.target.value }))} />
            </label>
            <p className="text-[12px] text-fg-2 rounded-xl px-3 py-2" style={{ background: 'var(--bg-2)', border: '1px solid var(--border)' }}>
              {(form.name || 'This package').trim()} includes {Number(form.sessions) || 0} visits for {inr.format(Number(form.price) || 0)}. Unused visits expire after {Number(form.validityDays) || 0} days.
            </p>
            <button className="btn-primary w-full py-2.5 rounded-xl text-sm">Save package</button>
          </form>
        </div>
      )}
    </div>
  )
}
