import { passphraseStrength } from '../lib/strength'
import { useApp } from '../lib/app'
import type { Key } from '../lib/i18n'

const COLORS = ['bg-danger-500', 'bg-ember-500', 'bg-warn-500', 'bg-lime-600', 'bg-ok-600']

export function PassphraseMeter({ value, id }: { value: string; id?: string }) {
  const { t } = useApp()
  const { score } = passphraseStrength(value)
  if (!value) return null
  return (
    <div id={id} className="space-y-1" aria-live="polite">
      <div className="flex gap-1" aria-hidden="true">
        {[0, 1, 2, 3, 4].map((i) => (
          <span key={i} className={`h-1.5 flex-1 rounded-full ${i <= score ? COLORS[score] : 'bg-steel-950/10'}`} />
        ))}
      </div>
      <p className="text-xs muted">
        {t('strength.label')}: <strong>{t(`strength.${score}` as Key)}</strong>
        {score < 3 && <> · {t('strength.tip')}</>}
      </p>
    </div>
  )
}
