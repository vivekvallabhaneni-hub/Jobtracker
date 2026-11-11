/** Mirrors the server's password rules for live feedback only. The server (PasswordPolicy) is the authority. */
const COMMON = new Set([
  'password', 'passwrd', 'passw', 'passwort', 'qwerty', 'qwertyuiop', 'qwertyui', 'asdfghjkl', 'zxcvbnm', 'letmein', 'welcome', 'admin',
  'administrator', 'iloveyou', 'monkey', 'dragon', 'football', 'baseball', 'basketball', 'abcdef', 'abcdefgh', 'abcdefghij',
  'trustno', 'sunshine', 'princess', 'master', 'shadow', 'superman', 'batman', 'login', 'whatever', 'starwars', 'hello',
  'helloworld', 'freedom', 'jobtracker', 'changeme', 'secret', 'computer', 'internet', 'samsung', 'google',
  'mustang', 'michael', 'jennifer', 'charlie', 'access', 'flower', 'loveme', 'ninja', 'cricket', 'india',
  'iloveindia', 'krishna', 'ganesh', 'sachin', 'nxtwave', 'naukri', 'linkedin',
])

export interface PasswordCheck { label: string; ok: boolean }

export function passwordChecks(password: string, email: string, name: string): PasswordCheck[] {
  const lower = password.toLowerCase()
  const letters = lower.replace(/[^a-z]/g, '')
  const personal: string[] = []
  const local = email.toLowerCase().split('@')[0].replace(/[^a-z0-9]/g, '')
  if (local.length >= 4) personal.push(local)
  for (const t of name.toLowerCase().split(/[^a-z0-9]+/)) if (t.length >= 4) personal.push(t)

  const common = COMMON.has(letters) || [...COMMON].some((c) => c.length >= 5 && letters === c + c)
  return [
    { label: 'At least 10 characters', ok: password.length >= 10 },
    { label: 'Not a common password, and has letters', ok: letters.length > 0 && !common && new Set(password).size >= 4 },
    { label: 'Not made from your name or email', ok: !personal.some((p) => lower.includes(p)) },
  ]
}
