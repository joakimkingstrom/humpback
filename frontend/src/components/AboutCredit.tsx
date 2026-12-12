import type { About } from '../aboutText'

/** Where a looked-up text is from, with the page and the licence. Nothing for a text of the library's own. */
export function AboutCredit({ item, className = '' }: { item: { summary: string | null; about?: About | null }; className?: string }) {
  const about = item.about
  if (item.summary || !about) return null
  return (
    <p className={`text-xs text-muted ${className}`}>
      From{' '}
      {about.url ? (
        <a href={about.url} target="_blank" rel="noopener noreferrer" className="underline hover:text-text">
          {about.source}
        </a>
      ) : (
        about.source
      )}
      {about.licence ? ` · ${about.licence}` : ''}
    </p>
  )
}
