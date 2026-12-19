import { useState } from 'react'
import { motion } from 'framer-motion'
import { Link, useNavigate } from 'react-router-dom'
import logoBlack from '../../assets/logo-blacks.png'
import { deskPath } from '../../lib/paths'
import { passwordError, PASSWORD_HINT } from '../../lib/password'
import { useAuth } from '../../store/auth'

const field = {
  width: '100%',
  appearance: 'none',
  background: '#FFFFFF',
  border: '1px solid rgba(10,10,10,0.18)',
  borderRadius: '10px',
  padding: '12px 14px',
  minHeight: '46px',
  color: '#0A0A0A',
  fontSize: '15px',
  outline: 'none',
}

const empty = {
  name: '',
  email: '',
  phone: '',
  businessName: '',
  businessType: 'Salon',
  city: '',
  password: '',
}

export default function RegisterPage() {
  const register = useAuth(s => s.register)
  const navigate = useNavigate()
  const [form, setForm] = useState(empty)
  const [errors, setErrors] = useState({})
  const [authError, setAuthError] = useState('')
  const [loading, setLoading] = useState(false)

  const set = (key, value) => {
    setForm(current => ({ ...current, [key]: value }))
    setErrors(current => ({ ...current, [key]: '' }))
    setAuthError('')
  }

  const validate = () => {
    const next = {}
    if (!form.name.trim()) next.name = 'Name is required'
    if (!/\S+@\S+\.\S+/.test(form.email.trim())) next.email = 'Enter a valid email'
    if (!/^\d{10}$/.test(form.phone)) next.phone = 'Enter a 10-digit phone'
    if (!form.businessName.trim()) next.businessName = 'Business name is required'
    const pass = passwordError(form.password)
    if (pass) next.password = pass
    return next
  }

  const handleSubmit = async (e) => {
    e.preventDefault()
    const next = validate()
    if (Object.keys(next).length) { setErrors(next); return }
    setLoading(true)
    try {
      await register({
        name: form.name.trim(),
        email: form.email.trim(),
        phone: form.phone,
        businessName: form.businessName.trim(),
        businessType: form.businessType,
        city: form.city.trim() || null,
        password: form.password,
      })
      navigate(deskPath(useAuth.getState().user), { replace: true })
    } catch (err) {
      setAuthError(err.message)
      setErrors(err.fields || {})
      setLoading(false)
    }
  }

  return (
    <div className="min-h-screen flex items-center justify-center px-5 py-12 relative" style={{ background: '#F5F5F4' }}>
      <div className="absolute top-5 left-5 sm:top-6 sm:left-6 z-20">
        <img src={logoBlack} alt="Keeng" className="logo-img h-16" />
      </div>
      <motion.div
        initial={{ opacity: 0, y: 20 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.45, ease: [0.22, 1, 0.36, 1] }}
        className="relative z-10 w-full max-w-[420px]"
      >
        <div className="rounded-[20px] overflow-hidden" style={{ background: '#FFFFFF', border: '1px solid rgba(10,10,10,0.08)' }}>
          <form onSubmit={handleSubmit} noValidate className="px-7 pt-8 pb-7 space-y-3">
            <div className="mb-4">
              <h1 className="type-h1 mb-1" style={{ color: '#0A0A0A' }}>Create your salon</h1>
              <p className="type-body" style={{ color: '#5C5C5A' }}>Start a free trial. Catalogue stays open after that.</p>
            </div>
            {[
              ['name', 'Your name', 'text'],
              ['email', 'Email', 'email'],
              ['phone', 'Phone', 'tel'],
              ['businessName', 'Business name', 'text'],
              ['city', 'City', 'text'],
            ].map(([key, label, type]) => (
              <label key={key} className="block text-[13px]" style={{ color: '#0A0A0A' }}>
                {label}
                <input
                  type={type}
                  value={form[key]}
                  onChange={e => set(key, key === 'phone' ? e.target.value.replace(/\D/g, '').slice(0, 10) : e.target.value)}
                  style={field}
                />
                {errors[key] && <span className="text-[12px]" style={{ color: '#B42318' }}>{errors[key]}</span>}
              </label>
            ))}
            <label className="block text-[13px]" style={{ color: '#0A0A0A' }}>
              Password
              <input type="password" value={form.password} onChange={e => set('password', e.target.value)} style={field} />
              <span className="text-[12px]" style={{ color: '#5C5C5A' }}>{PASSWORD_HINT}</span>
              {errors.password && <span className="block text-[12px]" style={{ color: '#B42318' }}>{errors.password}</span>}
            </label>
            {authError && <p className="text-[13px]" style={{ color: '#B42318' }}>{authError}</p>}
            <button
              type="submit"
              disabled={loading}
              className="w-full"
              style={{ background: '#1A1A1A', color: '#FFFFFF', borderRadius: '10px', minHeight: '46px', border: 'none' }}
            >
              {loading ? 'Creating…' : 'Start free trial'}
            </button>
            <p className="type-body" style={{ color: '#5C5C5A' }}>
              Already on Keeng? <Link to="/login" style={{ color: '#0A0A0A' }}>Log in →</Link>
            </p>
          </form>
        </div>
      </motion.div>
    </div>
  )
}
