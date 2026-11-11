import { useEffect, useRef } from 'react'

/** Minimal typing for Google Identity Services (https://accounts.google.com/gsi/client). */
declare global {
  interface Window {
    google?: {
      accounts: {
        id: {
          initialize: (o: { client_id: string; callback: (r: { credential: string }) => void }) => void
          renderButton: (el: HTMLElement, o: Record<string, unknown>) => void
        }
      }
    }
  }
}

const CLIENT_ID = import.meta.env.VITE_GOOGLE_CLIENT_ID as string | undefined
export const googleEnabled = !!CLIENT_ID

let scriptPromise: Promise<void> | null = null
function loadScript() {
  scriptPromise ??= new Promise((resolve, reject) => {
    const s = document.createElement('script')
    s.src = 'https://accounts.google.com/gsi/client'
    s.async = true
    s.onload = () => resolve()
    s.onerror = () => reject(new Error('Google script failed to load'))
    document.head.appendChild(s)
  })
  return scriptPromise
}

/** Renders Google's own "Continue with Google" button; calls onCredential with the ID token. */
export default function GoogleButton({ onCredential }: { onCredential: (idToken: string) => void }) {
  const ref = useRef<HTMLDivElement>(null)
  const cb = useRef(onCredential)
  useEffect(() => { cb.current = onCredential })

  useEffect(() => {
    if (!CLIENT_ID) return
    let cancelled = false
    loadScript().then(() => {
      if (cancelled || !ref.current || !window.google) return
      window.google.accounts.id.initialize({ client_id: CLIENT_ID, callback: (r) => cb.current(r.credential) })
      window.google.accounts.id.renderButton(ref.current, { theme: 'outline', size: 'large', text: 'continue_with', width: 356 })
    }).catch(() => { /* button simply doesn't render */ })
    return () => { cancelled = true }
  }, [])

  if (!CLIENT_ID) return null
  return <div ref={ref} style={{ display: 'flex', justifyContent: 'center', minHeight: 44 }} />
}
