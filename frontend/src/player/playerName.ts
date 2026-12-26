/** What one of the person's players is, for people, from how the server names it: "Humpback
 * on Sam’s iPhone" (an app that says which device it's on) as it is; "the iPhone app" (one that
 * doesn't); "Firefox on macOS" (the server says "Firefox · macOS"); "the desktop app on macOS";
 * or "another player". */
export function playerName(client: string | null | undefined): string {
  const said = client?.trim()
  if (!said) return 'another player'
  if (said.startsWith('Humpback on ')) return said
  if (said.startsWith('Humpback iOS')) return 'the iPhone app'
  const [app, system] = said.split(' · ')
  const named = app === 'Humpback' ? 'the desktop app' : app
  return system ? `${named} on ${system}` : named
}
