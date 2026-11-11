import { useId } from 'react'
import { passwordChecks } from '../lib/password'

/**
 * A new-password input with a live rules checklist. The checklist sits OUTSIDE the label (so the field's accessible
 * name stays "Password") and is linked with aria-describedby. The server enforces the real rules.
 */
export default function PasswordField({ label, value, onChange, email, name }: {
  label: string
  value: string
  onChange: (value: string) => void
  email: string
  name: string
}) {
  const rulesId = useId()
  const checks = passwordChecks(value, email, name)
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
      <label className="field">{label}
        <input className="input" type="password" autoComplete="new-password" required maxLength={72}
          aria-describedby={rulesId} value={value} onChange={(e) => onChange(e.target.value)} />
      </label>
      <ul id={rulesId} style={{ margin: 0, padding: 0, listStyle: 'none', display: 'flex', flexDirection: 'column', gap: 2, fontSize: 12 }}>
        {checks.map((c) => (
          <li key={c.label} style={{ color: !value ? 'var(--subtle)' : c.ok ? 'var(--ok-ink)' : 'var(--danger)' }}>
            <span aria-hidden="true">{!value ? '○' : c.ok ? '✓' : '✗'}</span> {c.label}
          </li>
        ))}
      </ul>
    </div>
  )
}
