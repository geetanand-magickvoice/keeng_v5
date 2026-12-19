/** Super Admin group hex for URL scoping (own hex for SA, sponsor hex for their team). */
export function groupHex(user) {
  if (!user) return null
  if (user.role === 'super_admin') return user.hexCode || user.hex_code || null
  return user.sponsorHexCode || user.sponsor_hex_code || null
}

/** Match SA-XXXXXXXXXXXXXXXX (and similar) path segments. */
export function isHexSegment(seg) {
  return /^[A-Z]{1,2}-[0-9A-F]{8,32}$/i.test(String(seg || '').trim())
}

/**
 * Desk path for the signed-in user.
 * @param {object|null} user
 * @param {string} suffix e.g. '' | '/settings' | '/billing?billId=1'
 */
export function deskPath(user, suffix = '') {
  const extra = suffix.startsWith('/') || suffix.startsWith('?') || !suffix
    ? suffix
    : `/${suffix}`
  const hex = groupHex(user)
  if (hex) return `/${hex}/dashboard${extra}`
  return `/dashboard${extra}`
}

/** Desk path after the group hex. */
export function deskRest(pathname) {
  const stripped = stripGroupHex(pathname)
  return stripped.replace(/^\/dashboard/, '') || ''
}

const CATALOGUE_DOMAIN = 'keeng.app'
const RESERVED_SUBDOMAINS = new Set(['www', 'api', 'app', 'login', 'mail', 'admin', 'keeng', 'localhost', 'catalogue', 'dashboard'])

/** salonname.keeng.app — the label customers see and share. */
export function cataloguePublicUrl(slug) {
  const name = String(slug || '').trim().toLowerCase()
  return name ? `https://${name}.${CATALOGUE_DOMAIN}/catalogue` : ''
}

/** Host label when this browser is already on a salon subdomain. */
export function catalogueSlugFromHost(hostname) {
  const host = String(hostname ?? (typeof window !== 'undefined' ? window.location.hostname : '')).split(':')[0].toLowerCase()
  let sub = ''
  if (host.endsWith(`.${CATALOGUE_DOMAIN}`)) sub = host.slice(0, -(CATALOGUE_DOMAIN.length + 1))
  else if (host.endsWith('.localhost')) sub = host.slice(0, -'.localhost'.length)
  if (!sub || sub.includes('.') || RESERVED_SUBDOMAINS.has(sub)) return null
  return sub
}

/** Open link. On this machine it uses name.localhost so the page loads without DNS. */
export function catalogueOpenUrl(slug) {
  const name = String(slug || '').trim().toLowerCase()
  if (!name) return ''
  if (typeof window === 'undefined') return cataloguePublicUrl(name)
  const host = window.location.hostname
  if (host === 'localhost' || host === '127.0.0.1' || host.endsWith('.localhost')) {
    const port = window.location.port || '5173'
    return `http://${name}.localhost:${port}/catalogue`
  }
  return cataloguePublicUrl(name)
}

/** Catalogue key for API calls: subdomain first, then the path segment. */
export function catalogueKey(pathKey) {
  return catalogueSlugFromHost() || String(pathKey || '').trim()
}

/** Customer catalogue URL. The key is the full desk id plus its salt. */
export function cataloguePath(token) {
  const code = String(token || '').trim()
  return code ? `/${code}/catalogue` : '/catalogue'
}

/** Salted catalogue key from the signed-in desk user. */
export function catalogueToken(user) {
  if (!user) return null
  return user.catalogueToken || user.catalogue_token || null
}

/** Strip a leading /{hex} from a path so we can compare module segments. */
export function stripGroupHex(pathname) {
  const parts = String(pathname || '').split('/').filter(Boolean)
  if (parts.length && isHexSegment(parts[0])) {
    return `/${parts.slice(1).join('/')}`
  }
  return pathname || '/'
}

/** True when pathname is under the desk (with or without hex prefix). */
export function isDeskPath(pathname) {
  const stripped = stripGroupHex(pathname)
  return stripped === '/dashboard' || stripped.startsWith('/dashboard/')
}
