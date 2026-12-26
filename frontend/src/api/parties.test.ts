import { expect, it } from 'vitest'
import { namesProblem, ranked, turnOf, turnsFrom, winnerLine } from './parties'

it('takes turns only with two names or more, each its own', () => {
  expect(namesProblem(['Sam'])).toBe('Two players or more take turns.')
  expect(namesProblem(['Sam', 'SAM'])).toBe('Each player needs a name of their own.')
  expect(namesProblem(['Sam', 'Alex'])).toBeNull()
  expect(turnsFrom({ on: true, names: [' Sam ', '', 'Alex'] }, 5)).toEqual({ players: ['Sam', 'Alex'], each: 5 })
  expect(turnsFrom({ on: false, names: ['Sam', 'Alex'] }, 5)).toBeNull()
  expect(turnsFrom({ on: true, names: ['Sam', ''] }, 5)).toBeNull()
})

it('ranks the players, level ones sharing a place, and says who won', () => {
  expect(ranked(['Sam', 'Alex', 'Jo'], [100, 300, 100])).toEqual([
    { name: 'Alex', score: 300, place: 1 },
    { name: 'Sam', score: 100, place: 2 },
    { name: 'Jo', score: 100, place: 2 },
  ])
  expect(winnerLine(['Sam', 'Alex', 'Jo'], [100, 300, 100])).toBe('Alex wins')
  expect(winnerLine(['Sam', 'Alex', 'Jo'], [300, 300, 100])).toBe('Level at the top: Sam and Alex')
  expect(winnerLine(['Sam', 'Alex'], [0, 0])).toBe('All level')
  expect([0, 1, 2, 3].map((i) => turnOf(['Sam', 'Alex'], i))).toEqual(['Sam', 'Alex', 'Sam', 'Alex'])
  expect(turnOf(null, 3)).toBeNull()
})
