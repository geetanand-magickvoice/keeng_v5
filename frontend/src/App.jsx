import { useEffect } from 'react'
import { BrowserRouter, Routes, Route, Navigate, useLocation, useParams } from 'react-router-dom'
import LoginPage from './pages/auth/LoginPage'
import RegisterPage from './pages/auth/RegisterPage'
import ForgotPasswordPage from './pages/auth/ForgotPasswordPage'
import SetPasswordPage from './pages/auth/SetPasswordPage'
import DashboardLayout from './components/layout/DashboardLayout'
import DashboardHome from './pages/dashboard/DashboardHome'
import AppointmentsPage from './pages/dashboard/AppointmentsPage'
import CustomersPage from './pages/dashboard/CustomersPage'
import BillingPage from './pages/dashboard/BillingPage'
import StaffPage from './pages/dashboard/StaffPage'
import ServicesPage from './pages/dashboard/ServicesPage'
import InventoryPage from './pages/dashboard/InventoryPage'
import MembershipPage from './pages/dashboard/MembershipPage'
import MarketingPage from './pages/dashboard/MarketingPage'
import ReportsPage from './pages/dashboard/ReportsPage'
import BranchesPage from './pages/dashboard/BranchesPage'
import SettingsPage from './pages/dashboard/SettingsPage'
import BillingFlagsPage from './pages/platform/BillingFlagsPage'
import CalendarPage from './pages/dashboard/CalendarPage'
import CustomerCataloguePage from './pages/CustomerCataloguePage'
import LandingPage from './pages/landing/LandingPage'
import FeaturesPage from './pages/landing/FeaturesPage'
import PricingPage from './pages/landing/PricingPage'
import AboutPage from './pages/landing/AboutPage'
import SolutionsPage from './pages/landing/SolutionsPage'
import { GuestOnly, RequireAuth, RequireModule } from './components/auth/ProtectedRoute'
import { PreviewBanner } from './components/auth/PreviewBanner'
import { LIVE_MODULES, useAuth } from './store/auth'
import { catalogueSlugFromHost, deskPath, deskRest, groupHex, isHexSegment } from './lib/paths'

const modulePages = [
  ['appointments', 'appointments', AppointmentsPage, 'V2'],
  ['calendar', 'calendar', CalendarPage, 'V2'],
  ['customers', 'customers', CustomersPage, 'V2'],
  ['billing', 'billing', BillingPage, 'V3'],
  ['staff', 'staff', StaffPage, 'V2'],
  ['catalogue', 'services', ServicesPage, 'V2'],
  ['inventory', 'inventory', InventoryPage, 'V3'],
  ['membership', 'membership', MembershipPage, 'V2'],
  ['marketing', 'marketing', MarketingPage, 'V3'],
  ['reports', 'reports', ReportsPage, 'V3'],
  ['branches', 'branches', BranchesPage],
  ['settings', 'settings', SettingsPage],
  ['plans', 'plans', BillingFlagsPage],
]

function ModulePage({ module, release, Page }) {
  const live = LIVE_MODULES.has(module)
  return (
    <>
      {!live && <PreviewBanner release={release} />}
      <Page />
    </>
  )
}

function deskChildRoutes() {
  return (
    <>
      <Route index element={<DashboardHome />} />
      {modulePages.map(([path, module, Page, release]) => (
        <Route
          key={path}
          path={path}
          element={<RequireModule module={module}><ModulePage module={module} release={release} Page={Page} /></RequireModule>}
        />
      ))}
      <Route path="services" element={<Navigate to="../catalogue" replace />} />
    </>
  )
}

/** Keep SA / team users on /{hex}/dashboard…; platform admin on /dashboard…. */
function DeskGate({ mode }) {
  const user = useAuth(s => s.user)
  const ensureDeskHex = useAuth(s => s.ensureDeskHex)
  const location = useLocation()
  const { groupHex: urlHex } = useParams()
  const mine = groupHex(user)

  useEffect(() => {
    // Backfill hex on older sessions so SA desk URLs appear after deploy.
    ensureDeskHex?.()
  }, [ensureDeskHex, user?.id])

  if (mode === 'plain') {
    if (mine) {
      const rest = deskRest(location.pathname)
      return <Navigate to={`${deskPath(user, rest)}${location.search}`} replace />
    }
    return <DashboardLayout />
  }

  // mode === 'hex'
  if (!isHexSegment(urlHex)) {
    return <Navigate to={deskPath(user)} replace />
  }
  if (!mine) {
    const rest = deskRest(location.pathname)
    return <Navigate to={`${deskPath(user, rest)}${location.search}`} replace />
  }
  if (String(urlHex).toUpperCase() !== String(mine).toUpperCase()) {
    const rest = deskRest(location.pathname)
    return <Navigate to={`${deskPath(user, rest)}${location.search}`} replace />
  }
  return <DashboardLayout />
}

export default function App() {
  const bootstrap = useAuth(s => s.bootstrap)
  useEffect(() => { bootstrap() }, [bootstrap])
  const salonHost = catalogueSlugFromHost()

  if (salonHost) {
    return (
      <BrowserRouter>
        <Routes>
          <Route path="*" element={<CustomerCataloguePage />} />
        </Routes>
      </BrowserRouter>
    )
  }

  return (
    <BrowserRouter>
      <Routes>
        <Route path="/" element={<LandingPage />} />
        <Route path="/features" element={<FeaturesPage />} />
        <Route path="/pricing" element={<PricingPage />} />
        <Route path="/about" element={<AboutPage />} />
        <Route path="/solutions" element={<SolutionsPage />} />
        <Route path="/login" element={<GuestOnly><LoginPage /></GuestOnly>} />
        <Route path="/register" element={<GuestOnly><RegisterPage /></GuestOnly>} />
        <Route path="/forgot-password" element={<ForgotPasswordPage />} />
        <Route path="/reset-password" element={<SetPasswordPage mode="reset" />} />
        <Route path="/accept-invite" element={<SetPasswordPage mode="invite" />} />
        <Route path="/:groupHex/catalogue" element={<CustomerCataloguePage />} />
        <Route element={<RequireAuth />}>
          <Route path="/dashboard" element={<DeskGate mode="plain" />}>
            {deskChildRoutes()}
          </Route>
          <Route path="/:groupHex/dashboard" element={<DeskGate mode="hex" />}>
            {deskChildRoutes()}
          </Route>
        </Route>
        <Route path="*" element={<Navigate to="/login" replace />} />
      </Routes>
    </BrowserRouter>
  )
}
