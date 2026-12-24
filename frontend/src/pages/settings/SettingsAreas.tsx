/**
 * What each area of the settings shows, in the order of the plan "Einstellungen": only cards. The cards stay in their
 * files (`AccountTab`, `AppearanceArea`, `NotificationsArea`, `GeneralCards`, `SignInArea`, `MailArea`, `StorageArea`,
 * `AccountsTab`, `LogCard`, `AboutArea`); an area only picks them. The cards of the API keys and the AI tools are the
 * modules' own (schluessel, mcp).
 */
import { useTranslation } from 'react-i18next'

import { api } from '../../api/client'
import { CatalogArea } from '../../basket/CatalogPage'
import { mcpRequest, useMcpWords } from '../../lib/mcp'
import { useAuth } from '../../state/auth'
import { McpOperatorSettings, PendingRequests, ToolRights } from '../../vendor/nexmcp'
import { AllKeysCard, ApiKeysCard, InterfacesCard, ToolsCard, type KeyRequest } from '../../vendor/nexschluessel'
import { AboutArea } from './AboutArea'
import { AccountsTab } from './AccountsTab'
import { AccountTab } from './AccountTab'
import { AppearanceArea } from './AppearanceArea'
import type { AreaSlug } from './areas'
import { ConnectionDevices } from './DeviceParts'
import { LanguagesCard } from './GeneralCards'
import { LogCard } from './LogCard'
import { MailArea } from './MailArea'
import { NotificationsArea } from './NotificationsArea'
import { SignInArea } from './SignInArea'
import { StorageArea } from './StorageArea'

/** Where `/api/v1` is described: `docs/api.md` of the repository. */
const API_DOCS = 'https://github.com/DerKezorm/nexbasket/blob/main/docs/api.md'

/** nexbasket's client for the modules' cards (its tab header, its errors). */
const request: KeyRequest = <T,>(path: string, init: Parameters<KeyRequest>[1] = {}) => api<T>(path, init)

/** My account › Connections: the iPhone and iPad app, the API keys, the AI tools with what waits for a yes. */
function ConnectionsArea() {
  const { t, i18n } = useTranslation()
  const { me } = useAuth()
  const words = useMcpWords()
  const areas = { areas: t('mcp.areas') }
  return (
    <>
      <ConnectionDevices />
      <ApiKeysCard request={request} things={t('settings.things')} thingsDative={t('settings.thingsDative')} words={areas} docsHref={API_DOCS} operator={me?.role === 'operator'} language={i18n.language} />
      <ToolsCard request={request} words={areas} language={i18n.language} extra={(key) => <ToolRights request={mcpRequest} keyId={key.id} words={words} />}>
        <PendingRequests request={mcpRequest} words={words} viewHref={(entry) => `/mcp/requests/${entry.id}`} />
      </ToolsCard>
    </>
  )
}

/** Server › Connections: what may reach this server at all (API, AI tools with their limits, the iPhone app, pairing). */
function ServerConnectionsArea() {
  const { i18n } = useTranslation()
  const words = useMcpWords()
  return <InterfacesCard request={request} docsHref={API_DOCS} language={i18n.language} after={{ mcp: <McpOperatorSettings request={mcpRequest} words={words} /> }} />
}

/** Server › Accounts: the accounts, then the keys of all of them. */
function AccountsArea() {
  const { t, i18n } = useTranslation()
  return (
    <>
      <AccountsTab />
      <AllKeysCard request={request} words={{ areas: t('mcp.areas') }} language={i18n.language} />
    </>
  )
}

export function AreaContent({ area }: { area: AreaSlug }) {
  switch (area) {
    case 'profile':
    case 'security':
      return <AccountTab part={area} />
    case 'appearance':
      return <AppearanceArea />
    case 'notifications':
      return <NotificationsArea />
    case 'catalog':
      return <CatalogArea />
    case 'connections':
      return <ConnectionsArea />
    case 'server-connections':
      return <ServerConnectionsArea />
    case 'general':
      return <LanguagesCard />
    case 'sign-in':
      return <SignInArea />
    case 'mail':
      return <MailArea />
    case 'storage':
      return <StorageArea />
    case 'accounts':
      return <AccountsArea />
    case 'log':
      return <LogCard />
    case 'about':
      return <AboutArea />
  }
}
