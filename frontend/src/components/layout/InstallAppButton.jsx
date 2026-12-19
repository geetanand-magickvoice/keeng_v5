import { Download } from 'lucide-react'
import usePwaInstall from '../../hooks/usePwaInstall'

/** Shows only when Chrome/Edge offers the native install prompt. */
export default function InstallAppButton({ className = '' }) {
  const { canInstall, install } = usePwaInstall()
  if (!canInstall) return null

  return (
    <button
      type="button"
      onClick={() => install()}
      title="Install Keeng"
      aria-label="Install Keeng app"
      className={`hidden sm:inline-flex items-center gap-1.5 rounded-xl px-2.5 h-9 text-[12.5px] font-semibold text-fg-2 hover:text-fg hover:bg-fg/5 transition-all ${className}`}
    >
      <Download size={15} strokeWidth={2.25} />
      Install
    </button>
  )
}
