import { useEffect } from 'react'

// Calls onClose on a pointer press outside `ref` (and optional `extraRef`) or on Escape while `open`.
export default function useDismiss(ref, open, onClose, extraRef) {
  useEffect(() => {
    if (!open) return
    const inside = (node, target) => node?.current?.contains(target)
    const onPointer = e => {
      if (inside(ref, e.target) || inside(extraRef, e.target)) return
      onClose()
    }
    const onKey = e => { if (e.key === 'Escape') onClose() }
    document.addEventListener('pointerdown', onPointer)
    document.addEventListener('keydown', onKey)
    return () => {
      document.removeEventListener('pointerdown', onPointer)
      document.removeEventListener('keydown', onKey)
    }
  }, [ref, extraRef, open, onClose])
}
