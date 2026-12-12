import { render, screen } from '@testing-library/react'
import { expect, test } from 'vitest'
import { AboutCredit } from './AboutCredit'
import { aboutText } from '../aboutText'

const about = { text: 'From the source.', source: 'Wikipedia', url: 'https://en.wikipedia.org/wiki/Radiohead', licence: 'CC BY-SA 4.0' }

test('a looked-up text names its source, with the page and the licence', () => {
  render(<AboutCredit item={{ summary: null, about }} />)
  expect(screen.getByRole('link', { name: 'Wikipedia' })).toHaveAttribute('href', about.url)
  expect(screen.getByText(/CC BY-SA 4\.0/)).toBeInTheDocument()
  expect(aboutText({ summary: null, about })).toBe('From the source.')
})

test("the library's own text comes first, and has no credit", () => {
  const { container } = render(<AboutCredit item={{ summary: 'Their own words.', about }} />)
  expect(container).toBeEmptyDOMElement()
  expect(aboutText({ summary: 'Their own words.', about })).toBe('Their own words.')
  expect(aboutText({ summary: null })).toBeNull()
})
