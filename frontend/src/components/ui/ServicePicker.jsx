import { useEffect, useMemo, useState } from 'react'
import { Check, Search } from 'lucide-react'
import { categoryShortName } from '../../data/serviceCatalogue'

const inr = new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR', maximumFractionDigits: 0 })
const SELECT = 'var(--brand, #3B82F6)'
const SELECT_SOFT = 'color-mix(in srgb, var(--brand, #3B82F6) 12%, transparent)'

function groupServices(services, categories) {
  const list = (services || []).filter(s => s.isActive !== false)
  const catMap = new Map((categories || []).map(c => [String(c.id), c]))
  const order = new Map((categories || []).map((c, i) => [c.name, c.sortOrder ?? i]))
  const groups = new Map()

  for (const service of list) {
    const cat = service.categoryId ? catMap.get(String(service.categoryId)) : null
    const key = cat?.name || service.category || 'General'
    if (!groups.has(key)) {
      groups.set(key, {
        name: key,
        sortOrder: order.has(key) ? order.get(key) : 999,
        services: [],
      })
    }
    groups.get(key).services.push(service)
  }

  return [...groups.values()].sort((a, b) => {
    if (a.sortOrder !== b.sortOrder) return a.sortOrder - b.sortOrder
    return a.name.localeCompare(b.name)
  })
}

export default function ServicePicker({
  services,
  categories = [],
  value,
  selectedIds,
  onChange,
  emptyHint,
  hidePrice = false,
}) {
  const [query, setQuery] = useState('')
  const groups = useMemo(() => groupServices(services, categories), [services, categories])
  const multi = Array.isArray(selectedIds)
    ? new Set(selectedIds.map(id => String(id)))
    : null

  const [activeCategory, setActiveCategory] = useState(null)
  const q = query.trim().toLowerCase()

  const filteredGroups = useMemo(() => {
    if (!q) return groups
    return groups
      .map(group => ({
        ...group,
        services: group.services.filter(s =>
          s.name.toLowerCase().includes(q)
          || group.name.toLowerCase().includes(q)
          || categoryShortName(group.name).toLowerCase().includes(q)
        ),
      }))
      .filter(group => group.services.length > 0)
  }, [groups, q])

  useEffect(() => {
    if (!filteredGroups.length) {
      setActiveCategory(null)
      return
    }
    setActiveCategory(prev => (filteredGroups.some(g => g.name === prev) ? prev : filteredGroups[0].name))
  }, [filteredGroups])

  if (groups.length === 0) {
    return emptyHint
      ? <p className="text-[12px] text-fg-muted mt-1">{emptyHint}</p>
      : null
  }

  const active = filteredGroups.find(g => g.name === activeCategory) || filteredGroups[0]
  const list = q
    ? filteredGroups.flatMap(group => group.services.map(s => ({ ...s, _group: group.name })))
    : (active?.services || []).map(s => ({ ...s, _group: active.name }))

  return (
    <div className="space-y-3">
      <div className="relative">
        <Search size={15} className="absolute left-3 top-1/2 -translate-y-1/2 text-fg-muted pointer-events-none" />
        <input
          type="search"
          value={query}
          onChange={e => setQuery(e.target.value)}
          placeholder="Search by service name"
          className="input-field text-sm w-full pl-9"
          aria-label="Search service"
        />
      </div>

      {!q && (
        <div className="flex flex-wrap gap-1">
          {groups.map(group => {
            const selected = active && group.name === active.name
            return (
              <button
                type="button"
                key={group.name}
                onClick={() => setActiveCategory(group.name)}
                className="px-2 py-1 rounded-md text-[11.5px] font-medium whitespace-nowrap transition-colors"
                style={selected
                  ? { background: SELECT, color: '#fff' }
                  : { background: 'var(--surface)', color: 'var(--text-secondary)', border: '1px solid var(--border)' }}
              >
                {categoryShortName(group.name)}
              </button>
            )
          })}
        </div>
      )}

      <div
        className="rounded-xl overflow-hidden"
        style={{ border: '1px solid var(--border)', background: 'var(--card-bg, #fff)' }}
      >
        <div
          className="px-3 py-2 flex items-center justify-between gap-2"
          style={{ borderBottom: '1px solid var(--border)', background: 'var(--surface)' }}
        >
          <p className="text-[12px] font-semibold text-fg truncate">
            {q ? `Results for “${query.trim()}”` : (active?.name || 'Services')}
          </p>
          <p className="text-[11px] text-fg-muted tabular-nums flex-shrink-0">
            {list.length} {list.length === 1 ? 'service' : 'services'}
          </p>
        </div>

        {!list.length ? (
          <p className="text-[12.5px] text-fg-muted px-3 py-5 text-center">
            {q ? `No services match “${query.trim()}”.` : 'No services in this category.'}
          </p>
        ) : (
          <div className="max-h-[320px] overflow-y-auto divide-y" style={{ borderColor: 'var(--border)' }}>
            {list.map(service => {
              const selected = multi
                ? multi.has(String(service.id))
                : String(service.id) === String(value)
              return (
                <button
                  type="button"
                  key={service.id}
                  onClick={() => onChange(service.id)}
                  aria-pressed={selected}
                  className="w-full text-left px-3 py-2.5 flex items-center gap-3 transition-colors hover:opacity-95"
                  style={selected ? { background: SELECT_SOFT } : undefined}
                >
                  <span
                    className="w-4 h-4 rounded flex-shrink-0 flex items-center justify-center"
                    style={selected
                      ? { background: SELECT, color: '#fff' }
                      : { border: '1.5px solid var(--border)', background: 'transparent' }}
                  >
                    {selected && <Check size={10} strokeWidth={3} />}
                  </span>
                  <span className="min-w-0 flex-1">
                    <span className="block text-[13px] font-medium text-fg truncate">{service.name}</span>
                    {q && (
                      <span className="block text-[11px] text-fg-muted mt-0.5">
                        {categoryShortName(service._group || service.category || '')}
                      </span>
                    )}
                  </span>
                  <span className="text-right flex-shrink-0">
                    {service.priceLabel ? (
                      <span className="block text-[12px] font-semibold text-fg">{service.priceLabel}</span>
                    ) : hidePrice ? (
                      <span className="block text-[11px] text-fg-muted">Amount entered on the visit</span>
                    ) : (
                      <span className="block text-[13px] font-semibold text-fg tabular-nums">{inr.format(service.price)}</span>
                    )}
                    <span className="block text-[11px] text-fg-muted tabular-nums">{service.durationMinutes} min</span>
                  </span>
                </button>
              )
            })}
          </div>
        )}
      </div>
    </div>
  )
}
