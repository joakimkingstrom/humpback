import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { api, unwrap, type Schemas } from './client'
import { formatList } from '../format'

export type Party = Schemas['PartyOut']

/** Taking turns: the players, in order, and how many questions or rounds each. */
export type Turns = { players: string[]; each: number }

export const MOST_PLAYERS = 6

const MEDALS = ['🥇', '🥈', '🥉']

/** A medal for the top three, once they've scored (none while everyone is still at nought). */
export function medal({ place, score }: { place: number; score: number }): string | null {
  return score > 0 ? (MEDALS[place - 1] ?? null) : null
}

/** The players' names, kept in this browser: taking turns on (two names or more), or not. */
export type Players = { on: boolean; names: string[] }
const KEY = 'game-players'

export function useStoredPlayers(): [Players, (next: Players) => void] {
  const [players, setPlayers] = useState<Players>(() => {
    try {
      const stored = JSON.parse(localStorage.getItem(KEY) ?? 'null') as Players | null
      if (stored && Array.isArray(stored.names)) return { on: Boolean(stored.on), names: stored.names.map(String).slice(0, MOST_PLAYERS) }
    } catch {
      // nothing kept, or not readable: start afresh
    }
    return { on: false, names: ['', ''] }
  })
  const change = (next: Players) => {
    setPlayers(next)
    try {
      localStorage.setItem(KEY, JSON.stringify(next))
    } catch {
      // private browsing: just for now
    }
  }
  return [players, change]
}

/** The names as a game takes them: trimmed, the empty ones left out. */
export function playerNames(players: Players): string[] {
  return players.names.map((n) => n.trim()).filter(Boolean)
}

/** Why the names can't be played with (null: they can). */
export function namesProblem(names: string[]): string | null {
  if (names.length < 2) return 'Two players or more take turns.'
  if (new Set(names.map((n) => n.toLocaleLowerCase())).size < names.length) return 'Each player needs a name of their own.'
  return null
}

/** Taking turns, if it's on and the names will do (null: one player). */
export function turnsFrom(players: Players, each: number): Turns | null {
  const names = playerNames(players)
  return players.on && !namesProblem(names) ? { players: names, each } : null
}

/** The players by their score, the most first (a tie keeps their order of play). */
export function ranked(players: string[], scores: number[]): { name: string; score: number; place: number }[] {
  const rows = players.map((name, i) => ({ name, score: scores[i] ?? 0, i }))
  rows.sort((a, b) => b.score - a.score || a.i - b.i)
  return rows.map(({ name, score }) => ({ name, score, place: rows.findIndex((r) => r.score === score) + 1 }))
}

/** Whose turn question or round `i` is (taking turns). */
export function turnOf(players: string[] | null | undefined, i: number): string | null {
  return players?.length ? players[i % players.length] : null
}

/** Your latest games played taking turns. */
export function useParties() {
  return useQuery({
    queryKey: ['parties'],
    queryFn: () => unwrap(api.GET('/api/parties')),
  })
}

/** Who won, in a line: one name, or the ones level at the top. */
export function winnerLine(players: string[], scores: number[]): string {
  const top = ranked(players, scores).filter((r) => r.place === 1)
  if (top.length === 1) return `${top[0].name} wins`
  if (top.length === players.length) return 'All level'
  return `Level at the top: ${formatList(top.map((r) => r.name))}`
}
