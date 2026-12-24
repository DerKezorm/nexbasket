// @vitest-environment jsdom
/**
 * The settings in areas (plan "Einstellungen", the frame of the ui kit): "Mein Konto" with Profile,
 * Security, Appearance, Notifications and Connections, "Server" with General, Sign-in, Mail, Storage and backups, Accounts and Log, and "Über
 * nexbasket" set apart. Each area at its own address, a member sent
 * from a server area to the profile, every card in its area.
 */
import { act } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { MemoryRouter, Route, Routes, useLocation } from 'react-router-dom'

import i18n from '../../i18n'
import { AuthProvider } from '../../state/auth'
import { areaText, NEXUI_TEXTS } from '../../vendor/nexui'
import { resolveArea } from './areas'

const KIT = NEXUI_TEXTS.en
const title = (slug: string) => areaText(KIT, slug, { app: 'nexbasket', things: 'lists', thingsDative: 'lists' })!.title

let role: 'member' | 'operator' = 'operator'
let canAdd = true
let root: Root
let box: HTMLDivElement

const ME = {
  id: 1, name: 'tester', display_name: 'Tester', email: 'tester@example.com', email_confirmed: true, sign_in: 'password', language: '',
  two_factor: false, two_factor_recovery_left: 0, version: '0.1.0', whats_new_seen: '0.1.0', theme: 'system',
}
const SIGN_IN = { password_login: true, factor_required: false, passkeys_allowed: true, password_may_go_off: false, factor_may_go_on: false, second_factor_off: false, public_url: '', operator_has_password: true }

function answer(path: string): unknown {
  const url = path.split('?')[0]
  const answers: Record<string, unknown> = {
    '/api/setup': { needs_setup: false, signed_in: true, code_required: true, version: '0.1.0', min_password: 12 },
    '/api/auth/me': { ...ME, role, passkeys_can_add: canAdd },
    '/api/server/sign-in': SIGN_IN,
    '/api/server/sign-in/readiness': { state: 'warn', open: 1, points: [] },
    '/api/server/mail': { host: '', port: 587, security: 'starttls', user: '', password_set: false, sender: '', sender_name: '', sender_name_default: 'nexbasket', last_ok_at: null, last_error: '', last_error_at: null, waiting: 0 },
    '/api/oidc/authentik/address': { public_url: '', seen: 'http://localhost:3000', forwarded_proto: '', forwarded_host: '', proxy_ignored: false, callback_path: '/api/oidc/authentik/callback', redirect_uri: '', registered_redirect_uri: '', stale: false },
    '/api/server/storage': { app: 'nexbasket', used: 1000, parts: [], complete: true, total: 1e12, disk_used: 1e11, free: 9e11, nearly_full: false, where: {}, network: [] },
    '/api/server/storage/backups': { schedule: { every: 'daily', time: '03:00', keep: 7 }, zone: 'UTC', last: null, count: 0, kept: 0, failure: null, running: false, restore_failure: null, restored: null, restore: 'restart', download_password: false, backups: [] },
    '/api/connections/keys': { app: 'nexbasket', api: true, mcp: true, programs: true, api_path: '/api/v1', mcp_path: '/api/mcp', keys_wait: false, warn_days: 7, kinds: [], keys: [], address: 'http://localhost:3000' },
    '/api/app-devices': { devices: [], has_app: true },
    '/api/connections/mcp/admin': { programs: false, levels: ['read', 'write'], max_level: 'write', blocked_tools: [], tools: [] },
    '/api/connections/admin/keys': { keys: [], warn_days: 7 },
    '/api/connections/interfaces': { api: false, mcp: false, app: true, pairing: true },
    '/api/about': { version: '0.1.0', license: 'AGPL-3.0', repo_url: 'https://example.com/nexbasket', releases_url: 'https://example.com/nexbasket/releases', project_url: '' },
    '/api/about/updates': { update_check: true, checked: false, latest: null, newer: false, checked_at: null, release_url: null, hidden: false },
    '/api/logs/level': { mode: 'normal', until: null, fixed_by_env: false, variable: 'NEXBASKET_LOG_LEVEL', modes: ['quiet', 'normal', 'detailed', 'trace'], durations: [30, 60, 120, 480] },
  }
  return answers[url]
}

beforeEach(async () => {
  ;(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true
  role = 'operator'
  canAdd = true
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: RequestInfo | URL) => {
      const found = answer(String(input)) ?? []
      return new Response(JSON.stringify(found), { status: 200, headers: { 'Content-Type': 'application/json' } })
    }),
  )
  box = document.createElement('div')
  document.body.append(box)
  root = createRoot(box)
  await i18n.changeLanguage('en')
})

afterEach(() => {
  act(() => root.unmount())
  box.remove()
  vi.unstubAllGlobals()
})

async function settle(): Promise<void> {
  for (let i = 0; i < 20; i++) await act(async () => await Promise.resolve())
}

function Where() {
  const location = useLocation()
  return <output data-testid="where">{location.pathname + location.search + location.hash}</output>
}

async function open(at: string): Promise<void> {
  const { FormerAboutAddress, SettingsPage } = await import('../SettingsPage')
  await act(async () =>
    root.render(
      <AuthProvider>
        <MemoryRouter initialEntries={[at]}>
          <Routes>
            <Route path="/settings" element={<SettingsPage />} />
            <Route path="/settings/:tab" element={<SettingsPage />} />
            <Route path="/about" element={<FormerAboutAddress />} />
          </Routes>
          <Where />
        </MemoryRouter>
      </AuthProvider>,
    ),
  )
  await settle()
}

const where = () => box.querySelector('[data-testid="where"]')!.textContent
const $ = (testId: string) => box.querySelector<HTMLElement>(`[data-testid="${testId}"]`)
const current = () => [...box.querySelectorAll('[data-testid="settings-nav"] [aria-current="page"]')].map((entry) => entry.getAttribute('data-testid'))
const heading = () => box.querySelector('h1')!.textContent
const links = () => [...box.querySelectorAll<HTMLAnchorElement>('[data-testid="settings-nav"] a[data-testid^="settings-nav-"]')].map((link) => link.getAttribute('href'))

const ACCOUNT = ['profile', 'security', 'appearance', 'notifications', 'catalog', 'connections']
const SERVER = ['general', 'server-connections', 'sign-in', 'mail', 'storage', 'accounts', 'log']

describe('the addresses of the settings', () => {
  it('each area at its own address, an unknown one to the start', () => {
    for (const kept of [...ACCOUNT, ...SERVER]) expect(resolveArea(kept, 'operator', '')).toEqual({ area: kept })
    for (const kept of ACCOUNT) expect(resolveArea(kept, 'member', '')).toEqual({ area: kept })
    expect(resolveArea(undefined, 'member', '')).toEqual({ area: 'profile' })
    expect(resolveArea('nothing-here', 'operator', '')).toEqual({ redirect: '/settings' })
  })

  it('a member asking for a server area lands on the profile', () => {
    for (const slug of SERVER) expect(resolveArea(slug, 'member', '')).toEqual({ redirect: '/settings' })
  })

  it('the answer of a provider after linking goes to Security, with its message', () => {
    expect(resolveArea(undefined, 'member', '?linked=sso')).toEqual({ redirect: '/settings/security?linked=sso' })
  })

  it('the old address /about leads to the area', async () => {
    await open('/about')
    expect(where()).toBe('/settings/about')
    expect(current()).toEqual(['settings-nav-about'])
  })
})

describe('the navigation of the settings', () => {
  it('the operator sees both groups in the plan\'s order', async () => {
    await open('/settings/sign-in')
    expect(links()).toEqual([...ACCOUNT, ...SERVER, 'about'].map((slug) => `/settings/${slug}`))
    expect(current()).toEqual(['settings-nav-sign-in'])
    expect($('settings-nav-connections')).not.toBeNull()
    expect($('settings-nav-server-connections')).not.toBeNull()
  })

  it('a member sees "Mein Konto" and "Über nexbasket" only', async () => {
    role = 'member'
    await open('/settings')
    expect(links()).toEqual([...ACCOUNT, 'about'].map((slug) => `/settings/${slug}`))
    expect(box.querySelector('[data-group="server"]')).toBeNull()
  })
})

describe('every card in its area', () => {
  const cards = () => [...box.querySelectorAll('section[data-card]')].map((card) => card.getAttribute('data-card'))

  it.each([
    ['profile', ['profile', 'sign-out']],
    ['security', ['security']],
    ['appearance', ['appearance']],
    ['notifications', ['notify-ways', 'sharing']],
    ['general', ['languages']],
    ['sign-in', ['sign-in-ready', 'sign-in', 'sign-in-providers', 'sign-in-authentik']],
    ['mail', ['mail']],
    ['storage', ['storage', 'backups']],
    ['connections', ['devices', 'api-keys', 'ai-tools']],
    ['server-connections', ['interfaces']],
    ['accounts', ['accounts', 'accounts-what-you-see', 'all-api-keys']],
    ['log', ['log']],
    ['about', ['about', 'about-updates', 'about-built-with']],
  ])('%s shows its cards and no others', async (slug, ids) => {
    await open(`/settings/${slug}`)
    expect(cards()).toEqual(ids)
    // 24 px between cards, as the kit's list of cards has it: a wrapper of the app around several cards keeps it.
    const list = box.querySelector('[data-part="settings-cards"]')!
    for (const card of box.querySelectorAll('section[data-card]')) {
      for (let around = card.parentElement; around && around !== list; around = around.parentElement) {
        if (around.querySelectorAll('section[data-card]').length > 1) expect([slug, around.className]).toEqual([slug, expect.stringMatching(/\b(space-y-6|gap-6)\b/)])
      }
    }
  })

  it('a member sees the own version in About, not the card Aktualisierungen, and nexbasket never asks for the state (U15)', async () => {
    role = 'member'
    await open('/settings/about')
    expect(cards()).toEqual(['about', 'about-built-with'])
    const asked = (fetch as unknown as { mock: { calls: unknown[][] } }).mock.calls.map((call) => String(call[0]))
    expect(asked).toContain('/api/about')
    expect(asked).not.toContain('/api/about/updates')
  })

  it('the operator\'s card Aktualisierungen names GitHub and says nexbasket calls nothing else yet (U11)', async () => {
    await open('/settings/about')
    const card = box.querySelector('[data-card="about-updates"]')!
    expect(card.textContent).toContain('api.github.com')
    expect(card.textContent).toContain('calls nobody by itself')
  })

  it('the heading and line of a shared area are the kit\'s', async () => {
    await open('/settings/storage')
    expect(heading()).toBe(title('storage'))
    expect($('settings-area-storage')!.textContent).toContain(areaText(KIT, 'storage', { app: 'nexbasket', things: 'lists', thingsDative: 'lists' })!.text)
  })

  it('the line of Server › Allgemein names only nexbasket\'s cards there, in their order (ui 1.1.3, U-3)', async () => {
    await open('/settings/general')
    const line = $('settings-area-general')!.querySelector('h1 + p')!.textContent
    expect(line).toBe('Added languages.')
    expect(cards()).toEqual(['languages'])
  })
})

describe('every place in the settings is written as the plan writes it (E46)', () => {
  it('group › area › card, never with commas, arrows or "Karte …"', async () => {
    type Files = { readFileSync: (file: string, encoding: string) => string; readdirSync: (folder: string, options: { recursive: true }) => string[] }
    const fsName = 'node:fs'
    const files = (await import(/* @vite-ignore */ fsName)) as Files
    const sources = files
      .readdirSync('src', { recursive: true })
      .map((name) => name.replaceAll('\\', '/'))
      .filter((name) => /\.(tsx?|json)$/.test(name) && !name.includes('.test.') && !name.startsWith('vendor/'))
      .map((name) => [name, files.readFileSync(`src/${name}`, 'utf-8')] as const)
    const AREAS = 'Profil|Sicherheit|Darstellung|Artikel & Icons|Verbindungen|Allgemein|Anmeldung|Mail|Speicher und Sicherung|Konten|Log'
    const wrong = [
      new RegExp(`(Einstellungen|Mein Konto|Server), (${AREAS})\\b`),
      new RegExp(`(Mein Konto|Server|Einstellungen) → `),
      /›[^„"\n]{0,40}, Karte „/,
      new RegExp(`unter „(${AREAS})“`),
    ]
    const found = sources.flatMap(([name, text]) => text.split('\n').filter((line) => wrong.some((rule) => rule.test(line))).map((line) => `${name}: ${line.trim().slice(0, 120)}`))
    expect(found).toEqual([])
  })
})

describe('the box Passkeys under Security (E49)', () => {
  beforeEach(() => {
    vi.stubGlobal('PublicKeyCredential', function PublicKeyCredential() {})
    if (!navigator.credentials) Object.defineProperty(navigator, 'credentials', { value: {}, configurable: true })
  })

  it('offers "Passkey hinzufügen" where the server can add one', async () => {
    await open('/settings/security')
    expect($('passkey-add')).not.toBeNull()
    expect($('passkey-needs-address')).toBeNull()
  })

  it('without a public https address tells the operator where to enter it, with no button', async () => {
    canAdd = false
    await open('/settings/security')
    expect($('passkey-add')).toBeNull()
    expect($('passkey-needs-address-place')!.getAttribute('href')).toBe('/settings/sign-in')
  })

  it('without a public https address tells a member the operator has to enter it', async () => {
    canAdd = false
    role = 'member'
    await open('/settings/security')
    expect($('passkey-add')).toBeNull()
    expect($('passkey-needs-address')).not.toBeNull()
    expect($('passkey-needs-address-place')).toBeNull()
  })
})

describe('the dialog "Passwort ändern" (konten 1.1.2)', () => {
  it('names the fields "Aktuelles Passwort", "Neues Passwort" and "Passwort wiederholen"', async () => {
    await i18n.changeLanguage('de')
    await open('/settings/security')
    await act(async () => $('password-change')!.click())
    await settle()
    const labels = [...document.querySelectorAll('[role="dialog"] label')].map((label) => label.textContent?.trim())
    expect(labels).toEqual(['Aktuelles Passwort', 'Neues Passwort', 'Passwort wiederholen'])
  })
})
