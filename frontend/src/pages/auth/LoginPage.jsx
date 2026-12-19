import { useState } from 'react'
import { motion, AnimatePresence } from 'framer-motion'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import { Download, Eye, EyeOff } from 'lucide-react'
import logoBlack from '../../assets/logo-blacks.png'
import { deskPath, deskRest, isDeskPath } from '../../lib/paths'
import usePwaInstall from '../../hooks/usePwaInstall'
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
  fontWeight: 450,
  outline: 'none',
  boxShadow: 'none',
}

const fieldFocus = {
  borderColor: '#0A0A0A',
  boxShadow: '0 0 0 1px #0A0A0A',
}

export default function LoginPage() {
  const [form, setForm] = useState({ email: '', password: '' })
  const [showPass, setShowPass] = useState(false)
  const [errors, setErrors] = useState({})
  const [loading, setLoading] = useState(false)
  const [authError, setAuthError] = useState('')
  const [focused, setFocused] = useState('')
  const navigate = useNavigate()
  const location = useLocation()
  const login = useAuth(s => s.login)
  const user = useAuth(s => s.user)
  const { canInstall, install } = usePwaInstall()

  const set = (k, v) => {
    setForm(f => ({ ...f, [k]: v }))
    setErrors(e => ({ ...e, [k]: '' }))
    setAuthError('')
  }

  const validate = () => {
    const e = {}
    const ident = form.email.trim()
    if (!ident) e.email = 'Email or phone is required'
    else if (ident.includes('@') && !/\S+@\S+\.\S+/.test(ident)) e.email = 'Enter a valid email'
    else if (!ident.includes('@') && !/^\d{10}$/.test(ident)) e.email = 'Enter an email or a 10-digit phone'
    if (!form.password) e.password = 'Password is required'
    return e
  }

  const handleSubmit = async (e) => {
    e.preventDefault()
    const errs = validate()
    if (Object.keys(errs).length) { setErrors(errs); return }
    setLoading(true)
    try {
      await login(form.email, form.password)
      const from = location.state?.from || ''
      const sessionUser = useAuth.getState().user || user
      const [fromPath, fromQuery] = from.split('?')
      let dest = deskPath(sessionUser)
      if (fromPath && isDeskPath(fromPath)) {
        const rest = deskRest(fromPath)
        dest = `${deskPath(sessionUser, rest)}${fromQuery ? `?${fromQuery}` : ''}`
      }
      navigate(dest, { replace: true })
    } catch (err) {
      setAuthError(err.message)
      setLoading(false)
    }
  }

  return (
    <div
      className="min-h-screen flex items-center justify-center px-5 py-12 relative"
      style={{ background: '#F5F5F4' }}
    >
      <div className="absolute top-5 left-5 sm:top-6 sm:left-6 z-20">
        <img
          src={logoBlack}
          alt="Keeng"
          className="logo-img h-16"
        />
      </div>

      <motion.div
        initial={{ opacity: 0, y: 20 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.45, ease: [0.22, 1, 0.36, 1] }}
        className="relative z-10 w-full max-w-[420px]"
      >
        <div
          className="rounded-[20px] overflow-hidden"
          style={{
            background: '#FFFFFF',
            border: '1px solid rgba(10,10,10,0.08)',
            boxShadow: '0 12px 40px rgba(0,0,0,0.08)',
          }}
        >
          <form onSubmit={handleSubmit} noValidate className="px-7 pt-8 pb-7">
            <div className="mb-7">
              <h1 className="type-h1 mb-1" style={{ color: '#0A0A0A' }}>
                Log in
              </h1>
              <p className="type-body" style={{ color: '#5C5C5A' }}>
                Continue to Keeng
              </p>
            </div>

            <div className="space-y-4">
              <div>
                <label className="type-label block mb-1.5" style={{ color: '#0A0A0A' }}>
                  Email or phone
                </label>
                <input
                  type="text"
                  inputMode="text"
                  value={form.email}
                  onChange={e => {
                    const raw = e.target.value
                    const digitsOnly = /^[\d\s+-]*$/.test(raw)
                    set('email', digitsOnly ? raw.replace(/\D/g, '').slice(0, 10) : raw)
                  }}
                  onFocus={() => setFocused('email')}
                  onBlur={() => setFocused('')}
                  placeholder="you@business.com"
                  autoComplete="username"
                  style={{
                    ...field,
                    ...(focused === 'email' ? fieldFocus : {}),
                    ...(errors.email ? { borderColor: '#B42318', boxShadow: '0 0 0 1px #B42318' } : {}),
                  }}
                />
                <AnimatePresence>
                  {errors.email && (
                    <motion.p
                      initial={{ opacity: 0, height: 0 }}
                      animate={{ opacity: 1, height: 'auto' }}
                      exit={{ opacity: 0, height: 0 }}
                      className="text-[12px] mt-1.5"
                      style={{ color: '#B42318' }}
                    >
                      {errors.email}
                    </motion.p>
                  )}
                </AnimatePresence>
              </div>

              <div>
                <div className="flex items-center justify-between mb-1.5">
                  <label className="type-label" style={{ color: '#0A0A0A' }}>
                    Password
                  </label>
                  <Link
                    to="/forgot-password"
                    className="type-caption"
                    style={{ color: '#5C5C5A' }}
                  >
                    Forgot password?
                  </Link>
                </div>
                <div className="relative">
                  <input
                    type={showPass ? 'text' : 'password'}
                    value={form.password}
                    onChange={e => set('password', e.target.value)}
                    onFocus={() => setFocused('password')}
                    onBlur={() => setFocused('')}
                    placeholder="Enter your password"
                    autoComplete="current-password"
                    style={{
                      ...field,
                      paddingRight: '44px',
                      ...(focused === 'password' ? fieldFocus : {}),
                      ...(errors.password ? { borderColor: '#B42318', boxShadow: '0 0 0 1px #B42318' } : {}),
                    }}
                  />
                  <button
                    type="button"
                    onClick={() => setShowPass(v => !v)}
                    className="absolute right-3.5 top-1/2 -translate-y-1/2"
                    style={{ color: '#8A8A87' }}
                    aria-label={showPass ? 'Hide password' : 'Show password'}
                  >
                    {showPass ? <EyeOff size={16} /> : <Eye size={16} />}
                  </button>
                </div>
                <AnimatePresence>
                  {errors.password && (
                    <motion.p
                      initial={{ opacity: 0, height: 0 }}
                      animate={{ opacity: 1, height: 'auto' }}
                      exit={{ opacity: 0, height: 0 }}
                      className="text-[12px] mt-1.5"
                      style={{ color: '#B42318' }}
                    >
                      {errors.password}
                    </motion.p>
                  )}
                </AnimatePresence>
              </div>

              <AnimatePresence>
                {authError && (
                  <motion.p
                    initial={{ opacity: 0, height: 0 }}
                    animate={{ opacity: 1, height: 'auto' }}
                    exit={{ opacity: 0, height: 0 }}
                    role="alert"
                    className="text-[13px] px-3 py-2.5 rounded-[10px]"
                    style={{
                      color: '#B42318',
                      background: 'rgba(180,35,24,0.08)',
                      border: '1px solid rgba(180,35,24,0.18)',
                    }}
                  >
                    {authError}
                  </motion.p>
                )}
              </AnimatePresence>

              <button
                type="submit"
                disabled={loading}
                className="type-label w-full flex items-center justify-center gap-2 transition-opacity"
                style={{
                  background: '#1A1A1A',
                  color: '#FFFFFF',
                  borderRadius: '10px',
                  minHeight: '46px',
                  opacity: loading ? 0.7 : 1,
                  border: 'none',
                  cursor: loading ? 'wait' : 'pointer',
                }}
              >
                {loading ? (
                  <>
                    <span className="w-4 h-4 rounded-full border-2 border-white/25 border-t-white animate-spin flex-shrink-0" />
                    Signing in…
                  </>
                ) : (
                  'Continue'
                )}
              </button>
            </div>

            <div className="flex items-center gap-3 my-6">
              <div className="flex-1 h-px" style={{ background: 'rgba(10,10,10,0.10)' }} />
              <span className="text-[13px]" style={{ color: '#8A8A87' }}>or</span>
              <div className="flex-1 h-px" style={{ background: 'rgba(10,10,10,0.10)' }} />
            </div>

            <p className="type-body" style={{ color: '#5C5C5A' }}>
              New to Keeng?{' '}
              <Link
                to="/register"
                className="type-label inline-flex items-center gap-1"
                style={{ color: '#0A0A0A' }}
              >
                Get started →
              </Link>
            </p>

            {canInstall && (
              <button
                type="button"
                onClick={() => install()}
                className="mt-5 w-full type-label inline-flex items-center justify-center gap-2"
                style={{
                  background: '#F5F5F4',
                  color: '#0A0A0A',
                  borderRadius: '10px',
                  minHeight: '46px',
                  border: '1px solid rgba(10,10,10,0.12)',
                  cursor: 'pointer',
                }}
              >
                <Download size={16} />
                Install Keeng app
              </button>
            )}
          </form>
        </div>
      </motion.div>
    </div>
  )
}
