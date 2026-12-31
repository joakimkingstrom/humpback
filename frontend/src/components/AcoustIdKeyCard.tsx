import { useAcoustIdKey, useSetAcoustIdKey } from '../api/files'
import { ServiceKeyCard } from './ServiceKeyCard'

/** The instance's AcoustID application key (admins), for identifying music files by sound. */
export function AcoustIdKeyCard() {
  return (
    <ServiceKeyCard
      title="AcoustID application key"
      id="acoustid"
      service="AcoustID"
      env="ACOUSTID_API_KEY"
      field="Application key"
      valid={/^[A-Za-z0-9]{6,64}$/}
      placeholder="Letters and digits"
      query={useAcoustIdKey(true)}
      save={useSetAcoustIdKey()}
    >
      Used to identify music files by their sound (Library → Edit → Tags → Unknown files). Register a free application at{' '}
      <a href="https://acoustid.org/new-application" target="_blank" rel="noreferrer" className="text-accent underline">
        acoustid.org/new-application
      </a>
      .
    </ServiceKeyCard>
  )
}
