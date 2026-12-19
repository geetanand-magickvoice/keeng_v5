import DataTable from '../ui/DataTable'

const STATUS_STYLE = {
  confirmed: { bg: 'var(--success-soft)', color: 'var(--success)', label: 'Confirmed' },
  booked: { bg: 'var(--success-soft)', color: 'var(--success)', label: 'Confirmed' },
  walk_in: { bg: 'var(--surface)', color: 'var(--text-primary)', label: 'Walk-in' },
  reminder: { bg: 'var(--warning-soft)', color: 'var(--warning)', label: 'Reminder sent' },
  checked_in: { bg: 'var(--info-soft, rgba(59,130,246,0.12))', color: 'var(--info)', label: 'Checked in' },
  in_service: { bg: 'var(--brand-soft)', color: 'var(--text-primary)', label: 'In service' },
  completed: { bg: 'var(--surface)', color: 'var(--text-muted)', label: 'Done' },
  billed: { bg: 'var(--surface)', color: 'var(--text-muted)', label: 'Billed' },
}

function statusMeta(row) {
  if (row.source === 'walk_in') return STATUS_STYLE.walk_in
  return STATUS_STYLE[row.status] || { bg: 'var(--surface)', color: 'var(--text-muted)', label: String(row.status || '').replace(/_/g, ' ') }
}

/** Today's appointments — same DataTable layout as the appointments page. */
export function TodayAppointmentsCard({ rows = [], title = "Today's appointments", emptyHint }) {
  const dateLabel = new Date().toLocaleDateString('en-IN', { weekday: 'short', day: 'numeric', month: 'short' })
  const list = rows.map((row, i) => ({ ...row, id: row.id || `${row.time}-${row.customer}-${i}` }))
  return (
    <div className="space-y-3">
      <div className="flex items-center justify-between gap-3 px-0.5">
        <p className="text-[15px] font-semibold text-fg">{title}</p>
        <p className="text-[12.5px] text-fg-muted">{dateLabel}</p>
      </div>
      <DataTable
        rows={list}
        keyField="id"
        empty={emptyHint || 'New bookings show up here as soon as they are saved.'}
        columns={[
          { key: 'customer', label: 'Customer', render: row => row.customer || row.customerName || '—' },
          {
            key: 'service',
            label: 'Service',
            render: row => {
              const mins = row.durationMinutes || row.duration_minutes
              const name = row.service || row.serviceName || '—'
              const line = mins ? `${name} · ${mins} min` : name
              return row.source === 'online' ? `${line} · Online` : line
            },
          },
          { key: 'time', label: 'When', render: row => row.time || '—' },
          { key: 'staff', label: 'Staff', render: row => row.staff || row.staffName || 'Unassigned' },
          {
            key: 'status',
            label: 'Status',
            render: row => {
              const st = statusMeta(row)
              return (
                <span
                  className="text-[11px] font-semibold px-2 py-1 rounded-md capitalize whitespace-nowrap"
                  style={{ background: st.bg, color: st.color }}
                >
                  {st.label}
                </span>
              )
            },
          },
        ]}
      />
    </div>
  )
}
