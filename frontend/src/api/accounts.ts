import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api, ApiError, unwrap, type Schemas } from './client'
import { keys } from './hooks'

/**
 * Accounts of Humpback's own: signing in with a name and a password instead of plex.tv,
 * invite links for new people, and reset links for a forgotten password.
 */

const invites = ['admin', 'invites'] as const

/** Signed in: what "me" is, is known. */
function useSignedIn() {
  const qc = useQueryClient()
  return (me: unknown) => {
    qc.setQueryData(keys.me, me)
    void qc.invalidateQueries()
  }
}

export function useLogin() {
  const signedIn = useSignedIn()
  return useMutation({
    mutationFn: (body: { username: string; password: string }) => unwrap(api.POST('/api/auth/login', { body })),
    onSuccess: signedIn,
  })
}

/** The very first account (the admin's), with the setup code from the log. */
export function useFirstAccount() {
  const signedIn = useSignedIn()
  return useMutation({
    mutationFn: (body: { username: string; password: string; setup_code: string }) => unwrap(api.POST('/api/auth/setup/account', { body })),
    onSuccess: signedIn,
  })
}

export function useInviteState(token: string) {
  return useQuery({
    queryKey: ['auth', 'invite', token],
    queryFn: () => unwrap(api.GET('/api/auth/invite/{token}', { params: { path: { token } } })),
    retry: false,
  })
}

export function useAcceptInvite(token: string) {
  const signedIn = useSignedIn()
  return useMutation({
    mutationFn: (body: { username: string; password: string }) =>
      unwrap(api.POST('/api/auth/invite/{token}/account', { params: { path: { token } }, body })),
    onSuccess: signedIn,
  })
}

export function useResetPassword(token: string) {
  const signedIn = useSignedIn()
  return useMutation({
    mutationFn: (password: string) =>
      unwrap(api.POST('/api/auth/invite/{token}/password', { params: { path: { token } }, body: { password } })),
    onSuccess: signedIn,
  })
}

export function useSetPassword() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (body: { current?: string; new: string }) => unwrap(api.PUT('/api/auth/me/password', { body })),
    onSuccess: (me) => qc.setQueryData(keys.me, me),
  })
}

export function useInvites() {
  return useQuery({ queryKey: invites, queryFn: () => unwrap(api.GET('/api/admin/invites')) })
}

export function useCreateInvite() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (note: string) => unwrap(api.POST('/api/admin/invites', { body: { note: note || null } })),
    onSuccess: () => qc.invalidateQueries({ queryKey: invites }),
  })
}

export function useResetLink() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (userId: number) => unwrap(api.POST('/api/admin/users/{user_id}/reset-link', { params: { path: { user_id: userId } } })),
    onSuccess: () => qc.invalidateQueries({ queryKey: invites }),
  })
}

export function useRemoveInvite() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (id: number) => unwrap(api.DELETE('/api/admin/invites/{invite_id}', { params: { path: { invite_id: id } } })),
    onSuccess: () => qc.invalidateQueries({ queryKey: invites }),
  })
}

/** The address an invite or reset link's token is opened at. */
export const inviteLink = (token: string) => `${window.location.origin}/invite/${token}`

// --- passkeys ---------------------------------------------------------------------------

const signedInWhere = ['auth', 'sessions'] as const

export type SignedInWhere = Schemas['SignedInOut']

/** Where this account is signed in: every browser and app, the one in use first. */
export function useSignedInWhere() {
  return useQuery({ queryKey: signedInWhere, queryFn: () => unwrap(api.GET('/api/auth/sessions')) })
}

/** Sign one of the other browsers or apps out. */
export function useSignOutThere() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (key: string) => unwrap(api.DELETE('/api/auth/sessions/{key}', { params: { path: { key } } })),
    onSuccess: () => qc.invalidateQueries({ queryKey: signedInWhere }),
  })
}

const passkeys = ['auth', 'passkeys'] as const

type Json = Record<string, unknown>
type Prompt = {
  parseCreationOptionsFromJSON?: (options: Json) => CredentialCreationOptions['publicKey']
  parseRequestOptionsFromJSON?: (options: Json) => CredentialRequestOptions['publicKey']
}
const prompt = (): Prompt | undefined => (window as unknown as { PublicKeyCredential?: Prompt }).PublicKeyCredential

/** Whether this is the desktop app (its bridge is there). The app can't use passkeys: Electron
 * has no passkey prompt, and macOS only gives an app passkeys for addresses its developer
 * registered with Apple, which a server of your own can't be. (Asked, it never answers.) */
export const inDesktopApp = () => typeof window !== 'undefined' && Boolean((window as { humpback?: { native?: unknown } }).humpback?.native)

/** The desktop app's bridge, for signing in (its version 4: clients/desktop/src/bridge.ts). */
type SignInBridge = {
  version: number
  signInWithBrowser?: () => Promise<{ code: string; secret: string } | { problem: string } | null>
  cancelSignIn?: () => void
  accessSeen?: () => Promise<boolean>
}
const signInBridge = (): SignInBridge | null =>
  typeof window === 'undefined' ? null : ((window as { humpback?: { native?: SignInBridge } }).humpback?.native ?? null)

/** Whether the desktop app can sign in from your browser, where passkeys and sign-in providers
 * work (its bridge's version 4). */
export const browserSignInWorks = () => {
  const native = signInBridge()
  return Boolean(native && native.version >= 4 && native.signInWithBrowser)
}

/** In the desktop app: sign in from your browser. The app opens your server's /app-sign-in page
 * and waits for the code it sends back; this swaps the code and the app's secret for a session.
 * Null when cancelled. */
export function useBrowserSignIn() {
  const signedIn = useSignedIn()
  return useMutation({
    mutationFn: async () => {
      const result = await signInBridge()!.signInWithBrowser!()
      if (result === null) return null
      // (The app's own words: say them as they are.)
      if ('problem' in result) throw new ApiError(0, result.problem)
      return unwrap(api.POST('/api/auth/app-sign-in/redeem', { body: result }))
    },
    onSuccess: (me) => me && signedIn(me),
  })
}

/** Stop waiting for the browser. */
export const cancelBrowserSignIn = () => signInBridge()?.cancelSignIn?.()

/** Whether the app's window has been through Cloudflare Access's sign-in: then the browser may
 * ask for it too. */
export function useAccessSeen() {
  return useQuery({
    queryKey: ['app', 'access-seen'],
    queryFn: async () => (await signInBridge()?.accessSeen?.()) ?? false,
    enabled: browserSignInWorks(),
  })
}

/** Whether this browser can make and use passkeys here (it needs https, or localhost, and a
 * browser from the last couple of years; not the desktop app). */
export const passkeysWork = () =>
  typeof window !== 'undefined' &&
  !inDesktopApp() &&
  window.isSecureContext !== false &&
  !!navigator.credentials &&
  !!prompt()?.parseCreationOptionsFromJSON &&
  !!prompt()?.parseRequestOptionsFromJSON

/** What the browser's passkey prompt gave, as the server takes it. */
function answer(credential: Credential | null): Json {
  if (!credential) throw new Error('No passkey was chosen.')
  return (credential as unknown as { toJSON: () => Json }).toJSON()
}

export function usePasskeys() {
  return useQuery({ queryKey: passkeys, queryFn: () => unwrap(api.GET('/api/auth/passkeys')) })
}

/** Make a passkey for this account on this device (the browser asks), and keep it. */
export function useAddPasskey() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async (name: string) => {
      const options = (await unwrap(api.POST('/api/auth/passkeys/new/options'))) as Json
      const publicKey = prompt()!.parseCreationOptionsFromJSON!(options)
      const credential = answer(await navigator.credentials.create({ publicKey }))
      return unwrap(api.POST('/api/auth/passkeys/new', { body: { credential, name: name || null } }))
    },
    onSuccess: () => qc.invalidateQueries({ queryKey: passkeys }),
  })
}

export function useRemovePasskey() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (id: number) => unwrap(api.DELETE('/api/auth/passkeys/{passkey_id}', { params: { path: { passkey_id: id } } })),
    onSuccess: () => qc.invalidateQueries({ queryKey: passkeys }),
  })
}

/** Sign in with whichever passkey the device has for this address. */
export function usePasskeySignIn() {
  const signedIn = useSignedIn()
  return useMutation({
    mutationFn: async () => {
      const options = (await unwrap(api.POST('/api/auth/passkeys/login/options'))) as Json
      const publicKey = prompt()!.parseRequestOptionsFromJSON!(options)
      const credential = answer(await navigator.credentials.get({ publicKey }))
      return unwrap(api.POST('/api/auth/passkeys/login', { body: { credential } }))
    },
    onSuccess: signedIn,
  })
}

/** Why a passkey prompt came to nothing, in words (closing it isn't an error to show). */
export function passkeyProblem(error: unknown): string | null {
  if (error instanceof DOMException && (error.name === 'NotAllowedError' || error.name === 'AbortError')) return null
  if (error instanceof DOMException && error.name === 'InvalidStateError') return 'This device already has a passkey for this account.'
  return error instanceof Error ? error.message : 'That didn’t work.'
}

// --- passwords for other apps (Subsonic apps) -------------------------------------------

const appPasswords = ['auth', 'app-passwords'] as const

/** The person's passwords for other apps, and the name those apps sign in with. */
export function useAppPasswords() {
  return useQuery({ queryKey: appPasswords, queryFn: () => unwrap(api.GET('/api/app-passwords')) })
}

/** A new one, for the app named: the password itself is in the answer, and nowhere after. */
export function useAddAppPassword() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (name: string) => unwrap(api.POST('/api/app-passwords', { body: { name } })),
    onSuccess: () => qc.invalidateQueries({ queryKey: appPasswords }),
  })
}

export function useRemoveAppPassword() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (id: number) => unwrap(api.DELETE('/api/app-passwords/{password_id}', { params: { path: { password_id: id } } })),
    onSuccess: () => qc.invalidateQueries({ queryKey: appPasswords }),
  })
}

// --- signing in from outside: Cloudflare Access (plan-2026-12-14-oidc) -------------------

/** For the sign-in page: whom Cloudflare Access signed in, when they can continue as that. */
export function useAccessState() {
  return useQuery({ queryKey: ['auth', 'access'], queryFn: () => unwrap(api.GET('/api/auth/access')), retry: false })
}

/** Continue as the person Access signed in (after signing out here, say). */
export function useAccessSignIn() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: () => unwrap(api.POST('/api/auth/access/sign-in')),
    onSuccess: () => void qc.invalidateQueries(),
  })
}

const identities = ['auth', 'identities'] as const

/** The sign-ins from outside linked to your account, and one this browser could link. */
export function useIdentities() {
  return useQuery({ queryKey: identities, queryFn: () => unwrap(api.GET('/api/auth/me/identities')) })
}

export function useLinkAccess() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: () => unwrap(api.POST('/api/auth/me/identities/access')),
    onSuccess: (data) => qc.setQueryData(identities, data),
  })
}

export function useUnlinkIdentity() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (id: number) => unwrap(api.DELETE('/api/auth/me/identities/{identity_id}', { params: { path: { identity_id: id } } })),
    onSuccess: (data) => qc.setQueryData(identities, data),
  })
}

const accessSettings = ['auth', 'access', 'settings'] as const

/** Cloudflare Access as set up here (admins). */
export function useAccessSettings() {
  return useQuery({ queryKey: accessSettings, queryFn: () => unwrap(api.GET('/api/auth/access/settings')) })
}

export function useSetAccessSettings() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (body: { team: string | null; aud: string | null }) => unwrap(api.PUT('/api/auth/access/settings', { body })),
    onSuccess: (data) => qc.setQueryData(accessSettings, data),
  })
}

// --- signing in with an OpenID Connect provider (plan-2026-12-14-oidc, stage 2) ---------------

/** For the sign-in page: whether a provider is set up, and the name on its button. */
export function useOidcState() {
  return useQuery({ queryKey: ['auth', 'oidc'], queryFn: () => unwrap(api.GET('/api/auth/oidc')), retry: false })
}

/** Where the browser goes to sign in with the provider (or, `link`, to link it to this account). */
export function oidcStart(options: { link?: boolean; after?: string } = {}): string {
  const query = new URLSearchParams()
  if (options.link) query.set('link', 'true')
  if (options.after && options.after !== '/') query.set('after', options.after)
  const tail = query.toString()
  return `/api/auth/oidc/start${tail ? `?${tail}` : ''}`
}

/** Off to the provider at once, in place of the sign-in page (set to send people straight
 * there). */
export function goToOidc(after: string): void {
  window.location.replace(oidcStart({ after }))
}

const oidcSettings = ['auth', 'oidc', 'settings'] as const

/** The OpenID provider as set up here (admins). */
export function useOidcSettings() {
  return useQuery({ queryKey: oidcSettings, queryFn: () => unwrap(api.GET('/api/auth/oidc/settings')) })
}

export function useSetOidcSettings() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (body: Schemas['OidcSettingsIn']) => unwrap(api.PUT('/api/auth/oidc/settings', { body })),
    onSuccess: (data) => {
      qc.setQueryData(oidcSettings, data)
      void qc.invalidateQueries({ queryKey: ['auth', 'oidc'], exact: true })
      void qc.invalidateQueries({ queryKey: identities })
    },
  })
}

// --- API tokens: for a person's own scripts and tools (humpback.api_tokens) -----------------

const apiTokens = ['auth', 'api-tokens'] as const

export type ApiTokenIn = Schemas['ApiTokenIn']

/** The person's API tokens (not the tokens themselves). */
export function useApiTokens() {
  return useQuery({ queryKey: apiTokens, queryFn: () => unwrap(api.GET('/api/api-tokens')) })
}

/** A new one: the token itself is in the answer, and nowhere after. */
export function useAddApiToken() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (body: ApiTokenIn) => unwrap(api.POST('/api/api-tokens', { body })),
    onSuccess: () => qc.invalidateQueries({ queryKey: apiTokens }),
  })
}

export function useRemoveApiToken() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (id: number) => unwrap(api.DELETE('/api/api-tokens/{token_id}', { params: { path: { token_id: id } } })),
    onSuccess: () => qc.invalidateQueries({ queryKey: apiTokens }),
  })
}
