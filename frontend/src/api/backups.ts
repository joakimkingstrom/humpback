import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api, unwrap, type Schemas } from './client'

export type Backup = Schemas['BackupOut']

const LIST = ['admin', 'backups']

/** One that's changing by itself: it's waiting, being made, or being deleted. */
export const underWay = (b: Backup) => b.status === 'queued' || b.status === 'running' || b.status === 'deleting'

/** The server's backups, the latest first (asked again while one is under way). */
export function useBackups() {
  return useQuery({
    queryKey: LIST,
    queryFn: () => unwrap(api.GET('/api/admin/backups')),
    refetchInterval: (query) => (query.state.data?.backups.some(underWay) ? 2000 : false),
  })
}

/** About how large one gets. */
export function useBackupSizes() {
  return useQuery({
    queryKey: ['admin', 'backup-sizes'],
    queryFn: () => unwrap(api.GET('/api/admin/backups/sizes')),
    staleTime: 60_000,
  })
}

export function useMakeBackup() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (body: Schemas['BackupIn']) => unwrap(api.POST('/api/admin/backups', { body })),
    onSettled: () => qc.invalidateQueries({ queryKey: LIST }),
  })
}

export type BackupSchedule = Schemas['BackupSchedule']

export function useSetBackupSchedule() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (body: BackupSchedule) => unwrap(api.PUT('/api/admin/backups/schedule', { body })),
    onSuccess: (schedule) => qc.setQueryData<Schemas['BackupsOut']>(LIST, (now) => now && { ...now, schedule }),
  })
}

/** Delete one, or stop making it. */
export function useDeleteBackup() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (id: number) => unwrap(api.DELETE('/api/admin/backups/{backup_id}', { params: { path: { backup_id: id } } })),
    onSettled: () => qc.invalidateQueries({ queryKey: LIST }),
  })
}
