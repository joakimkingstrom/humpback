import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import newsprint from '../themes/examples/good/newsprint.json'

const prefs = vi.hoisted(() => ({ theme: 'dark' as string | null, themes: [] as object[] }))
const mutate = vi.hoisted(() => vi.fn())

vi.mock('../api/hooks', () => ({
  useMe: () => ({ data: { preferences: prefs } }),
  useSetPreferences: () => ({ mutate, isPending: false }),
}))

const { OwnThemes } = await import('./OwnThemes')

afterEach(() => {
  cleanup()
  mutate.mockReset()
  prefs.themes = []
  localStorage.clear()
})

const upload = (text: string) => {
  const input = document.querySelector<HTMLInputElement>('input[type=file]')!
  fireEvent.change(input, { target: { files: [new File([text], 'theme.json', { type: 'application/json' })] } })
}
const root = document.documentElement

describe('OwnThemes', () => {
  it('turns down a file that isn’t a theme, saying why, and puts nothing on the page', async () => {
    render(<OwnThemes />)
    upload(JSON.stringify({ ...newsprint, css: 'body { display: none }' }))
    expect(await screen.findByRole('alert')).toHaveTextContent("css isn't part of a theme")
    expect(root.dataset.style).toBeUndefined()
    upload('<script>alert(1)</script>')
    expect(await screen.findByRole('alert')).toHaveTextContent('it should be JSON')
    expect(mutate).not.toHaveBeenCalled()
  })

  it('turns down one with the id of the app’s own', async () => {
    render(<OwnThemes />)
    upload(JSON.stringify({ ...newsprint, id: 'pop' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('one of the app’s own')
  })

  it('shows a good one on the page to try, and goes back on Cancel', async () => {
    render(<OwnThemes />)
    upload(JSON.stringify(newsprint))
    expect(await screen.findByRole('status')).toHaveTextContent('Newsprint')
    expect(root.dataset.style).toBe('newsprint')
    fireEvent.click(screen.getByRole('button', { name: 'Cancel' }))
    expect(root.dataset.style).toBeUndefined()
  })

  it('keeps it on the account, and chooses it, on Keep it', async () => {
    render(<OwnThemes />)
    upload(JSON.stringify(newsprint))
    fireEvent.click(await screen.findByRole('button', { name: 'Keep it' }))
    expect(mutate).toHaveBeenCalledWith({ themes: [newsprint], style: 'newsprint' }, expect.anything())
    act(() => mutate.mock.calls[0][1].onSuccess())
    await waitFor(() => expect(localStorage.getItem('style')).toBe('newsprint'))
    expect(screen.queryByRole('status')).not.toBeInTheDocument()
  })

  it('lists the ones kept, each to download or remove', () => {
    prefs.themes = [newsprint]
    render(<OwnThemes />)
    expect(screen.getByRole('button', { name: 'Download Newsprint' })).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Remove Newsprint' }))
    expect(mutate).toHaveBeenCalledWith({ themes: [] }, expect.anything())
  })
})
