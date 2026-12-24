import { Fragment, type ReactNode } from 'react'
import { Navigate, Route, Routes, useLocation } from 'react-router-dom'

import { AppShell } from './components/AppShell'
import { NotFoundPage } from './components/NotFound'
import { EmailPage, ForgotPage, InvitePage, LoginPage, ResetPage, SetupPage } from './pages/AuthPages'
import { CatalogPage } from './basket/CatalogPage'
import { HomePage } from './basket/HomePage'
import { ListPage } from './basket/ListPage'
import { StatsPage } from './basket/StatsPage'
import { McpConsentPage, McpRequestPage } from './pages/McpPages'
import { FormerAboutAddress, SettingsPage } from './pages/SettingsPage'
import { useAuth } from './state/auth'
import { AppConnectRoute } from './pages/settings/DeviceParts'

/**
 * Everything behind the sign-in: without an account the page goes to the sign-in, and comes back after. An account
 * that still has to set up its second factor (the operator requires one) reaches the settings only, at Security.
 *
 * Inside the shell: the start with all lists (`/`), one list (`/l/<id>`), the statistics of one list or of all
 * (`/l/<id>/stats`, `/stats`) and the settings (the catalog with the learned words is one of them; `/catalog` leads
 * there). Another account in the same tab gets the shell drawn anew; the stores outside the
 * tree forget the account before through `state/account.ts`. Every other page sends a visitor without a session to
 * the sign-in.
 */
function SignedIn({ children }: { children: ReactNode }) {
  const { status, me, ended } = useAuth()
  const location = useLocation()
  if (status === 'loading') return null
  if (status === 'setup') return <Navigate to="/setup" replace />
  if (status === 'signedOut') return <Navigate to={`/login?${ended ? 'ended=1&' : ''}next=${encodeURIComponent(location.pathname + location.search)}`} replace />
  if (me?.second_factor_setup_required && !location.pathname.startsWith('/settings')) return <Navigate to="/settings/security" replace />
  // Drawn anew for every account: nothing of the account before stays in the tab.
  return <Fragment key={me?.id ?? 'nobody'}>{children}</Fragment>
}

export default function App() {
  return (
    <Routes>
      <Route path="setup" element={<SetupPage />} />
      <Route path="login" element={<LoginPage />} />
      <Route path="invite/:token" element={<InvitePage />} />
      <Route path="reset/:token" element={<ResetPage />} />
      <Route path="forgot" element={<ForgotPage />} />
      <Route path="email/:token" element={<EmailPage />} />
      {/* The page the iPhone and iPad app opens to sign in (module geraete): behind the sign-in, outside the shell. */}
      <Route
        path="app-connect"
        element={
          <SignedIn>
            <AppConnectRoute />
          </SignedIn>
        }
      />
      {/* An AI tool asks to connect (OAuth), and one call that waits for a yes (module mcp): the same way. */}
      <Route
        path="oauth/authorize"
        element={
          <SignedIn>
            <McpConsentPage />
          </SignedIn>
        }
      />
      <Route
        path="mcp/requests/:id"
        element={
          <SignedIn>
            <McpRequestPage />
          </SignedIn>
        }
      />
      <Route
        element={
          <SignedIn>
            <AppShell />
          </SignedIn>
        }
      >
        <Route index element={<HomePage />} />
        <Route path="l/:listId" element={<ListPage />} />
        <Route path="l/:listId/stats" element={<StatsPage />} />
        <Route path="stats" element={<StatsPage />} />
        <Route path="catalog" element={<CatalogPage />} />
        <Route path="settings" element={<SettingsPage />} />
        <Route path="settings/:tab" element={<SettingsPage />} />
        {/* "Über nexbasket" is an area of the settings; `/about` leads there. */}
        <Route path="about" element={<FormerAboutAddress />} />
        {/* An address no page answers to says so, instead of silently showing the start. */}
        <Route path="*" element={<NotFoundPage />} />
      </Route>
    </Routes>
  )
}
