import { useApp } from '../lib/app'

export function HelpCard({ help }: { help: { title: string; lines: string[] } }) {
  const { t } = useApp()
  return (
    <aside
      role="alert"
      className="card border-rose-300 bg-rose-50 text-rose-950 dark:bg-rose-950 dark:text-rose-50 max-w-xl"
    >
      <p className="text-xs uppercase tracking-wide opacity-70">{t('help.real')}</p>
      <p className="font-semibold">{help.title}</p>
      <ul className="mt-1 text-sm space-y-0.5">
        {help.lines.map((l) => (
          <li key={l}>{l}</li>
        ))}
      </ul>
    </aside>
  )
}
