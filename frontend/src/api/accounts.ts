import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api, unwrap } from './client'
import { keys } from './hooks'

/**
 * Accounts of Plekstender's own: signing in with a name and a password instead of plex.tv,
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
