/**
 * The areas of the settings, each with its own address (`/settings/<slug>`, plan "Einstellungen", as nexnotes;
 * AC-3): "Mein Konto" for every account (Profile, Security, Appearance, Notifications, Connections), "Server" for the operator only (General,
 * Sign-in, Mail, Storage and backups, Accounts, Log), and "Über nexbasket" (`/settings/about`) for everyone, set apart
 * at the end. "Verbindungen" holds under Mein Konto the paired devices, the API keys and the AI tools, under Server
 * what may reach this server at all; nexbasket connects with no other nex app, so both carry a line of their own
 * (`own`) instead of the kit's, which names those. Titles and lines of the shared areas come from the ui kit
 * (`areaText`); nexbasket's own keep theirs. `/settings` alone is the list on a phone and the profile beside it on a
 * wider page.
 */
import type { GeneralPart, IconLike } from '../../vendor/nexui'
import type { Me } from '../../api/client'

type Role = Me['role']

/** The cards of Server › General, in their order (`SettingsAreas.tsx`); its line names only these (ui 1.1.3, U-3). */
export const GENERAL_PARTS: readonly GeneralPart[] = ['languages']

export type AreaSlug =
  | 'profile' | 'security' | 'appearance' | 'notifications' | 'catalog' | 'connections'
  | 'general' | 'server-connections' | 'sign-in' | 'mail' | 'storage' | 'accounts' | 'log' | 'about'
export type AreaGroup = 'account' | 'server'

/** `own`: an area of nexbasket alone, its title and line under `settings.areas.<slug>` of nexbasket's words. */
export type Area = { slug: AreaSlug; group: AreaGroup; icon: IconLike; own?: boolean }

/** In the order of the navigation (plan "Einstellungen", "Reihenfolge Mein Konto" and "Reihenfolge Server"). */
export const AREAS: Area[] = [
  { slug: 'profile', group: 'account', icon: 'UserRound' },
  { slug: 'security', group: 'account', icon: 'ShieldCheck' },
  { slug: 'appearance', group: 'account', icon: 'Palette' },
  { slug: 'notifications', group: 'account', icon: 'Bell' },
  // "Artikel & Icons": what the recognition knows and what this server learned (before 22.12.2026 in the sidebar).
  { slug: 'catalog', group: 'account', icon: 'BookOpen', own: true },
  { slug: 'connections', group: 'account', icon: 'Plug', own: true },
  { slug: 'general', group: 'server', icon: 'SlidersHorizontal' },
  { slug: 'server-connections', group: 'server', icon: 'Plug', own: true },
  { slug: 'sign-in', group: 'server', icon: 'KeyRound' },
  { slug: 'mail', group: 'server', icon: 'Mail' },
  { slug: 'storage', group: 'server', icon: 'HardDrive' },
  { slug: 'accounts', group: 'server', icon: 'Users' },
  { slug: 'log', group: 'server', icon: 'ScrollText' },
]

export const GROUPS: AreaGroup[] = ['account', 'server']

/** "Über nexbasket": an area of every account, below the groups (its `group` only says who may open it). */
export const ABOUT_AREA: Area = { slug: 'about', group: 'account', icon: 'Info' }

/** The area of an address, the groups' and "Über nexbasket". */
export function findArea(slug: AreaSlug): Area | undefined {
  return slug === ABOUT_AREA.slug ? ABOUT_AREA : AREAS.find((area) => area.slug === slug)
}

/** The areas an account may open: the operator all, a member those of its own account. */
export function areasFor(role: Role | undefined): Area[] {
  return role === 'operator' ? AREAS : AREAS.filter((area) => area.group === 'account')
}

export function areaPath(slug: AreaSlug): string {
  return `/settings/${slug}`
}

/**
 * Where an address of the settings leads: the area itself, or the address to go to instead (an area the account may
 * not open goes to the settings' start). `/settings` alone shows the profile (and on a phone the list). The answer of
 * a provider after linking (`?linked=`, `?error=`) comes to `/settings` and belongs to Security, where the providers
 * are.
 */
export function resolveArea(asked: string | undefined, role: Role | undefined, search: string): { area: AreaSlug } | { redirect: string } {
  const allowed = areasFor(role)
  if (asked === undefined) {
    const params = new URLSearchParams(search)
    if (params.has('linked') || params.has('error')) return { redirect: areaPath('security') + search }
    return { area: 'profile' }
  }
  if (asked === ABOUT_AREA.slug || allowed.some((area) => area.slug === asked)) return { area: asked as AreaSlug }
  return { redirect: '/settings' }
}
