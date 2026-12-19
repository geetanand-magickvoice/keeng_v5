import { useEffect, useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { motion } from 'framer-motion'
import { ImagePlus, Loader2 } from 'lucide-react'
import logoBlack from '../../assets/logo-blacks.png'
import { get, post } from '../../lib/api'
import { deskPath } from '../../lib/paths'
import { useAuth } from '../../store/auth'
import { passwordError } from '../../lib/password'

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

const MAX_LOGO_BYTES = 1_500_000

function readLogoFile(file) {
  return new Promise((resolve, reject) => {
    if (!file) {
      resolve(null)
      return
    }
    if (!/^image\/(png|jpe?g|webp)$/i.test(file.type)) {
      reject(new Error('Use a PNG, JPG, or WebP logo'))
      return
    }
    if (file.size > MAX_LOGO_BYTES) {
      reject(new Error('Logo must be under 1.5 MB'))
      return
    }
    const reader = new FileReader()
    reader.onload = () => resolve(reader.result)
    reader.onerror = () => reject(new Error('Could not read that image'))
    reader.readAsDataURL(file)
  })
}

export default function SetPasswordPage({ mode }) {
  const [params] = useSearchParams()
  const token = (params.get('token') || '').trim()
  const invite = mode === 'invite'
  const [form, setForm] = useState({ password: '', confirm: '', salonName: '', acceptedTerms: false })
  const [logoDataUrl, setLogoDataUrl] = useState(null)
  const [preview, setPreview] = useState(null)
  const [error, setError] = useState('')
  const [done, setDone] = useState(false)
  const [busy, setBusy] = useState(false)
  const [focused, setFocused] = useState('')
  const [step, setStep] = useState(1)
  const [inviteInfo, setInviteInfo] = useState(null)
  const [previewReady, setPreviewReady] = useState(!invite)
  const acceptInvite = useAuth(s => s.acceptInvite)
  const navigate = useNavigate()
  const needsOnboarding = invite && inviteInfo?.needsOnboarding

  useEffect(() => {
    if (!invite || !token) {
      setPreviewReady(true)
      return
    }
    let cancelled = false
    setPreviewReady(false)
    get(`/auth/invite-preview?token=${encodeURIComponent(token)}`, { auth: false })
      .then(info => {
        if (cancelled) return
        setInviteInfo(info)
        setForm(f => ({ ...f, salonName: info.salonName || '' }))
        setPreviewReady(true)
      })
      .catch(err => {
        if (!cancelled) {
          setError(err.message)
          setPreviewReady(true)
        }
      })
    return () => { cancelled = true }
  }, [invite, token])

  const goNext = (e) => {
    e.preventDefault()
    if (!previewReady) return
    if (passwordError(form.password)) { setError(passwordError(form.password)); return }
    if (form.password !== form.confirm) { setError('Passwords do not match'); return }
    setError('')
    if (needsOnboarding) setStep(2)
    else submitInvite()
  }

  const submitInvite = async () => {
    setBusy(true); setError('')
    try {
      const payload = { token, password: form.password }
      if (needsOnboarding) {
        if (!form.salonName.trim()) { setError('Enter your salon name'); setBusy(false); return }
        if (!form.acceptedTerms) { setError('Please accept the terms to continue'); setBusy(false); return }
        payload.salonName = form.salonName.trim()
        payload.acceptedTerms = true
        if (logoDataUrl) payload.logoDataUrl = logoDataUrl
      }
      await acceptInvite(payload)
      navigate(deskPath(useAuth.getState().user), { replace: true })
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  const submit = async (e) => {
    e.preventDefault()
    if (invite) {
      if (step === 1) return goNext(e)
      return submitInvite()
    }
    if (passwordError(form.password)) { setError(passwordError(form.password)); return }
    if (form.password !== form.confirm) { setError('Passwords do not match'); return }
    setBusy(true); setError('')
    try {
      await post('/auth/reset-password', { token, password: form.password }, { auth: false })
      setDone(true)
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  const onLogoChange = async (e) => {
    const file = e.target.files?.[0]
    try {
      const dataUrl = await readLogoFile(file)
      setLogoDataUrl(dataUrl)
      setPreview(dataUrl)
      setError('')
    } catch (err) {
      setError(err.message)
      setLogoDataUrl(null)
      setPreview(null)
    }
  }

  const title = !invite
    ? 'Set a new password'
    : step === 2
      ? 'Set up your salon'
      : 'Welcome to Keeng'

  const subtitle = !invite
    ? 'Enter a new password for your account.'
    : step === 2
      ? 'Add your salon name, logo, and accept the agreement to activate.'
      : inviteInfo?.fullName
        ? `Hi ${inviteInfo.fullName.split(' ')[0]}, set a password to continue.`
        : 'Set your password to activate your account.'

  return (
    <div
      className="min-h-screen flex items-center justify-center px-5 py-12 relative"
      style={{ background: '#F5F5F4' }}
    >
      <div className="absolute top-5 left-5 sm:top-6 sm:left-6 z-20">
        <img src={logoBlack} alt="Keeng" className="logo-img h-16" />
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
          <div className="px-7 pt-8 pb-7">
            <div className="mb-7">
              <h1 className="type-h1 mb-1" style={{ color: '#0A0A0A' }}>{title}</h1>
              <p className="type-body" style={{ color: '#5C5C5A' }}>{subtitle}</p>
              {needsOnboarding && (
                <p className="mt-3 text-[12px] font-medium" style={{ color: '#5C5C5A' }}>
                  Step {step} of 2
                </p>
              )}
            </div>

            {!token && (
              <p className="text-[13px]" style={{ color: '#B42318' }}>
                This link is missing its token. Ask for a new email.
              </p>
            )}

            {done && (
              <div className="space-y-4">
                <p className="type-body" style={{ color: '#0A0A0A' }}>
                  Password updated. Sign in with the new one.
                </p>
                <Link
                  to="/login"
                  className="type-label inline-flex items-center justify-center w-full"
                  style={{
                    background: '#1A1A1A',
                    color: '#FFFFFF',
                    borderRadius: '10px',
                    minHeight: '46px',
                  }}
                >
                  Sign in
                </Link>
              </div>
            )}

            {token && !done && (
              <form onSubmit={submit} className="space-y-4" noValidate>
                {error && (
                  <p className="text-[13px] rounded-xl px-3 py-2.5" style={{ color: '#B42318', background: 'rgba(180,35,24,0.08)' }}>
                    {error}
                  </p>
                )}

                {step === 1 && (
                  <>
                    <div>
                      <label className="type-label block mb-1.5" style={{ color: '#0A0A0A' }}>
                        New password
                      </label>
                      <input
                        type="password"
                        autoComplete="new-password"
                        value={form.password}
                        placeholder="New password"
                        onChange={e => setForm({ ...form, password: e.target.value })}
                        onFocus={() => setFocused('password')}
                        onBlur={() => setFocused('')}
                        style={{
                          ...field,
                          ...(focused === 'password' ? fieldFocus : {}),
                        }}
                      />
                    </div>
                    <div>
                      <label className="type-label block mb-1.5" style={{ color: '#0A0A0A' }}>
                        Confirm password
                      </label>
                      <input
                        type="password"
                        autoComplete="new-password"
                        value={form.confirm}
                        placeholder="Confirm password"
                        onChange={e => setForm({ ...form, confirm: e.target.value })}
                        onFocus={() => setFocused('confirm')}
                        onBlur={() => setFocused('')}
                        style={{
                          ...field,
                          ...(focused === 'confirm' ? fieldFocus : {}),
                        }}
                      />
                    </div>
                  </>
                )}

                {invite && step === 2 && needsOnboarding && (
                  <>
                    <div>
                      <label className="type-label block mb-1.5" style={{ color: '#0A0A0A' }}>
                        Salon name
                      </label>
                      <input
                        type="text"
                        value={form.salonName}
                        placeholder="Your salon name"
                        onChange={e => setForm({ ...form, salonName: e.target.value })}
                        onFocus={() => setFocused('salonName')}
                        onBlur={() => setFocused('')}
                        style={{
                          ...field,
                          ...(focused === 'salonName' ? fieldFocus : {}),
                        }}
                      />
                    </div>
                    <div>
                      <label className="type-label block mb-1.5" style={{ color: '#0A0A0A' }}>
                        Salon logo
                      </label>
                      <label
                        className="flex items-center gap-3 cursor-pointer rounded-[10px] px-3 py-3"
                        style={{ border: '1px dashed rgba(10,10,10,0.22)', background: '#FAFAF9' }}
                      >
                        <span
                          className="flex items-center justify-center flex-shrink-0 overflow-hidden"
                          style={{
                            width: 44,
                            height: 44,
                            borderRadius: 12,
                            background: '#1A1A1A',
                            color: '#fff',
                          }}
                        >
                          {preview
                            ? <img src={preview} alt="" className="w-full h-full object-cover" />
                            : <ImagePlus size={18} />}
                        </span>
                        <span className="min-w-0">
                          <span className="block text-[13px] font-medium" style={{ color: '#0A0A0A' }}>
                            {preview ? 'Change logo' : 'Upload logo'}
                          </span>
                          <span className="block text-[12px]" style={{ color: '#5C5C5A' }}>
                            PNG, JPG or WebP · max 1.5 MB
                          </span>
                        </span>
                        <input type="file" accept="image/png,image/jpeg,image/webp" className="hidden" onChange={onLogoChange} />
                      </label>
                    </div>
                    <label className="flex items-start gap-2.5 cursor-pointer">
                      <input
                        type="checkbox"
                        checked={form.acceptedTerms}
                        onChange={e => setForm({ ...form, acceptedTerms: e.target.checked })}
                        className="mt-1"
                      />
                      <span className="text-[13px] leading-snug" style={{ color: '#3F3F3D' }}>
                        I accept the Keeng terms of use and confirm the salon details above are correct.
                      </span>
                    </label>
                  </>
                )}

                <div className="flex gap-2">
                  {invite && step === 2 && (
                    <button
                      type="button"
                      onClick={() => { setStep(1); setError('') }}
                      className="type-label flex-1"
                      style={{
                        background: '#F5F5F4',
                        color: '#0A0A0A',
                        borderRadius: '10px',
                        minHeight: '46px',
                        border: '1px solid rgba(10,10,10,0.12)',
                        cursor: 'pointer',
                      }}
                    >
                      Back
                    </button>
                  )}
                  <button
                    type="submit"
                    disabled={busy || (invite && !previewReady)}
                    className="type-label flex-[1.4] flex items-center justify-center gap-2"
                    style={{
                      background: '#1A1A1A',
                      color: '#FFFFFF',
                      borderRadius: '10px',
                      minHeight: '46px',
                      opacity: busy || (invite && !previewReady) ? 0.7 : 1,
                      border: 'none',
                      cursor: busy || (invite && !previewReady) ? 'wait' : 'pointer',
                    }}
                  >
                    {(busy || (invite && !previewReady)) && <Loader2 size={15} className="animate-spin" />}
                    {!invite
                      ? 'Save password'
                      : step === 1 && needsOnboarding
                        ? 'Continue'
                        : 'Activate account'}
                  </button>
                </div>
              </form>
            )}
          </div>
        </div>
      </motion.div>
    </div>
  )
}
