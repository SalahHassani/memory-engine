import {
  useId,
  type InputHTMLAttributes,
  type ReactNode,
  type SelectHTMLAttributes,
  type TextareaHTMLAttributes,
} from 'react'

type Wiring = { id: string; 'aria-describedby'?: string; 'aria-invalid'?: true }

/** A label above the control, an optional hint, and an error that screen readers hear.
 *  Never rely on a placeholder as the only label. */
export function Field({
  label,
  hint,
  error,
  className = '',
  children,
}: {
  label: ReactNode
  hint?: ReactNode
  error?: string
  className?: string
  children: (wiring: Wiring) => ReactNode
}) {
  const id = useId()
  const hintId = hint ? `${id}-hint` : undefined
  const errId = error ? `${id}-err` : undefined
  const describedBy = [hintId, errId].filter(Boolean).join(' ') || undefined
  return (
    <div className={`field ${className}`}>
      <label htmlFor={id} className="field-label">
        {label}
      </label>
      {children({ id, 'aria-describedby': describedBy, ...(error ? { 'aria-invalid': true as const } : {}) })}
      {hint && (
        <p id={hintId} className="field-hint">
          {hint}
        </p>
      )}
      {error && (
        <p id={errId} className="field-error" role="alert">
          {error}
        </p>
      )}
    </div>
  )
}

type Labelled = { label: ReactNode; hint?: ReactNode; error?: string; fieldClassName?: string }

export function TextInput({
  label,
  hint,
  error,
  fieldClassName,
  className = '',
  ...rest
}: Labelled & InputHTMLAttributes<HTMLInputElement>) {
  return (
    <Field label={label} hint={hint} error={error} className={fieldClassName}>
      {(w) => <input className={`input ${className}`} {...w} {...rest} />}
    </Field>
  )
}

export function TextArea({
  label,
  hint,
  error,
  fieldClassName,
  className = '',
  ...rest
}: Labelled & TextareaHTMLAttributes<HTMLTextAreaElement>) {
  return (
    <Field label={label} hint={hint} error={error} className={fieldClassName}>
      {(w) => <textarea className={`input ${className}`} {...w} {...rest} />}
    </Field>
  )
}

/** Native select: the best keyboard and screen-reader support, styled like the inputs. */
export function Select({
  label,
  hint,
  error,
  fieldClassName,
  className = '',
  options,
  ...rest
}: Labelled & SelectHTMLAttributes<HTMLSelectElement> & { options: { value: string; label: string }[] }) {
  return (
    <Field label={label} hint={hint} error={error} className={fieldClassName}>
      {(w) => (
        <select className={`input select ${className}`} {...w} {...rest}>
          {options.map((o) => (
            <option key={o.value} value={o.value}>
              {o.label}
            </option>
          ))}
        </select>
      )}
    </Field>
  )
}
