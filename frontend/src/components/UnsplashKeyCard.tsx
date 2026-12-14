import { useSetUnsplashKey, useUnsplashKey } from '../api/playlistArt'
import { ServiceKeyCard } from './ServiceKeyCard'

/** The instance's Unsplash access key (admins): photos for playlist images. */
export function UnsplashKeyCard() {
  return (
    <ServiceKeyCard
      title="Unsplash"
      id="unsplash"
      service="Unsplash"
      env="UNSPLASH_ACCESS_KEY"
      field="Access key"
      valid={/^[A-Za-z0-9_-]{20,100}$/}
      query={useUnsplashKey(true)}
      save={useSetUnsplashKey()}
    >
      Lets people search Unsplash photos for a playlist image (playlist editor → Image → Unsplash). Create an app at{' '}
      <a href="https://unsplash.com/oauth/applications" target="_blank" rel="noreferrer" className="text-accent underline">
        unsplash.com/oauth/applications
      </a>{' '}
      and paste its <em>Access Key</em>. New apps are in demo mode, with 50 searches per hour, which is plenty. Each photo is credited to
      its photographer in Humpback, as Unsplash requires.
    </ServiceKeyCard>
  )
}
