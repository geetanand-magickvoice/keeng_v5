import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { Check, Loader2, Plus } from 'lucide-react'
import useDismiss from '../../hooks/useDismiss'

/** Invite salon field: blank input first; pick existing or add new. */
export default function SalonInviteSelect({
  value,
  onChange,
  options,
  onCreate,
  placeholder = 'Salon name',
  className = '',
  disabled = false,
}) {
  const [open, setOpen] = useState(false)
  const [text, setText] = useState('')
  const [creating, setCreating] = useState(false)
  const [menuStyle, setMenuStyle] = useState(null)
  const rootRef = useRef(null)
  const menuRef = useRef(null)
  const inputRef = useRef(null)
  useDismiss(rootRef, open, () => setOpen(false), menuRef)
  const selected = options.find(option => String(option.value) === String(value))
  const needle = text.trim().toLowerCase()
  const shown = options.filter(option => !needle || option.label.toLowerCase().includes(needle))
  const canCreate = Boolean(needle && onCreate && !options.some(o => o.label.toLowerCase() === needle))

  useEffect(() => {
    if (open) return
    setText(selected?.label || '')
  }, [selected?.label, selected?.value, open, value])

  const placeMenu = () => {
    const el = rootRef.current
    if (!el) return
    const rect = el.getBoundingClientRect()
    const gap = 4
    const maxH = 260
    const spaceBelow = window.innerHeight - rect.bottom - gap
    const spaceAbove = rect.top - gap
    const openUp = spaceBelow < Math.min(maxH, 180) && spaceAbove > spaceBelow
    const height = Math.min(maxH, openUp ? spaceAbove : spaceBelow)
    setMenuStyle({
      position: 'fixed',
      left: rect.left,
      width: rect.width,
      zIndex: 80,
      ...(openUp
        ? { bottom: window.innerHeight - rect.top + gap, maxHeight: height }
        : { top: rect.bottom + gap, maxHeight: height }),
    })
  }

  useLayoutEffect(() => {
    if (!open) return
    placeMenu()
  }, [open, shown.length, text])

  useEffect(() => {
    if (!open) return
    const onReposition = () => placeMenu()
    window.addEventListener('resize', onReposition)
    window.addEventListener('scroll', onReposition, true)
    return () => {
      window.removeEventListener('resize', onReposition)
      window.removeEventListener('scroll', onReposition, true)
    }
  }, [open])

  const addSalon = async () => {
    const name = text.trim()
    if (!name || !onCreate || creating) return
    setCreating(true)
    try {
      const created = await onCreate(name)
      if (created?.id) {
        onChange(created.id)
        setText(created.name || name)
        setOpen(false)
      }
    } finally {
      setCreating(false)
    }
  }

  const pick = (option) => {
    onChange(option.value)
    setText(option.label)
    setOpen(false)
  }

  return (
    <div ref={rootRef} className={`relative ${className}`}>
      <div className="flex gap-1.5">
        <input
          ref={inputRef}
          type="text"
          disabled={disabled}
          value={text}
          placeholder={placeholder}
          onFocus={() => setOpen(true)}
          onChange={e => {
            const next = e.target.value
            setText(next)
            setOpen(true)
            if (selected && next !== selected.label) onChange('')
          }}
          onKeyDown={e => {
            if (e.key === 'Enter') {
              e.preventDefault()
              if (canCreate) addSalon()
              else if (shown[0]) pick(shown[0])
            }
          }}
          className="input-field text-sm flex-1 min-w-0 disabled:opacity-60"
          style={{ minHeight: 38 }}
        />
        <button
          type="button"
          disabled={disabled || creating || !canCreate}
          onClick={addSalon}
          className="px-2.5 rounded-xl disabled:opacity-40 flex-shrink-0 inline-flex items-center justify-center"
          style={{
            minHeight: 38,
            minWidth: 38,
            background: canCreate ? 'var(--success-soft)' : 'var(--bg-2)',
            color: canCreate ? 'var(--success)' : 'var(--text-muted)',
            border: `1px solid ${canCreate ? 'var(--success)' : 'var(--border)'}`,
          }}
          aria-label="Add salon"
          title={canCreate ? `Add “${text.trim()}”` : 'Type a new salon name'}
        >
          {creating ? <Loader2 size={16} className="animate-spin" /> : <Check size={16} strokeWidth={2.5} />}
        </button>
      </div>
      {open && !disabled && menuStyle && createPortal(
        <div
          ref={menuRef}
          className="rounded-xl p-1.5 overflow-auto"
          style={{
            ...menuStyle,
            background: 'var(--panel)',
            border: '1px solid var(--border)',
            boxShadow: '0 12px 32px rgba(0,0,0,.18)',
          }}
        >
          {canCreate && (
            <button
              type="button"
              onClick={addSalon}
              className="w-full text-left px-2.5 py-2 rounded-lg text-sm text-fg flex items-center gap-2"
              style={{ background: 'var(--brand-soft)' }}
            >
              <Plus size={14} />
              Add “{text.trim()}”
            </button>
          )}
          {shown.map(option => {
            const on = String(option.value) === String(value)
            return (
              <button
                type="button"
                key={String(option.value)}
                onClick={() => pick(option)}
                className="w-full text-left px-2.5 py-2 rounded-lg text-sm text-fg"
                style={on ? { background: 'var(--brand-soft)' } : undefined}
              >
                {option.label}
              </button>
            )
          })}
          {!shown.length && !canCreate && (
            <p className="text-[12px] text-fg-muted px-2 py-2">Type a salon name to add one.</p>
          )}
        </div>,
        document.body,
      )}
    </div>
  )
}
