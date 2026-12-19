import { beforeEach, expect, it } from 'vitest'
import type { EditorFile } from './api/editor'
import { forgetSaved, noteWritten, rememberSaved, withSaved } from './savedTags'

const file = (file_id: number, known: Record<string, string[]>) => ({ file_id, known }) as unknown as EditorFile

beforeEach(forgetSaved)

it('shows what was saved until the files are read after it’s written', () => {
  const files = [file(11, { label: ['EMI'], genre: ['Rock'] }), file(12, { label: [] })]
  rememberSaved(7, [
    { file_id: 11, field: 'label', value: 'Parlophone' },
    { file_id: 11, field: 'genre', value: ['Rock', 'Art rock'] },
    { file_id: 12, field: 'label', value: null },
  ])
  const shown = withSaved(files, 1000)
  expect(shown[0].known).toEqual({ label: ['Parlophone'], genre: ['Rock', 'Art rock'] })
  expect(shown[1].known).toEqual({ label: [] })
  // Still being written: still shown as saved.
  expect(noteWritten([{ id: 7, status: 'running' }], 2000)).toBe(false)
  expect(withSaved(files, 1500)[0].known.label).toEqual(['Parlophone'])
  // Written at 2000: files read before then don't have it yet; read after, they do.
  expect(noteWritten([{ id: 7, status: 'applied' }], 2000)).toBe(true)
  expect(noteWritten([{ id: 7, status: 'applied' }], 2500)).toBe(false)
  expect(withSaved(files, 1800)[0].known.label).toEqual(['Parlophone'])
  expect(withSaved(files, 2100)).toBe(files)
  expect(withSaved(files, 1800)).toBe(files)
})

it('leaves files that weren’t changed as they are', () => {
  const files = [file(13, { label: ['EMI'] })]
  rememberSaved(8, [{ file_id: 11, field: 'label', value: 'Parlophone' }])
  expect(withSaved(files, 0)[0]).toBe(files[0])
})
