import { useCallback, useEffect, useState } from 'react'
import { Plus, X } from 'lucide-react'
import { get, patch, post } from '../../lib/api'
import DataTable from '../../components/ui/DataTable'
import { SalonPicker, inr, useDeskSalon } from './useDeskSalon.jsx'

const empty = { name: '', category: 'Hair', stock: '', minStock: 5, price: '', supplier: '' }

export default function InventoryPage() {
  const desk = useDeskSalon()
  const [rows, setRows] = useState(null)
  const [error, setError] = useState('')
  const [open, setOpen] = useState(false)
  const [form, setForm] = useState(empty)
  const [saving, setSaving] = useState(false)

  const load = useCallback(() => {
    if (!desk.salonId) return
    get(`/products?salonId=${desk.salonId}`).then(setRows).catch(err => setError(err.message))
  }, [desk.salonId])
  useEffect(load, [load])

  const save = async (e) => {
    e.preventDefault()
    setSaving(true)
    setError('')
    try {
      await post('/products', {
        salonId: desk.salonId,
        name: form.name.trim(),
        category: form.category.trim() || 'General',
        stock: Number(form.stock || 0),
        minStock: Number(form.minStock || 0),
        price: Number(form.price),
        supplier: form.supplier.trim() || null,
      })
      setOpen(false)
      setForm(empty)
      load()
    } catch (err) {
      setError(err.message)
    } finally {
      setSaving(false)
    }
  }

  const adjust = async (row, stock) => {
    setError('')
    try {
      await patch(`/products/${row.id}`, { stock })
      load()
    } catch (err) {
      setError(err.message)
    }
  }

  const low = (rows || []).filter(row => row.lowStock)

  return (
    <div className="space-y-4">
      <p className="text-[13px] text-fg-muted">Retail products sold on a bill. Stock drops when the bill is saved. Minimum stock is the level that raises a low-stock alert. The price is what the customer pays for one item.</p>
      <div className="flex items-center gap-3">
        <SalonPicker {...desk} />
        <button onClick={() => setOpen(true)} disabled={!desk.salonId} className="btn-primary ml-auto px-3 py-2 rounded-xl text-sm inline-flex items-center gap-1.5">
          <Plus size={15} /> Add product
        </button>
      </div>
      {error && <p className="text-sm" style={{ color: 'var(--danger)' }}>{error}</p>}
      {low.length > 0 && (
        <div className="rounded-xl p-4 text-sm" style={{ background: 'var(--warning-soft)', color: 'var(--warning)' }}>
          Low stock: {low.map(row => row.name).join(', ')}
        </div>
      )}
      <DataTable
        loading={rows === null}
        rows={rows || []}
        keyField="id"
        empty="No products yet."
        columns={[
          { key: 'name', label: 'Name', render: row => <span className="text-fg font-semibold">{row.name}</span> },
          { key: 'category', label: 'Category' },
          { key: 'price', label: 'Price', align: 'right', render: row => inr.format(row.price) },
          { key: 'supplier', label: 'Supplier', render: row => row.supplier || 'No supplier' },
          {
            key: 'stock',
            label: 'Stock',
            render: row => (
              <div className="flex items-center gap-2" onClick={e => e.stopPropagation()}>
                <button type="button" className="btn-ghost px-2 py-1 rounded-lg text-sm" onClick={() => adjust(row, Math.max(0, row.stock - 1))}>−</button>
                <span className="text-fg text-sm">{row.stock}</span>
                <button type="button" className="btn-ghost px-2 py-1 rounded-lg text-sm" onClick={() => adjust(row, row.stock + 1)}>+</button>
              </div>
            ),
          },
          { key: 'minStock', label: 'Min', align: 'right' },
        ]}
      />

      {open && (
        <div className="fixed inset-0 z-50 bg-black/50 flex items-center justify-center p-4" onClick={() => setOpen(false)}>
          <form onSubmit={save} onClick={e => e.stopPropagation()} className="glass-card rounded-2xl p-5 w-full max-w-md space-y-3">
            <div className="flex justify-between items-center gap-3"><p className="font-semibold text-fg">New product</p><button type="button" aria-label="Close" className="btn-icon-close" onClick={() => setOpen(false)}><X size={17} strokeWidth={2.25} /></button></div>
            <label className="block text-[12px] text-fg-muted">Product name
              <input required className="input-field text-sm mt-1" value={form.name} onChange={e => setForm(f => ({ ...f, name: e.target.value }))} />
            </label>
            <label className="block text-[12px] text-fg-muted">Category
              <span className="block text-[11px] mt-0.5">Groups the product on the bill, for example Hair or Skin.</span>
              <input className="input-field text-sm mt-1" value={form.category} onChange={e => setForm(f => ({ ...f, category: e.target.value }))} />
            </label>
            <label className="block text-[12px] text-fg-muted">Supplier
              <span className="block text-[11px] mt-0.5">Who you buy it from. Optional.</span>
              <input className="input-field text-sm mt-1" value={form.supplier} onChange={e => setForm(f => ({ ...f, supplier: e.target.value }))} />
            </label>
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
              <label className="block text-[12px] text-fg-muted">Stock on hand
                <input required type="number" min="0" className="input-field text-sm mt-1" value={form.stock} onChange={e => setForm(f => ({ ...f, stock: e.target.value }))} />
              </label>
              <label className="block text-[12px] text-fg-muted">Minimum stock
                <span className="block text-[11px] mt-0.5">Alert when stock falls below this.</span>
                <input type="number" min="0" className="input-field text-sm mt-1" value={form.minStock} onChange={e => setForm(f => ({ ...f, minStock: e.target.value }))} />
              </label>
              <label className="block text-[12px] text-fg-muted">Price, ₹
                <span className="block text-[11px] mt-0.5">Charged for one item on a bill.</span>
                <input required type="number" min="0" className="input-field text-sm mt-1" value={form.price} onChange={e => setForm(f => ({ ...f, price: e.target.value }))} />
              </label>
            </div>
            <button disabled={saving} className="btn-primary w-full py-2.5 rounded-xl text-sm">Save product</button>
          </form>
        </div>
      )}
    </div>
  )
}
