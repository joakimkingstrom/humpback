import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, expect, it } from 'vitest'
import { TagChips } from './TagChip'

afterEach(cleanup)

const tags = (kind: string, ...names: string[]) => names.map((name, i) => ({ id: kind.charCodeAt(0) * 100 + i, kind, name }))
const show = (list: ReturnType<typeof tags>) =>
  render(
    <MemoryRouter>
      <TagChips tags={list} />
    </MemoryRouter>,
  )
const names = () => screen.getAllByRole('link').map((l) => l.textContent)

it('starts with a few tags, and shows the rest when asked', () => {
  show([
    ...tags('mood', 'Angry', 'Bleak', 'Calm'),
    ...tags('genre', 'Rock', 'Pop', 'Punk', 'Emo', 'Indie'),
    ...tags('country', 'United States'),
  ])
  expect(names()).toEqual(['Rock', 'Pop', 'Punk', 'Emo', 'Angry', 'Bleak'])
  fireEvent.click(screen.getByRole('button', { name: '3 more' }))
  expect(names()).toHaveLength(9)
  fireEvent.click(screen.getByRole('button', { name: 'Fewer' }))
  expect(names()).toHaveLength(6)
})

it('hides nothing when only one or two would be hidden', () => {
  show(tags('genre', 'A', 'B', 'C', 'D', 'E', 'F', 'G', 'H'))
  expect(names()).toHaveLength(8)
  expect(screen.queryByRole('button')).toBeNull()
})

it('says a style with a genre’s name once', () => {
  show([...tags('style', 'Emo Pop', 'Pop Punk'), ...tags('genre', 'Emo-Pop')])
  expect(names()).toEqual(['Emo-Pop', 'Pop Punk'])
  expect(screen.getByRole('link', { name: 'Genre: Emo-Pop' })).toBeInTheDocument()
})
