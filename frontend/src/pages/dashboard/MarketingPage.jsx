import { useCallback, useEffect, useState } from 'react'
import { get, post, put } from '../../lib/api'
import DataTable from '../../components/ui/DataTable'
import SearchSelect from '../../components/ui/SearchSelect'
import { useAuth } from '../../store/auth'
import { SalonPicker, useDeskSalon } from './useDeskSalon.jsx'

const empty = { name: '', channel: 'email', audience: 'due', message: '' }
const audienceLabel = {
  due: 'Winback / repeat',
  all: 'Offers — all customers',
  birthday: 'Special days — birthday in 14 days',
  recent: 'Seen this week',
}
const TABS = [
  { id: 'messages', label: 'Messages' },
  { id: 'campaigns', label: 'Campaigns' },
  { id: 'whatsapp', label: 'WhatsApp' },
]
const toggles = [
  ['sendConfirmation', 'Confirmation', 'When a visit is booked'],
  ['sendReminder', 'Reminder', 'Before the appointment'],
  ['sendReschedule', 'Reschedule', 'When the time moves'],
  ['sendInvoice', 'Invoice', 'When the bill is paid'],
  ['sendFeedback', 'Feedback', 'After the visit'],
  ['sendReview', 'Google review', 'Asks for a review of the salon'],
  ['sendWinback', 'Winback / repeat', 'Customers who have not come back'],
  ['sendBirthday', 'Special days', 'On the customer’s birthday'],
]

export default function MarketingPage() {
  const role = useAuth(s => s.user?.role)
  const canKey = ['platform_admin', 'super_admin', 'admin'].includes(role)
  const desk = useDeskSalon()
  const [rows, setRows] = useState([])
  const [messages, setMessages] = useState([])
  const [settings, setSettings] = useState(null)
  const [form, setForm] = useState(empty)
  const [error, setError] = useState('')
  const [saving, setSaving] = useState(false)
  const [sendingId, setSendingId] = useState('')
  const [rowError, setRowError] = useState({})
  const [notice, setNotice] = useState('')
  const [tab, setTab] = useState('campaigns')

  const load = useCallback(() => {
    if (!desk.salonId) return
    Promise.all([
      get(`/campaigns?salonId=${desk.salonId}`),
      get(`/whatsapp/messages?salonId=${desk.salonId}`).catch(() => []),
      get(`/whatsapp/settings?salonId=${desk.salonId}`).catch(() => null),
    ]).then(([campaigns, log, messaging]) => {
      setRows(campaigns)
      setMessages(log || [])
      if (messaging) {
        setSettings(prev => prev && prev.salonId === messaging.salonId ? { ...messaging, apiPassword: prev.apiPassword || '' } : { ...messaging, apiPassword: '' })
      }
    }).catch(err => setError(err.message))
  }, [desk.salonId])
  useEffect(load, [load])

  const saveSettings = async (e) => {
    e.preventDefault()
    setSaving(true)
    setError('')
    try {
      const body = {
        enabled: settings.enabled,
        googleReviewUrl: settings.googleReviewUrl || '',
        reminderHours: Number(settings.reminderHours),
        feedbackHours: Number(settings.feedbackHours),
        winbackDays: Number(settings.winbackDays),
        sendConfirmation: settings.sendConfirmation,
        sendReminder: settings.sendReminder,
        sendReschedule: settings.sendReschedule,
        sendInvoice: settings.sendInvoice,
        sendFeedback: settings.sendFeedback,
        sendReview: settings.sendReview,
        sendWinback: settings.sendWinback,
        sendBirthday: settings.sendBirthday,
      }
      if (canKey) {
        body.projectId = settings.projectId || ''
        if (settings.apiPassword) body.apiPassword = settings.apiPassword
      }
      const saved = await put(`/whatsapp/settings?salonId=${desk.salonId}`, body)
      setSettings({ ...saved, apiPassword: '' })
      setNotice('WhatsApp settings saved.')
    } catch (err) {
      setError(err.message)
    } finally {
      setSaving(false)
    }
  }

  const save = async (e) => {
    e.preventDefault()
    setSaving(true)
    setError('')
    try {
      await post('/campaigns', { ...form, salonId: desk.salonId, name: form.name.trim(), message: form.message.trim() })
      setForm(empty)
      load()
    } catch (err) {
      setError(err.message)
    } finally {
      setSaving(false)
    }
  }

  const send = async (row) => {
    setSendingId(row.id)
    setRowError(current => ({ ...current, [row.id]: '' }))
    setError('')
    try {
      const saved = await post(`/campaigns/${row.id}/send`)
      setNotice(row.channel === 'whatsapp' ? `WhatsApp sent to ${saved.recipientCount} customer${saved.recipientCount === 1 ? '' : 's'}.` : 'Campaign recorded.')
      load()
    } catch (err) {
      setRowError(current => ({ ...current, [row.id]: err.message }))
    } finally {
      setSendingId('')
    }
  }

  const runDue = async () => {
    setError('')
    try {
      const result = await post(`/whatsapp/dispatch?salonId=${desk.salonId}`)
      setNotice(result.sent ? `Sent ${result.sent} due message${result.sent === 1 ? '' : 's'}.` : 'Nothing was due.')
      load()
    } catch (err) {
      setError(err.message)
    }
  }

  const set = (key, value) => setSettings(current => ({ ...current, [key]: value }))
  const modeText = !settings ? ''
    : settings.mode === 'sandesh'
      ? 'Booking, reminder, reschedule, bill, feedback, and review messages go to the customer on WhatsApp. Offer campaigns are not sent yet.'
      : settings.mode === 'meta'
        ? 'Delivery is live through Meta WhatsApp.'
        : settings.mode === 'aisensy'
          ? 'Delivery is live through AiSensy.'
          : 'Messages are saved in the log until a WhatsApp provider is configured.'

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <h1 className="text-[22px] font-semibold text-fg tracking-tight">Marketing</h1>
          <p className="text-[13px] text-fg-muted mt-0.5 max-w-3xl">
            Email and SMS campaigns for this salon. WhatsApp sending stays optional.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <SalonPicker {...desk} />
          {tab !== 'campaigns' && (
            <button type="button" className="btn-primary text-sm px-3 py-2 rounded-xl" onClick={runDue}>Send due messages</button>
          )}
        </div>
      </div>

      <div className="flex gap-1 p-1 rounded-xl w-fit max-w-full overflow-x-auto" style={{ background: 'var(--bg-2)', border: '1px solid var(--border)' }}>
        {TABS.map(item => (
          <button
            key={item.id}
            type="button"
            onClick={() => { setTab(item.id); setError(''); setNotice('') }}
            className="px-3 py-1.5 rounded-lg text-[13px] font-medium whitespace-nowrap"
            style={tab === item.id
              ? { background: 'var(--brand)', color: 'var(--invert-text, #fff)' }
              : { color: 'var(--text-secondary)' }}
          >
            {item.label}
          </button>
        ))}
      </div>

      {settings && tab !== 'campaigns' && (
        <p className="text-[12.5px] rounded-xl px-3 py-2 text-fg-2" style={{ background: 'var(--bg-2)', border: '1px solid var(--border)' }}>
          {modeText}
        </p>
      )}
      {error && <p className="text-sm rounded-xl px-3 py-2" style={{ color: 'var(--danger)', background: 'var(--danger-soft)' }}>{error}</p>}
      {notice && <p className="text-sm text-fg-2">{notice}</p>}

      {tab === 'messages' && !settings && (
        <p className="text-sm text-fg-2">WhatsApp settings are not available for this salon. Use Campaigns for email and SMS.</p>
      )}

      {tab === 'messages' && settings && (
        <form onSubmit={saveSettings} className="grid lg:grid-cols-[minmax(0,1.35fr)_minmax(280px,0.75fr)] gap-4 items-start">
          <section className="rounded-2xl p-5 space-y-4" style={{ background: 'var(--card-bg)', border: '1px solid var(--card-border)' }}>
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div>
                <p className="text-[15px] font-semibold text-fg">Automatic messages</p>
                <p className="text-[12.5px] text-fg-muted mt-0.5">Choose which WhatsApp notes this salon sends.</p>
              </div>
              <label className="text-[13px] text-fg-2 inline-flex items-center gap-2 rounded-xl px-3 py-1.5" style={{ background: 'var(--bg-2)' }}>
                <input type="checkbox" checked={settings.enabled} onChange={e => set('enabled', e.target.checked)} />
                WhatsApp on
              </label>
            </div>
            <div className="grid sm:grid-cols-2 gap-2">
              {toggles.map(([key, label, desc]) => (
                <label key={key} className="flex items-center justify-between gap-3 rounded-xl px-3 py-2.5" style={{ background: 'var(--bg-2)' }}>
                  <span className="min-w-0">
                    <span className="block text-[13px] font-medium text-fg leading-snug">{label}</span>
                    <span className="block text-[12px] text-fg-muted leading-snug">{desc}</span>
                  </span>
                  <input type="checkbox" className="flex-shrink-0" checked={Boolean(settings[key])} onChange={e => set(key, e.target.checked)} />
                </label>
              ))}
            </div>
            <div className="grid sm:grid-cols-3 gap-3">
              <label className="text-[12px] text-fg-muted">Remind (hours before)
                <input type="number" min="1" max="72" className="input-field text-sm mt-1" value={settings.reminderHours} onChange={e => set('reminderHours', e.target.value)} />
              </label>
              <label className="text-[12px] text-fg-muted">Feedback (hours after)
                <input type="number" min="1" max="72" className="input-field text-sm mt-1" value={settings.feedbackHours} onChange={e => set('feedbackHours', e.target.value)} />
              </label>
              <label className="text-[12px] text-fg-muted">Winback after (days)
                <input type="number" min="7" max="365" className="input-field text-sm mt-1" value={settings.winbackDays} onChange={e => set('winbackDays', e.target.value)} />
              </label>
            </div>
          </section>

          <section className="rounded-2xl p-5 space-y-4" style={{ background: 'var(--card-bg)', border: '1px solid var(--card-border)' }}>
            <div>
              <p className="text-[15px] font-semibold text-fg">Salon setup</p>
              <p className="text-[12.5px] text-fg-muted mt-0.5">Review link and WhatsApp connection for this salon.</p>
            </div>
            <label className="block text-[12px] text-fg-muted">Google review link
              <input className="input-field text-sm mt-1" placeholder="https://g.page/r/..." value={settings.googleReviewUrl || ''} onChange={e => set('googleReviewUrl', e.target.value)} />
            </label>
            {canKey && (
              <div className="space-y-3">
                <label className="block text-[12px] text-fg-muted">AiSensy project id (optional)
                  <input className="input-field text-sm mt-1" value={settings.projectId || ''} onChange={e => set('projectId', e.target.value)} placeholder="Uses the Keeng account if blank" />
                </label>
                <label className="block text-[12px] text-fg-muted">API password {settings.hasApiPassword ? '(saved)' : ''}
                  <input type="password" className="input-field text-sm mt-1" value={settings.apiPassword || ''} onChange={e => set('apiPassword', e.target.value)} placeholder={settings.hasApiPassword ? 'Leave blank to keep' : 'Project API password'} />
                </label>
              </div>
            )}
            <div className="rounded-xl px-3 py-2.5 space-y-1" style={{ background: 'var(--bg-2)' }}>
              <p className="text-[11px] text-fg-muted">Webhook</p>
              <p className="text-[12px] text-fg-2 break-all">{settings.webhookUrl}</p>
              <p className="text-[11px] text-fg-muted pt-1">Templates</p>
              <p className="text-[12px] text-fg-2">{settings.templates.join(', ')}</p>
            </div>
            <button disabled={saving} className="btn-primary w-full px-3 py-2.5 rounded-xl text-sm">Save WhatsApp</button>
          </section>
        </form>
      )}

      {tab === 'campaigns' && (
      <section className="rounded-2xl p-5 space-y-4" style={{ background: 'var(--card-bg)', border: '1px solid var(--card-border)' }}>
        <div>
          <p className="text-[15px] font-semibold text-fg">Campaigns</p>
          <p className="text-[12.5px] text-fg-muted mt-0.5">Write an offer, save it as a draft, then record an email or SMS send. WhatsApp is optional.</p>
        </div>
        <form onSubmit={save} className="space-y-3">
          <div className="grid lg:grid-cols-[minmax(0,1fr)_180px_minmax(180px,240px)] gap-2">
            <input required className="input-field text-sm" placeholder="Campaign name" value={form.name} onChange={e => setForm(f => ({ ...f, name: e.target.value }))} />
            <SearchSelect
              value={form.channel}
              onChange={channel => setForm(f => ({ ...f, channel }))}
              options={[{ value: 'email', label: 'Email' }, { value: 'sms', label: 'SMS (record only)' }, { value: 'whatsapp', label: 'WhatsApp' }]}
            />
            <SearchSelect
              value={form.audience}
              onChange={audience => setForm(f => ({ ...f, audience }))}
              options={Object.entries(audienceLabel).map(([value, label]) => ({ value, label }))}
            />
          </div>
          <textarea required className="input-field text-sm min-h-[88px]" placeholder="Message. {name} and {salon} are filled in." value={form.message} onChange={e => setForm(f => ({ ...f, message: e.target.value }))} />
          <button disabled={saving || !desk.salonId} className="btn-primary px-3 py-2 rounded-xl text-sm">Save draft</button>
        </form>
        <DataTable
          rows={rows}
          keyField="id"
          empty="No campaigns yet."
          columns={[
            { key: 'name', label: 'Name', render: row => <span className="text-fg font-semibold">{row.name}</span> },
            { key: 'channel', label: 'Channel', render: row => <span className="text-[11px] uppercase">{row.channel}</span> },
            { key: 'audience', label: 'Audience', render: row => audienceLabel[row.audience] || row.audience },
            { key: 'message', label: 'Message', render: row => <span className="text-fg-2 line-clamp-2">{row.message}</span> },
            { key: 'recipientCount', label: 'Recipients', align: 'right' },
            { key: 'status', label: 'Status', render: row => <span className="text-[11px] uppercase">{row.status}</span> },
            {
              key: 'actions',
              label: 'Actions',
              render: row => (
                <div onClick={e => e.stopPropagation()}>
                  {row.status === 'draft' && (
                    <button type="button" disabled={sendingId === row.id} className="btn-ghost text-[12px] px-2 py-1 rounded-lg" onClick={() => send(row)}>
                      {sendingId === row.id ? 'Sending…' : row.channel === 'whatsapp' ? 'Send on WhatsApp' : 'Record send'}
                    </button>
                  )}
                  {row.status === 'draft' && row.recipientCount === 0 && !rowError[row.id] && (
                    <p className="text-[11px] mt-1 max-w-[200px]" style={{ color: 'var(--danger)' }}>
                      {row.audience === 'due'
                        ? 'No one is due yet.'
                        : 'No customers match this audience.'}
                    </p>
                  )}
                  {rowError[row.id] && <p className="text-[11px] mt-1" style={{ color: 'var(--danger)' }}>{rowError[row.id]}</p>}
                </div>
              ),
            },
          ]}
        />
      </section>
      )}

      {tab === 'whatsapp' && (
      <section className="rounded-2xl p-5 space-y-3" style={{ background: 'var(--card-bg)', border: '1px solid var(--card-border)' }}>
        <div>
          <p className="text-[15px] font-semibold text-fg">Recent WhatsApp</p>
          <p className="text-[12.5px] text-fg-muted mt-0.5">Messages sent and received for this salon.</p>
        </div>
        <DataTable
          rows={messages}
          keyField="id"
          empty="No WhatsApp messages yet."
          columns={[
            { key: 'direction', label: 'Dir.', render: row => row.direction === 'in' ? 'In' : 'Out' },
            { key: 'kind', label: 'Kind', render: row => row.kind.replaceAll('_', ' ') },
            { key: 'phone', label: 'Phone' },
            { key: 'status', label: 'Status' },
            { key: 'body', label: 'Message', render: row => <span className="text-fg-2 whitespace-pre-wrap line-clamp-3">{row.body}</span> },
          ]}
        />
      </section>
      )}
    </div>
  )
}
