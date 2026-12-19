export default function DataTable({
  columns,
  rows,
  empty = 'No data.',
  onRowClick,
  keyField = 'id',
  loading = false,
  compact = false,
  rowStyle,
}) {
  if (loading) {
    return <div className="h-40 rounded-2xl animate-pulse" style={{ background: 'var(--surface)' }} />
  }

  const list = rows || []
  const cell = (col, row) => (col.render ? col.render(row) : row[col.key] ?? '—')

  if (list.length === 0) {
    return (
      <div
        className={`px-3 py-8 text-center text-sm text-fg-muted ${compact ? 'rounded-xl' : 'rounded-2xl'}`}
        style={compact
          ? { background: 'var(--bg-2)' }
          : { border: '1px solid var(--card-border)', background: 'var(--card-bg)' }}
      >
        {empty}
      </div>
    )
  }

  return (
    <>
      {/* Small screens: stacked cards (skip for compact nested tables) */}
      {!compact && (
        <div className="md:hidden space-y-2.5">
          {list.map(row => {
            const key = row[keyField] ?? row.id
            const primary = columns[0]
            const statusCol = columns.find(col => col.key === 'status')
            const actionsCol = columns.find(col => col.key === 'actions')
            const details = columns.filter(col => col !== primary && col !== statusCol && col !== actionsCol)

            return (
              <div
                key={key}
                role={onRowClick ? 'button' : undefined}
                tabIndex={onRowClick ? 0 : undefined}
                onClick={onRowClick ? () => onRowClick(row) : undefined}
                onKeyDown={onRowClick ? (e) => {
                  if (e.key === 'Enter' || e.key === ' ') {
                    e.preventDefault()
                    onRowClick(row)
                  }
                } : undefined}
                className={`rounded-2xl p-3.5 space-y-2.5 ${onRowClick ? 'cursor-pointer' : ''}`}
                style={{ border: '1px solid var(--card-border)', background: 'var(--card-bg)', ...(rowStyle ? rowStyle(row) : null) }}
              >
                <div className="flex items-start justify-between gap-3 min-w-0">
                  <div className="min-w-0 text-[14px] font-semibold text-fg leading-snug">
                    {primary ? cell(primary, row) : null}
                  </div>
                  {statusCol && (
                    <div className="flex-shrink-0 max-w-[55%] text-right">
                      {cell(statusCol, row)}
                    </div>
                  )}
                </div>

                {details.length > 0 && (
                  <dl className="grid grid-cols-1 gap-1.5">
                    {details.map(col => (
                      <div key={col.key} className="flex items-baseline justify-between gap-3 min-w-0">
                        <dt className="text-[11px] font-semibold uppercase tracking-wide text-fg-muted flex-shrink-0">
                          {col.label}
                        </dt>
                        <dd className="text-[13px] text-fg text-right min-w-0 break-words">
                          {cell(col, row)}
                        </dd>
                      </div>
                    ))}
                  </dl>
                )}

                {actionsCol && (
                  <div className="flex justify-end pt-0.5" onClick={e => e.stopPropagation()}>
                    {cell(actionsCol, row)}
                  </div>
                )}
              </div>
            )
          })}
        </div>
      )}

      <div
        className={`${compact ? 'block' : 'hidden md:block'} overflow-x-auto ${compact ? 'rounded-xl' : 'rounded-2xl'}`}
        style={compact
          ? undefined
          : { border: '1px solid var(--card-border)', background: 'var(--card-bg)' }}
      >
        <table className={`w-full data-table text-sm ${compact ? 'data-table-compact' : ''}`}>
          <thead>
            <tr>
              {columns.map(col => (
                <th
                  key={col.key}
                  className={col.align === 'right' ? 'text-right' : col.align === 'center' ? 'text-center' : 'text-left'}
                  style={col.width ? { width: col.width } : undefined}
                >
                  {col.label}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {list.map(row => (
              <tr
                key={row[keyField] ?? row.id}
                onClick={onRowClick ? () => onRowClick(row) : undefined}
                style={rowStyle ? rowStyle(row) : undefined}
              >
                {columns.map(col => (
                  <td
                    key={col.key}
                    className={col.align === 'right' ? 'text-right' : col.align === 'center' ? 'text-center' : 'text-left'}
                    style={{ cursor: col.stopRowClick || !onRowClick ? 'default' : 'pointer' }}
                    onClick={col.stopRowClick ? e => e.stopPropagation() : undefined}
                  >
                    {cell(col, row)}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  )
}
