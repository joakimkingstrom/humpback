import { useState } from 'react'
import { useJamBaseKey, useSetJamBaseKey } from '../api/live'
import { formatRelative } from '../format'
import { ServiceKeyCard } from './ServiceKeyCard'

/** The instance's JamBase key (admins), for Gigs → Upcoming, and this month's requests. */
export function JamBaseKeyCard() {
  const [check, setCheck] = useState(false)
  const key = useJamBaseKey(true, check)
  const quota = key.data?.quota as { usedCalls?: number; quota?: number | null; periodEnd?: string } | null | undefined
  return (
    <ServiceKeyCard
      title="JamBase API key"
      id="jambase"
      service="JamBase"
      env="JAMBASE_API_KEY"
      field="API key"
      valid={/^jbd_[A-Za-z0-9_-]{8,200}$/}
      placeholder="jbd_…"
      query={key}
      save={useSetJamBaseKey()}
      status={
        <p className="text-muted">
          This month: {key.data?.calls} of {key.data?.cap} requests.
          {quota?.usedCalls != null && (
            <>
              {' '}
              JamBase counted {quota.usedCalls}
              {quota.quota != null && ` of ${quota.quota}`}
              {key.data?.quota_checked_at && ` (${formatRelative(key.data.quota_checked_at)})`}.
            </>
          )}{' '}
          <button type="button" className="text-accent underline" onClick={() => setCheck(true)} disabled={check && key.isFetching}>
            Check now
          </button>
        </p>
      }
    >
      Finds the gigs for Gigs → Upcoming. The free Developer plan at{' '}
      <a href="https://data.jambase.com" target="_blank" rel="noreferrer" className="text-accent underline">
        data.jambase.com
      </a>{' '}
      is for non-commercial use, with 1,000 requests per month. Requests beyond that are billed, so Humpback stops at the limit set below.
    </ServiceKeyCard>
  )
}
