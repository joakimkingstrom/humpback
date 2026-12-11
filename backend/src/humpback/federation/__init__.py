"""Servers working together: the foundations (the plan's phase 3).

There's no central service. Two Humpback servers know each other because their admins
paired them, and everything one asks of the other is signed.

- **A key pair each** (`keys`): Ed25519, made the first time it's needed, the private half
  encrypted in the database. The public half is at `/.well-known/humpback`, with the
  server's name. A key is known by its id (the start of its SHA-256).
- **Pairing is an invite link** (`pairing`): an admin makes one and sends it however they
  like; the other server's admin pastes it in, and both keep each other's key. The link
  carries the inviting server's key id, so the first contact can't be answered by someone in
  the middle. It works once, for a week.
- **Every request between servers is signed** (`signing`): HTTP Message Signatures (RFC
  9421) over the method, the path, the query, the body's digest, who it's meant for and, when
  it's on a person's behalf, who; with the time and a nonce used once. Signed in the request
  and not by TLS, so it survives a tunnel or a proxy that ends TLS first.
- **Revoking is instant**: the pairing's row is the only thing a signature is checked
  against. Delete it, and nothing that server signs is believed.
- **A key can be changed**: the new one is announced signed with the old, and published
  with that proof for a server that missed the announcement.
- **A limit per pairing**: requests an hour. Past it the answer is "busy" with when to
  come back, and the asking server leaves this one alone until then (and a little longer),
  but for what a person is waiting for (`pairing.told_to_wait`; the rules are in `rounds`).
- **Grants**: "`name` at that server may do this here", kept per pairing: what sharing a
  library goes by (`serving`, the giving side; `shared`, the receiving side).

Another server never gets an account here. A person is `name@their.server`, and is believed
because their server signed for them.
"""
