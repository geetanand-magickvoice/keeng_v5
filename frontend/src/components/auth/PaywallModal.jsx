import { Lock } from 'lucide-react'
import { Modal } from '../ui/Modal'

const inr = new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR', maximumFractionDigits: 0 })

export default function PaywallModal({ title, message, amount, onClose }) {
  return (
    <Modal title={title || 'Upgrade to Pro'} subtitle="Ask the Platform Admin to activate Pro after payment." onClose={onClose}>
      <div className="space-y-4">
        <div className="flex items-start gap-3">
          <Lock size={20} className="mt-0.5 text-fg-muted" />
          <p className="text-sm text-fg">{message}</p>
        </div>
        {amount != null && (
          <p className="text-[22px] font-bold text-fg">{inr.format(amount)} <span className="text-sm font-medium text-fg-muted">to activate Pro</span></p>
        )}
        <button type="button" className="btn-primary w-full px-4 py-2.5 rounded-xl text-sm" onClick={onClose}>
          Close
        </button>
      </div>
    </Modal>
  )
}
