/**
 * Hands the dashboard session to the Chrome extension.
 * The extension injects a small content script on the dashboard origin that listens for these
 * window messages (same origin only) and stores the token for its background worker.
 */
const SOURCE = 'jobtracker-dashboard'

export function shareSessionWithExtension(token: string, user: { email: string; name: string | null }) {
  window.postMessage({ source: SOURCE, type: 'AUTH_TOKEN', token, user }, window.location.origin)
}

export function signOutExtension() {
  window.postMessage({ source: SOURCE, type: 'LOGOUT' }, window.location.origin)
}

/** Oldest extension version this dashboard works properly with. Older copies (or ones that report nothing) need a reload. */
export const MIN_EXTENSION_VERSION = '0.5.0'

export interface ExtensionInfo {
  present: boolean
  /** email of the account the extension is currently signed in as, if any */
  account: string | null
  /** version the extension reports (null for old copies that don't report one) */
  version: string | null
}

const parts = (v: string) => v.split('.').map((n) => parseInt(n, 10) || 0)

/** True when the extension is installed but older than MIN_EXTENSION_VERSION (or too old to report its version). */
export function isOutdated(info: ExtensionInfo): boolean {
  if (!info.present) return false
  if (!info.version) return true
  const [a, b] = [parts(info.version), parts(MIN_EXTENSION_VERSION)]
  for (let i = 0; i < 3; i++) if ((a[i] ?? 0) !== (b[i] ?? 0)) return (a[i] ?? 0) < (b[i] ?? 0)
  return false
}

/** Reports when the extension's content script announces itself (and again whenever its account changes). */
export function onExtensionPresence(cb: (info: ExtensionInfo) => void): () => void {
  const handler = (e: MessageEvent) => {
    if (e.source !== window || e.origin !== window.location.origin) return
    if (e.data?.source === 'jobtracker-extension' && e.data?.type === 'EXTENSION_READY') {
      cb({
        present: true,
        account: typeof e.data.account === 'string' ? e.data.account : null,
        version: typeof e.data.version === 'string' ? e.data.version : null,
      })
    }
  }
  window.addEventListener('message', handler)
  window.postMessage({ source: SOURCE, type: 'PING_EXTENSION' }, window.location.origin)
  return () => window.removeEventListener('message', handler)
}
