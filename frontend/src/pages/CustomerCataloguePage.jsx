import { useEffect, useMemo, useRef, useState } from 'react'
import { useParams, useSearchParams } from 'react-router-dom'
import { ArrowRight, Clock, Heart, MapPin, Menu, Phone, Scissors, Search, ShieldCheck, ShoppingCart, X } from 'lucide-react'
import { get, post } from '../lib/api'
import { categoryIcon, categoryShortName } from '../data/serviceCatalogue'
import logoBlack from '../assets/logo-blacks.png'
import { catalogueKey } from '../lib/paths'
import heroImg from '../assets/catalogue/hero.jpg'
import haircutImg from '../assets/catalogue/haircut.jpg'
import haircut2Img from '../assets/catalogue/haircut-2.jpg'
import washImg from '../assets/catalogue/wash.jpg'
import spaImg from '../assets/catalogue/spa.jpg'
import colorImg from '../assets/catalogue/color.jpg'
import straightenImg from '../assets/catalogue/straighten.jpg'
import beardImg from '../assets/catalogue/beard.jpg'
import facialImg from '../assets/catalogue/facial.jpg'
import nailsImg from '../assets/catalogue/nails.jpg'
import waxImg from '../assets/catalogue/wax.jpg'
import makeupImg from '../assets/catalogue/makeup.jpg'
import extensionsImg from '../assets/catalogue/extensions.jpg'
import packageImg from '../assets/catalogue/package.jpg'

const inr = new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR', maximumFractionDigits: 0 })

const CATEGORY_PHOTOS = {
  scissors: [haircutImg, haircut2Img],
  droplets: [washImg],
  sparkles: [spaImg, packageImg],
  palette: [colorImg],
  wind: [straightenImg],
  user: [beardImg, haircut2Img],
  smile: [facialImg],
  hand: [nailsImg],
  thread: [waxImg],
  lipstick: [makeupImg],
  layers: [straightenImg, washImg],
  gift: [packageImg, spaImg],
}

function servicePhoto(icon, id) {
  const photos = CATEGORY_PHOTOS[icon] || CATEGORY_PHOTOS.sparkles
  const n = String(id || '').split('').reduce((sum, ch) => sum + ch.charCodeAt(0), 0)
  return photos[n % photos.length]
}

const SERVICE_COPY = {
  scissors: 'A clean cut shaped to suit your look.',
  droplets: 'A wash and finish that leaves hair fresh.',
  sparkles: 'A treatment that restores softness and shine.',
  palette: 'Colour work planned around your hair.',
  wind: 'Smoothing work for a neater finish.',
  user: 'Beard care with a sharp, even line.',
  smile: 'Skin care for a fresh, even finish.',
  hand: 'Nail care with a neat, polished finish.',
  thread: 'Precise hair removal for a clean finish.',
  lipstick: 'Makeup set for the occasion.',
  layers: 'Extension work for added length and volume.',
  gift: 'A combined service package for one visit.',
}

function serviceLine(icon) {
  return SERVICE_COPY[icon] || 'A salon service from this catalogue.'
}

function visitorId() {
  const key = 'keeng-visitor'
  try {
    const saved = localStorage.getItem(key)
    if (saved) return saved
    const id = (crypto.randomUUID?.() || `${Date.now()}-${Math.random().toString(16).slice(2)}`).slice(0, 64)
    localStorage.setItem(key, id)
    return id
  } catch {
    return 'guest'
  }
}

function trackCatalogue(token, salonId, kind, serviceName) {
  if (!token || !salonId) return
  if (kind === 'scan') {
    const mark = `keeng-scan-${salonId}`
    try {
      if (sessionStorage.getItem(mark)) return
      sessionStorage.setItem(mark, '1')
    } catch { /* still record the visit */ }
  }
  post(`/public/catalogue/${encodeURIComponent(token)}/events`, {
    salonId,
    kind,
    serviceName: serviceName || null,
    visitor: visitorId(),
  }, { auth: false }).catch(() => {})
}

function readLikes(salonId) {
  try {
    const raw = localStorage.getItem(`keeng-favs-${salonId}`)
    return new Set(raw ? JSON.parse(raw) : [])
  } catch {
    return new Set()
  }
}

const dayOptions = () => Array.from({ length: 14 }, (_, i) => {
  const day = new Date()
  day.setDate(day.getDate() + i)
  const key = `${day.getFullYear()}-${String(day.getMonth() + 1).padStart(2, '0')}-${String(day.getDate()).padStart(2, '0')}`
  return { key, label: day.toLocaleDateString('en-IN', { weekday: 'short', day: 'numeric', month: 'short' }) }
})

function CatalogueBooking({ token, salon, homeService, services, onClose, onBooked }) {
  const [step, setStep] = useState(1)
  const [staff, setStaff] = useState([])
  const serviceIds = services.map(row => row.id)
  const serviceKey = serviceIds.join(',')
  const [staffUserId, setStaffUserId] = useState('any')
  const [place, setPlace] = useState('salon')
  const [address, setAddress] = useState('')
  const [customerName, setCustomerName] = useState('')
  const [customerPhone, setCustomerPhone] = useState('')
  const [customerEmail, setCustomerEmail] = useState('')
  const [notes, setNotes] = useState('')
  const [slotDay, setSlotDay] = useState(() => dayOptions()[0].key)
  const [slots, setSlots] = useState([])
  const [chosen, setChosen] = useState(null)
  const [error, setError] = useState('')
  const [saving, setSaving] = useState(false)
  const [done, setDone] = useState(null)

  const totalMinutes = services.reduce((sum, row) => sum + (row.durationMinutes || 0), 0)
  const people = place === 'home' ? staff.filter(person => person.availableForHome) : staff
  const serviceLabel = services.map(row => row.name).join(', ')

  useEffect(() => {
    get(`/public/catalogue/${encodeURIComponent(token)}/staff?salonId=${salon.id}`, { auth: false })
      .then(setStaff)
      .catch(err => setError(err.message || 'Could not load stylists'))
  }, [token, salon.id])

  useEffect(() => {
    if (step !== 2 || !serviceIds.length) return
    const params = new URLSearchParams({
      salonId: salon.id,
      serviceId: serviceIds[0],
      day: slotDay,
      durationMinutes: String(totalMinutes || 15),
      place,
    })
    serviceIds.slice(1).forEach(id => params.append('alsoServiceId', id))
    if (staffUserId !== 'any') params.set('staffUserId', staffUserId)
    get(`/public/catalogue/${encodeURIComponent(token)}/slots?${params}`, { auth: false })
      .then(data => { setSlots(data); setError('') })
      .catch(err => setError(err.message || 'Could not load times'))
  }, [step, token, salon.id, serviceKey, staffUserId, place, slotDay, totalMinutes])

  const detailsError = () => {
    if (!customerName.trim()) return 'Enter your name'
    if (!/^\d{10}$/.test(customerPhone)) return 'Enter a 10-digit phone number'
    if (customerEmail.trim() && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(customerEmail.trim())) return 'Enter a valid email'
    if (place === 'home' && !address.trim()) return 'Enter the home address'
    return ''
  }

  const confirm = async () => {
    if (!chosen || chosen.bookable === false) { setError('Pick an open time'); return }
    setSaving(true)
    setError('')
    try {
      const saved = await post(`/public/catalogue/${encodeURIComponent(token)}/appointments`, {
        salonId: salon.id,
        serviceIds,
        startsAt: chosen.startsAt,
        staffUserId: chosen.staffUserId,
        customerName: customerName.trim(),
        customerPhone,
        customerEmail: customerEmail.trim() || null,
        place,
        address: place === 'home' ? address.trim() : null,
        notes: notes.trim() || null,
      }, { auth: false })
      setDone(saved)
      trackCatalogue(token, salon.id, 'booking', services.map(row => row.name).join(', '))
      onBooked?.()
    } catch (err) {
      setError(err.message || 'Could not book this visit')
    } finally {
      setSaving(false)
    }
  }

  return (
    <div className="fixed inset-0 z-50 flex items-end sm:items-center justify-center p-0 sm:p-4" style={{ background: 'rgba(17,17,17,0.45)' }} onClick={onClose}>
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="catalogue-book-title"
        className="w-full sm:max-w-2xl max-h-[92vh] overflow-y-auto rounded-t-2xl sm:rounded-2xl p-4 sm:p-5"
        style={{ background: '#fff', color: '#111' }}
        onClick={e => e.stopPropagation()}
      >
        <div className="flex items-start justify-between gap-3">
          <div>
            <h2 id="catalogue-book-title" className="text-[18px] font-semibold">{done ? 'Booking confirmed' : 'Book appointment'}</h2>
            <p className="text-[12px] mt-0.5" style={{ color: '#5C5C5A' }}>
              {done ? 'The salon can see this visit on the appointments list.' : `${serviceLabel} · ${totalMinutes} min`}
            </p>
          </div>
          <button type="button" aria-label="Close booking" onClick={onClose} className="p-1"><X size={18} /></button>
        </div>

        {done ? (
          <div className="mt-5 space-y-3">
            <p className="text-[14px]">{done.customerName} is booked for {done.serviceName}.</p>
            <p className="text-[13px]" style={{ color: '#5C5C5A' }}>
              {new Date(done.startsAt).toLocaleString('en-IN', { weekday: 'short', day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })}
              {done.staffName ? ` · ${done.staffName}` : ''}
              {done.place === 'home' ? ' · Home visit' : ''}
            </p>
            <button type="button" onClick={onClose} className="mt-2 px-4 py-2.5 rounded-full text-[14px] font-semibold" style={{ background: '#111', color: '#fff' }}>Done</button>
          </div>
        ) : (
          <div className="mt-4 space-y-4">
            {error && <p className="text-[13px] rounded-xl px-3 py-2" style={{ background: '#FDECEC', color: '#B42318' }}>{error}</p>}

            {step === 1 && (
              <>
                <label className="block">
                  <span className="text-[12px] font-medium">Stylist</span>
                  <select className="mt-1.5 w-full rounded-xl px-3 py-2.5 text-sm" style={{ border: '1px solid #E5E5E4' }} value={staffUserId} onChange={e => setStaffUserId(e.target.value)}>
                    <option value="any">{place === 'home' ? 'Any stylist free for home' : 'Any available'}</option>
                    {people.map(person => (
                      <option key={person.userId} value={person.userId}>{person.fullName}{person.jobTitle ? ` · ${person.jobTitle}` : ''}</option>
                    ))}
                  </select>
                </label>

                {homeService && (
                  <div>
                    <p className="text-[12px] font-medium">Visit type</p>
                    <div className="mt-1.5 grid grid-cols-2 gap-2">
                      {[['salon', 'Salon'], ['home', 'Home']].map(([key, label]) => (
                        <button
                          type="button"
                          key={key}
                          onClick={() => {
                            setPlace(key)
                            if (key === 'home' && staffUserId !== 'any' && !staff.some(person => String(person.userId) === String(staffUserId) && person.availableForHome)) setStaffUserId('any')
                          }}
                          className="px-3 py-2 rounded-xl text-[13px] font-medium"
                          style={place === key ? { background: '#111', color: '#fff' } : { background: '#F5F5F4', border: '1px solid #E5E5E4' }}
                        >
                          {label}
                        </button>
                      ))}
                    </div>
                    {place === 'home' && (
                      <label className="block mt-3">
                        <span className="text-[12px] font-medium">Home address</span>
                        <input className="mt-1.5 w-full rounded-xl px-3 py-2.5 text-sm" style={{ border: '1px solid #E5E5E4' }} value={address} onChange={e => setAddress(e.target.value)} placeholder="House, street, area" />
                        <span className="block text-[12px] mt-1" style={{ color: '#5C5C5A' }}>The salon adds the home charge when they accept the visit.</span>
                      </label>
                    )}
                  </div>
                )}

                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                  <label className="block">
                    <span className="text-[12px] font-medium">Full name</span>
                    <input className="mt-1.5 w-full rounded-xl px-3 py-2.5 text-sm" style={{ border: '1px solid #E5E5E4' }} value={customerName} onChange={e => setCustomerName(e.target.value)} placeholder="Your name" />
                  </label>
                  <label className="block">
                    <span className="text-[12px] font-medium">Phone</span>
                    <input className="mt-1.5 w-full rounded-xl px-3 py-2.5 text-sm" style={{ border: '1px solid #E5E5E4' }} inputMode="numeric" value={customerPhone} onChange={e => setCustomerPhone(e.target.value.replace(/\D/g, '').slice(0, 10))} placeholder="10 digits" />
                  </label>
                  <label className="block sm:col-span-2">
                    <span className="text-[12px] font-medium">Email <span style={{ color: '#8A8A87' }}>(optional)</span></span>
                    <input className="mt-1.5 w-full rounded-xl px-3 py-2.5 text-sm" style={{ border: '1px solid #E5E5E4' }} value={customerEmail} onChange={e => setCustomerEmail(e.target.value)} placeholder="For confirmation" />
                  </label>
                </div>

                <button
                  type="button"
                  className="w-full px-4 py-2.5 rounded-full text-[14px] font-semibold"
                  style={{ background: '#111', color: '#fff' }}
                  onClick={() => {
                    const message = detailsError()
                    if (message) { setError(message); return }
                    setError('')
                    setChosen(null)
                    setStep(2)
                  }}
                >
                  Continue to time
                </button>
              </>
            )}

            {step === 2 && (
              <>
                <label className="block">
                  <span className="text-[12px] font-medium">Date</span>
                  <select className="mt-1.5 w-full rounded-xl px-3 py-2.5 text-sm" style={{ border: '1px solid #E5E5E4' }} value={slotDay} onChange={e => { setSlotDay(e.target.value); setChosen(null) }}>
                    {dayOptions().map(day => <option key={day.key} value={day.key}>{day.label}</option>)}
                  </select>
                </label>
                <p className="text-[12px]" style={{ color: '#5C5C5A' }}>{slots.filter(slot => slot.bookable !== false).length} open slots. Passed and booked times stay closed.</p>
                <div className="grid grid-cols-2 sm:grid-cols-3 gap-2">
                  {slots.map(slot => {
                    const closed = slot.bookable === false
                    const on = chosen?.startsAt === slot.startsAt && chosen?.staffUserId === slot.staffUserId
                    return (
                      <button
                        type="button"
                        key={`${slot.startsAt}-${slot.staffUserId}-${slot.closedReason || 'open'}`}
                        disabled={closed}
                        onClick={() => { setChosen(slot); setError('') }}
                        className="rounded-xl px-3 py-2.5 text-left"
                        style={closed
                          ? { background: '#F5F5F4', color: '#8A8A87', border: '1px solid #E5E5E4' }
                          : on
                            ? { background: '#111', color: '#fff' }
                            : { background: '#fff', border: '1px solid #E5E5E4' }}
                      >
                        <span className="block text-[13px] font-semibold">{slot.label}</span>
                        <span className="block text-[11px] mt-0.5 truncate">{closed ? (slot.closedReason === 'passed' ? 'Passed' : 'Already booked') : slot.staffName}</span>
                      </button>
                    )
                  })}
                </div>
                {slots.length === 0 && <p className="text-[13px]" style={{ color: '#5C5C5A' }}>No free slots this day. Try another date or stylist.</p>}
                <div className="flex gap-2">
                  <button type="button" className="flex-1 px-4 py-2.5 rounded-full text-[14px] font-semibold" style={{ border: '1px solid #E5E5E4' }} onClick={() => setStep(1)}>Back</button>
                  <button type="button" className="flex-1 px-4 py-2.5 rounded-full text-[14px] font-semibold" style={{ background: '#111', color: '#fff' }} onClick={() => { if (!chosen || chosen.bookable === false) { setError('Pick an open time'); return } setError(''); setStep(3) }}>Review booking</button>
                </div>
              </>
            )}

            {step === 3 && (
              <>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                  {[
                    ['Service', serviceLabel],
                    ['When', `${chosen?.label || ''} · ${dayOptions().find(day => day.key === slotDay)?.label || ''}`],
                    ['Stylist', chosen?.staffName || ''],
                    ['Name', customerName],
                    ['Phone', customerPhone],
                    ['Visit', place === 'home' ? `Home · ${address}` : 'Salon'],
                  ].map(([label, value]) => (
                    <div key={label} className="rounded-xl px-3 py-2.5" style={{ background: '#F5F5F4' }}>
                      <p className="text-[11px] uppercase tracking-wide" style={{ color: '#8A8A87' }}>{label}</p>
                      <p className="text-[13px] font-medium mt-0.5">{value}</p>
                    </div>
                  ))}
                </div>
                {customerEmail.trim() && <p className="text-[13px]" style={{ color: '#5C5C5A' }}>{customerEmail.trim()}</p>}
                <label className="block">
                  <span className="text-[12px] font-medium">Notes <span style={{ color: '#8A8A87' }}>(optional)</span></span>
                  <input className="mt-1.5 w-full rounded-xl px-3 py-2.5 text-sm" style={{ border: '1px solid #E5E5E4' }} value={notes} onChange={e => setNotes(e.target.value)} placeholder="Any special request" />
                </label>
                <div className="flex gap-2">
                  <button type="button" className="flex-1 px-4 py-2.5 rounded-full text-[14px] font-semibold" style={{ border: '1px solid #E5E5E4' }} onClick={() => setStep(2)}>Back</button>
                  <button type="button" disabled={saving} className="flex-1 px-4 py-2.5 rounded-full text-[14px] font-semibold" style={{ background: '#111', color: '#fff' }} onClick={confirm}>{saving ? 'Booking…' : 'Confirm booking'}</button>
                </div>
              </>
            )}
          </div>
        )}
      </div>
    </div>
  )
}

export default function CustomerCataloguePage() {
  const { groupHex } = useParams()
  const catalogueId = catalogueKey(groupHex)
  const [params, setParams] = useSearchParams()
  const [data, setData] = useState(null)
  const [error, setError] = useState('')
  const [query, setQuery] = useState('')
  const [filter, setFilter] = useState('all')
  const [showSaved, setShowSaved] = useState(false)
  const [liked, setLiked] = useState(() => new Set())
  const [cart, setCart] = useState([])
  const [cartOpen, setCartOpen] = useState(false)
  const [booking, setBooking] = useState(false)
  const [compactCats, setCompactCats] = useState(false)
  const [catMenuOpen, setCatMenuOpen] = useState(false)
  const catSentinelRef = useRef(null)

  useEffect(() => {
    const root = document.documentElement
    const previous = root.getAttribute('data-theme')
    root.setAttribute('data-theme', 'light')
    return () => {
      if (previous) root.setAttribute('data-theme', previous)
      else root.removeAttribute('data-theme')
    }
  }, [])

  useEffect(() => {
    const ctrl = new AbortController()
    setData(null)
    setError('')
    get(`/public/catalogue/${encodeURIComponent(catalogueId || '')}`, { auth: false, signal: ctrl.signal })
      .then(setData)
      .catch(err => { if (err.name !== 'AbortError') setError(err.message || 'Catalogue not found') })
    return () => ctrl.abort()
  }, [catalogueId])

  const salon = useMemo(() => {
    const salons = data?.salons || []
    const wanted = params.get('salon')
    return salons.find(s => String(s.id) === wanted) || salons[0] || null
  }, [data, params])

  useEffect(() => {
    if (!salon?.id) return
    setLiked(readLikes(salon.id))
    setCart([])
    setCartOpen(false)
    setBooking(false)
    trackCatalogue(catalogueId, salon.id, 'scan')
  }, [salon?.id, catalogueId])

  useEffect(() => {
    const scroller = document.scrollingElement || document.documentElement
    const update = () => {
      if (window.innerWidth >= 640) {
        setCompactCats(false)
        setCatMenuOpen(false)
        return
      }
      const sentinel = catSentinelRef.current
      if (!sentinel) return
      const next = sentinel.getBoundingClientRect().top <= 126
      setCompactCats(next)
      if (!next) setCatMenuOpen(false)
    }
    scroller.addEventListener('scroll', update, { passive: true })
    window.addEventListener('scroll', update, { passive: true })
    window.addEventListener('resize', update)
    update()
    return () => {
      scroller.removeEventListener('scroll', update)
      window.removeEventListener('scroll', update)
      window.removeEventListener('resize', update)
    }
  }, [compactCats, salon?.id])

  const toggleLike = (id) => {
    if (!salon?.id) return
    setLiked(prev => {
      const next = new Set(prev)
      if (next.has(id)) next.delete(id)
      else next.add(id)
      try { localStorage.setItem(`keeng-favs-${salon.id}`, JSON.stringify([...next])) } catch { /* storage may be blocked */ }
      return next
    })
  }

  const toggleCart = (row) => {
    const adding = !cart.some(item => String(item.id) === String(row.id))
    if (adding) trackCatalogue(catalogueId, salon?.id, 'service_view', row.name)
    setCart(prev => (adding
      ? [...prev, row]
      : prev.filter(item => String(item.id) !== String(row.id))))
  }

  const cartTotal = cart.reduce((sum, row) => sum + (Number(row.price) || 0), 0)
  const cartMinutes = cart.reduce((sum, row) => sum + (Number(row.durationMinutes) || 0), 0)

  const sections = useMemo(() => {
    if (!salon) return []
    const q = query.trim().toLowerCase()
    const cats = [...(salon.categories || [])].sort((a, b) => (a.sortOrder ?? 0) - (b.sortOrder ?? 0) || a.name.localeCompare(b.name))
    const services = (salon.services || []).filter(row => {
      if (showSaved && !liked.has(String(row.id))) return false
      if (!showSaved && filter !== 'all' && String(row.categoryId || '') !== String(filter) && row.category !== filter) return false
      if (!q) return true
      return `${row.name} ${row.category}`.toLowerCase().includes(q)
    })
    const map = new Map()
    for (const cat of cats) map.set(String(cat.id), { key: String(cat.id), name: cat.name, icon: cat.icon, items: [] })
    for (const row of services) {
      const key = row.categoryId ? String(row.categoryId) : `name:${row.category || 'General'}`
      if (!map.has(key)) map.set(key, { key, name: row.category || 'General', icon: 'sparkles', items: [] })
      map.get(key).items.push(row)
    }
    return [...map.values()].filter(section => section.items.length)
  }, [salon, query, filter, showSaved, liked])

  if (error) {
    return (
      <div className="min-h-screen flex items-center justify-center px-5" style={{ background: '#F5F5F4', color: '#111' }}>
        <div className="text-center max-w-sm">
          <p className="text-[20px] font-semibold">Catalogue not found</p>
          <p className="text-[14px] mt-2" style={{ color: '#5C5C5A' }}>This QR may be out of date. Ask the salon for a fresh code.</p>
        </div>
      </div>
    )
  }

  if (!data || !salon) {
    return (
      <div className="min-h-screen flex items-center justify-center" style={{ background: '#F5F5F4' }}>
        <div className="w-8 h-8 rounded-full border-2 animate-spin" style={{ borderColor: '#E5E5E4', borderTopColor: '#111' }} />
      </div>
    )
  }

  const place = [salon.address, salon.city].filter(Boolean).join(', ')
  const serviceCount = salon.services?.length || 0
  const activeCategory = (salon.categories || []).find(cat => String(cat.id) === String(filter))
  const activeLabel = filter === 'all' ? 'All categories' : categoryShortName(activeCategory?.name || 'Categories')
  const chooseCategory = (id) => {
    setFilter(id)
    setShowSaved(false)
    setCatMenuOpen(false)
  }

  return (
    <div className="min-h-screen" style={{ background: '#F5F5F4', color: '#111' }}>
      <header className="sticky top-0 z-30" style={{ background: 'rgba(245,245,244,0.94)', borderBottom: '1px solid #E5E5E4', backdropFilter: 'blur(12px)' }}>
        <div className="max-w-[1264px] mx-auto px-4 sm:px-6 py-3">
          <div className="flex items-center justify-between gap-3">
            <div className="flex items-center min-w-0">
              {salon.logoUrl ? (
                <img src={salon.logoUrl} alt={salon.name} className="w-12 h-12 rounded-xl object-cover" />
              ) : (
                <img src={logoBlack} alt="Keeng" className="logo-img h-10" />
              )}
            </div>
            <div className="relative hidden sm:block flex-1 max-w-xl">
              <Search size={16} className="absolute left-4 top-1/2 -translate-y-1/2 pointer-events-none" style={{ color: '#8A8A87' }} />
              <input
                value={query}
                onChange={e => setQuery(e.target.value)}
                placeholder="Search services..."
                aria-label="Search the catalogue"
                className="w-full rounded-full pl-11 pr-11 py-2.5 text-sm outline-none"
                style={{ background: '#fff', border: '1px solid #E5E5E4' }}
              />
              {query && (
                <button type="button" onClick={() => setQuery('')} aria-label="Clear search" className="absolute right-4 top-1/2 -translate-y-1/2" style={{ color: '#8A8A87' }}>
                  <X size={15} />
                </button>
              )}
            </div>
            <div className="flex items-center gap-3">
              <button
                type="button"
                aria-label={showSaved ? 'Show all services' : 'Show saved services'}
                aria-pressed={showSaved}
                onClick={() => setShowSaved(open => !open)}
                className="relative w-10 h-10 rounded-full inline-flex items-center justify-center"
                style={showSaved ? { background: '#111', color: '#fff' } : { background: '#fff', color: '#E11D48', border: '1px solid #E5E5E4' }}
              >
                <Heart size={20} fill={showSaved || liked.size ? 'currentColor' : 'none'} />
                {liked.size > 0 && (
                  <span className="absolute -top-1 -right-1 min-w-[18px] h-[18px] px-1 rounded-full text-[10px] font-semibold inline-flex items-center justify-center" style={{ background: '#E11D48', color: '#fff' }}>
                    {liked.size}
                  </span>
                )}
              </button>
              {salon.phone && (
                <a href={`tel:${salon.phone}`} className="inline-flex items-center gap-2 text-[16px] font-semibold whitespace-nowrap">
                  <Phone size={18} /> {salon.phone}
                </a>
              )}
            </div>
          </div>
          <div className="relative sm:hidden mt-3">
            <Search size={16} className="absolute left-4 top-1/2 -translate-y-1/2 pointer-events-none" style={{ color: '#8A8A87' }} />
            <input
              value={query}
              onChange={e => setQuery(e.target.value)}
              placeholder="Search services..."
              aria-label="Search the catalogue"
              className="w-full rounded-full pl-11 pr-11 py-2.5 text-sm outline-none"
              style={{ background: '#fff', border: '1px solid #E5E5E4' }}
            />
            {query && (
              <button type="button" onClick={() => setQuery('')} aria-label="Clear search" className="absolute right-4 top-1/2 -translate-y-1/2" style={{ color: '#8A8A87' }}>
                <X size={15} />
              </button>
            )}
          </div>
        </div>
      </header>

      <section className="relative overflow-hidden" style={{ color: '#fff' }}>
        <img src={heroImg} alt="" className="absolute inset-0 w-full h-full object-cover object-center" />
        <div className="absolute inset-0" style={{ background: 'linear-gradient(90deg, rgba(8,8,8,0.78) 0%, rgba(8,8,8,0.48) 58%, rgba(8,8,8,0.28) 100%)' }} />
        <div className="relative max-w-[1216px] mx-auto px-4 sm:px-6 pt-8 pb-14">
          <div className="flex items-center gap-2">
            <Scissors size={16} />
            <p className="text-[11px] uppercase tracking-[0.16em]" style={{ color: 'rgba(255,255,255,0.72)' }}>Service catalogue</p>
          </div>
          <h1 className="font-semibold tracking-tight mt-2 leading-none" style={{ fontSize: 'clamp(44px, 5vw, 56px)', lineHeight: 1 }}>{salon.name}</h1>
          <p className="mt-2 text-[14px]" style={{ color: 'rgba(255,255,255,0.78)' }}>
            {place || 'Services and prices'}
          </p>
          <div className="mt-4 flex flex-wrap gap-4 text-[12.5px]" style={{ color: 'rgba(255,255,255,0.86)' }}>
            <span className="inline-flex items-center gap-1.5"><Scissors size={14} /> {serviceCount} services</span>
            <span className="inline-flex items-center gap-1.5"><ShieldCheck size={14} /> {salon.categories?.length || 0} categories</span>
          </div>
        </div>
        <svg className="absolute left-0 right-0 bottom-[-1px] w-full h-10" viewBox="0 0 1440 48" preserveAspectRatio="none" aria-hidden="true">
          <path d="M0 48 V22 C 360 2, 1080 2, 1440 22 V48 Z" fill="#F5F5F4" />
        </svg>
      </section>

      <main className={`max-w-[1264px] mx-auto px-4 sm:px-6 ${cart.length ? 'pb-28' : 'pb-8'}`}>
        {data.salons.length > 1 && (
          <div className="flex gap-1.5 overflow-x-auto pb-3 no-scrollbar">
            {data.salons.map(item => (
              <button
                key={item.id}
                type="button"
                onClick={() => { setParams({ salon: item.id }); setFilter('all') }}
                className="px-3 py-1.5 rounded-full text-[12.5px] font-medium whitespace-nowrap"
                style={item.id === salon.id
                  ? { background: '#111', color: '#fff' }
                  : { background: '#fff', border: '1px solid #E5E5E4' }}
              >
                {item.name}
              </button>
            ))}
          </div>
        )}

        <div ref={catSentinelRef} aria-hidden="true" />
        <div className="sticky top-[118px] sm:top-[67px] z-20 pt-4 pb-3" style={{ background: '#F5F5F4' }}>
          <div className={`${compactCats ? 'hidden' : 'flex'} sm:flex flex-wrap justify-center gap-1.5`}>
            <button
              type="button"
              onClick={() => chooseCategory('all')}
              className="inline-flex items-center justify-center gap-1 px-2.5 py-2 rounded-full text-[12px] font-medium whitespace-nowrap"
              style={filter === 'all' ? { background: '#111', color: '#fff' } : { background: '#fff', border: '1px solid #E5E5E4' }}
            >
              <Scissors size={13} className="flex-shrink-0" /> All
            </button>
            {(salon.categories || []).map(cat => {
              const Icon = categoryIcon(cat.icon)
              const on = String(filter) === String(cat.id)
              return (
                <button
                  key={cat.id}
                  type="button"
                  onClick={() => chooseCategory(String(cat.id))}
                  className="inline-flex items-center justify-center gap-1 px-2.5 py-2 rounded-full text-[12px] font-medium whitespace-nowrap"
                  style={on ? { background: '#111', color: '#fff' } : { background: '#fff', border: '1px solid #E5E5E4' }}
                >
                  <Icon size={13} className="flex-shrink-0" />
                  {categoryShortName(cat.name)}
                </button>
              )
            })}
          </div>
          {compactCats && (
            <div className="sm:hidden flex items-center justify-between gap-3">
              <p className="text-[14px] font-semibold truncate">{activeLabel}</p>
              <button
                type="button"
                aria-label="Open categories"
                aria-expanded={catMenuOpen}
                onClick={() => setCatMenuOpen(true)}
                className="w-10 h-10 rounded-full inline-flex items-center justify-center"
                style={{ background: '#111', color: '#fff' }}
              >
                <Menu size={18} />
              </button>
            </div>
          )}
        </div>

        {catMenuOpen && (
          <div className="fixed inset-0 z-40 sm:hidden">
            <button type="button" aria-label="Close categories" className="absolute inset-0" style={{ background: 'rgba(17,17,17,0.38)' }} onClick={() => setCatMenuOpen(false)} />
            <aside className="absolute top-0 right-0 h-full w-[78%] max-w-[300px] overflow-y-auto px-4 py-5" style={{ background: '#F5F5F4' }}>
              <div className="flex items-center justify-between gap-3 mb-4">
                <p className="text-[16px] font-semibold">Categories</p>
                <button type="button" aria-label="Close categories" onClick={() => setCatMenuOpen(false)} className="w-9 h-9 rounded-full inline-flex items-center justify-center" style={{ background: '#fff', border: '1px solid #E5E5E4' }}>
                  <X size={16} />
                </button>
              </div>
              <div className="flex flex-col gap-2">
                <button
                  type="button"
                  onClick={() => chooseCategory('all')}
                  className="inline-flex items-center gap-2 px-3 py-2.5 rounded-2xl text-[14px] font-medium text-left"
                  style={filter === 'all' ? { background: '#111', color: '#fff' } : { background: '#fff', border: '1px solid #E5E5E4' }}
                >
                  <Scissors size={15} /> All
                </button>
                {(salon.categories || []).map(cat => {
                  const Icon = categoryIcon(cat.icon)
                  const on = String(filter) === String(cat.id)
                  return (
                    <button
                      key={cat.id}
                      type="button"
                      onClick={() => chooseCategory(String(cat.id))}
                      className="inline-flex items-center gap-2 px-3 py-2.5 rounded-2xl text-[14px] font-medium text-left"
                      style={on ? { background: '#111', color: '#fff' } : { background: '#fff', border: '1px solid #E5E5E4' }}
                    >
                      <Icon size={15} />
                      {categoryShortName(cat.name)}
                    </button>
                  )
                })}
              </div>
            </aside>
          </div>
        )}

        {showSaved && (
          <div className="flex items-end justify-between gap-3 pt-1">
            <div>
              <h2 className="text-[22px] font-semibold tracking-tight">Saved</h2>
              <p className="text-[13px] mt-0.5" style={{ color: '#5C5C5A' }}>{liked.size} {liked.size === 1 ? 'service' : 'services'}</p>
            </div>
            <button type="button" onClick={() => setShowSaved(false)} className="text-[13px] font-medium">
              Back to catalogue
            </button>
          </div>
        )}

        {sections.length === 0 ? (
          <div className="rounded-2xl px-6 py-14 text-center mt-2" style={{ background: '#fff', border: '1px solid #E5E5E4' }}>
            <p className="text-[15px] font-semibold">{showSaved ? 'No saved services yet' : 'Nothing matches that'}</p>
            <p className="text-[13px] mt-1" style={{ color: '#5C5C5A' }}>{showSaved ? 'Tap the heart on a service to save it here.' : 'Try another service name.'}</p>
          </div>
        ) : sections.map(section => (
          <section key={section.key} id={`cat-${section.key}`} className="mt-4">
            <div className="flex items-end justify-between gap-3 mb-3">
              <div className="flex items-start gap-3 min-w-0">
                <span className="w-1 self-stretch rounded-full flex-shrink-0" style={{ background: '#111' }} />
                <div className="min-w-0">
                  <h2 className="text-[22px] font-semibold tracking-tight">{section.name}</h2>
                  <p className="text-[13px] mt-0.5" style={{ color: '#5C5C5A' }}>{section.items.length} {section.items.length === 1 ? 'service' : 'services'}</p>
                </div>
              </div>
              {filter === 'all' && !showSaved && (
                <button
                  type="button"
                  onClick={() => { setFilter(section.key); setShowSaved(false) }}
                  className="inline-flex items-center gap-1 text-[13px] font-medium whitespace-nowrap"
                >
                  View all <ArrowRight size={14} />
                </button>
              )}
            </div>
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-3">
              {section.items.map(row => {
                const saved = liked.has(String(row.id))
                const inCart = cart.some(item => String(item.id) === String(row.id))
                return (
                  <article
                    key={row.id}
                    className="rounded-2xl p-3 sm:p-4 flex items-stretch gap-3 sm:gap-4"
                    style={{ background: '#fff', border: '1px solid #E5E5E4' }}
                  >
                    <img
                      src={servicePhoto(section.icon, row.id)}
                      alt=""
                      className="w-[108px] h-[108px] sm:w-[132px] sm:h-[132px] rounded-2xl object-cover flex-shrink-0"
                    />
                    <div className="min-w-0 flex-1 flex flex-col">
                      <div className="flex items-start justify-between gap-2">
                        <h3 className="text-[16px] sm:text-[18px] font-semibold leading-snug">{row.name}</h3>
                        <button
                          type="button"
                          aria-label={saved ? `Remove ${row.name} from saved` : `Save ${row.name}`}
                          aria-pressed={saved}
                          onClick={() => toggleLike(String(row.id))}
                          className="p-1.5 -mr-1 -mt-1"
                          style={{ color: '#E11D48' }}
                        >
                          <Heart size={24} fill={saved ? 'currentColor' : 'none'} />
                        </button>
                      </div>
                      <p className="text-[13px] mt-1 leading-snug" style={{ color: '#5C5C5A' }}>{serviceLine(section.icon)}</p>
                      <p className="text-[18px] sm:text-[20px] font-bold mt-2 tabular-nums">{inr.format(row.price)}</p>
                      <div className="mt-auto pt-2 flex items-end justify-between gap-2">
                        <p className="text-[12px] inline-flex items-center gap-1" style={{ color: '#5C5C5A' }}>
                          <Clock size={13} /> {row.durationMinutes} min · {row.gstIncluded ? `GST included ${row.gstRate}%` : `GST ${row.gstRate}%`}
                        </p>
                        <button
                          type="button"
                          aria-pressed={inCart}
                          aria-label={inCart ? `Remove ${row.name} from cart` : `Add ${row.name} to cart`}
                          onClick={() => toggleCart(row)}
                          className="inline-flex items-center gap-2 px-4 py-2.5 rounded-full text-[15px] font-semibold whitespace-nowrap"
                          style={inCart ? { background: '#fff', color: '#111', border: '1px solid #111' } : { background: '#111', color: '#fff' }}
                        >
                          <ShoppingCart size={17} /> {inCart ? 'Added' : 'Add'}
                        </button>
                      </div>
                    </div>
                  </article>
                )
              })}
            </div>
          </section>
        ))}

        <p className="text-center text-[12px] pt-6" style={{ color: '#8A8A87' }}>Catalogue by Keeng</p>
      </main>
      {cart.length > 0 && !booking && (
        <div className="fixed bottom-4 left-1/2 z-40 w-[min(420px,calc(100%-24px))] -translate-x-1/2">
          {cartOpen && (
            <div className="mb-2 rounded-2xl p-3 shadow-lg" style={{ background: '#fff', border: '1px solid #E5E5E4' }}>
              <div className="flex items-center justify-between gap-2 mb-2">
                <p className="text-[14px] font-semibold">Cart</p>
                <button type="button" onClick={() => setCartOpen(false)} className="text-[12px] font-medium">Close</button>
              </div>
              <div className="space-y-2 max-h-48 overflow-y-auto">
                {cart.map(row => (
                  <div key={row.id} className="flex items-center justify-between gap-3">
                    <div className="min-w-0">
                      <p className="text-[13px] font-medium truncate">{row.name}</p>
                      <p className="text-[12px]" style={{ color: '#5C5C5A' }}>{row.durationMinutes} min · {inr.format(row.price)}</p>
                    </div>
                    <button type="button" onClick={() => toggleCart(row)} className="text-[12px] font-medium">Remove</button>
                  </div>
                ))}
              </div>
            </div>
          )}
          <div className="flex items-center gap-3 rounded-full px-5 py-3.5 shadow-lg" style={{ background: '#111', color: '#fff' }}>
            <button type="button" onClick={() => setCartOpen(open => !open)} className="min-w-0 flex-1 text-left">
              <span className="block text-[14px] font-semibold">{cart.length} {cart.length === 1 ? 'service' : 'services'}</span>
              <span className="block text-[12px]" style={{ color: 'rgba(255,255,255,0.72)' }}>{inr.format(cartTotal)} · {cartMinutes} min</span>
            </button>
            <button
              type="button"
              onClick={() => { setCartOpen(false); setBooking(true) }}
              className="px-4 py-2 rounded-full text-[14px] font-semibold"
              style={{ background: '#fff', color: '#111' }}
            >
              Book
            </button>
          </div>
        </div>
      )}
      {booking && (
        <CatalogueBooking
          token={catalogueId}
          salon={salon}
          homeService={data.homeService !== false}
          services={cart}
          onClose={() => setBooking(false)}
          onBooked={() => { setCart([]); setCartOpen(false) }}
        />
      )}
    </div>
  )
}
