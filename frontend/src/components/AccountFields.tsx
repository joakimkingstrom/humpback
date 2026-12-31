import { useId } from 'react'
import { fieldClass } from './looks'

export const MIN_PASSWORD = 10

/** A labelled field of a sign-in or account form, in the app's look. */
export function AccountField({
  label,
  value,
  onChange,
  type = 'text',
  autoComplete,
  hint,
}: {
  label: string
  value: string
  onChange: (value: string) => void
  type?: 'text' | 'password'
  autoComplete: string
  hint?: string
}) {
  const id = useId()
  return (
    <div className="space-y-1 text-left text-sm">
      <label htmlFor={id} className="block font-medium">
        {label}
      </label>
      <input
        id={id}
        type={type}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        autoComplete={autoComplete}
        autoCapitalize="none"
        spellCheck={false}
        className={`w-full ${fieldClass}`}
      />
      {hint && <p className="text-xs text-muted">{hint}</p>}
    </div>
  )
}

export const PASSWORD_HINT = `At least ${MIN_PASSWORD} characters. A few words in a row are easy to remember and hard to guess.`
export const NAME_HINT = 'Letters, digits, dots, dashes, or underscores.'
/** Whether a name is one the server takes (2 to 32 of the characters above). */
export const validName = (name: string) => /^[A-Za-z0-9][A-Za-z0-9._-]{1,31}$/.test(name)
