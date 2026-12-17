import { useApp } from '../lib/app'

export function HelpCard({ help }: { help: { title: string; lines: string[] } }) {
  const { t } = useApp()
  return (
    <aside
      role="alert"
      className="card border-danger-300 bg-danger-50 text-danger-950 dark:bg-danger-950 dark:text-danger-50 max-w-xl"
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
