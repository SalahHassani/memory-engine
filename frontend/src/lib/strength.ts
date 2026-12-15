// Passphrase strength meter (Phase 2 spec section 8). A rough local estimate: nothing is
// sent anywhere. Long passphrases made of several words score best.

const COMMON = [
  'password',
  'passwort',
  'qwertz',
  'qwerty',
  'letmein',
  'welcome',
  'willkommen',
  'admin',
  'iloveyou',
  'hallo',
  'hello',
  'monkey',
  'dragon',
  'sommer',
  'summer',
  'football',
  'fussball',
  'secret',
  'geheim',
]

export type Strength = { score: 0 | 1 | 2 | 3 | 4; bits: number }

export function passphraseStrength(p: string): Strength {
  if (!p) return { score: 0, bits: 0 }
  let pool = 0
  if (/[a-z]/.test(p)) pool += 26
  if (/[A-Z]/.test(p)) pool += 26
  if (/[0-9]/.test(p)) pool += 10
  if (/[^a-zA-Z0-9]/.test(p)) pool += 33
  if ([...p].some((ch) => ch.charCodeAt(0) > 127)) pool += 30
  let bits = p.length * Math.log2(Math.max(pool, 2))
  const lower = p.toLowerCase()
  if (COMMON.some((w) => lower.includes(w))) bits = Math.min(bits - 20, 30)
  if (/(.)\1{2,}/.test(p)) bits -= 10 // aaa
  if (/(0123|1234|2345|3456|4567|5678|6789|abcd|bcde|cdef)/i.test(p)) bits -= 10
  const unique = new Set(p).size
  if (unique < p.length / 3) bits -= 15
  const words = p
    .trim()
    .split(/[\s\-_.]+/)
    .filter((w) => w.length >= 3).length
  if (words >= 4) bits += 10
  bits = Math.max(0, Math.round(bits))
  const score = (bits < 35 ? 0 : bits < 50 ? 1 : bits < 65 ? 2 : bits < 85 ? 3 : 4) as Strength['score']
  return { score: p.length < 10 ? 0 : score, bits }
}
