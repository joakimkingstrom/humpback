---
title: Accounts and who can sign in
description: A name and a password, a passkey, or Plex; invite links for everyone after the first.
---

Everyone has an account of their own: their ratings, history, playlists and settings are theirs.

## Ways to sign in

- **A name and a password.** Names are matched without regard to capitals.
- **A passkey** (Face ID, a fingerprint, a security key): add one in **Settings → You → Account**. Signing in with it needs no name typed. A passkey belongs to the address it was made at, so one made at your Tailscale address isn't offered at your own domain. Browsers only allow passkeys over HTTPS.
- **Plex**, for people with a Plex account. Someone who signed in with Plex can set a password too, and then use either.

## Inviting people

Humpback sends no email, so new people come in by a link. An admin makes one in **Settings → Common → Users & access**:

- **An invite link** makes an account for whoever opens it: they choose a name and a password. It's shown once, works once, and lasts a week.
- **A reset link**, made for someone who has an account already, lets them set a new password and signs them out everywhere else. It lasts a day. A forgotten password always goes through an admin.

## People signing in with Plex

For people who sign in with Plex, the same page has who may:

- **Approved servers** (the default): people with access to a Plex server you've approved, such as the friends you share your server with.
- **Allowlist**: only the Plex usernames or emails you list.
- **Open**: any Plex account.

An account made from an invite link works whatever is chosen here.

Each person signing in with Plex sees only what their own Plex account can see. Plex tokens are stored encrypted and are never sent to the browser.

## Connecting Plex to an account

An account with a name and a password can connect a Plex account later: **Settings → Common → Plex → Connect a Plex account**. It keeps its name and password, and its Plex servers are then offered as libraries. A Plex account that already has an account here can't be connected to a second one.

## What people see

Everyone on the instance sees the library made from its music folders. A Plex library is seen by the people whose Plex account has access to it, and a [friend's library](/friends/sharing/) only by the people it was shared with.

## Roles

- **Admins** manage accounts and invite links, music folders, the instance's service keys, pairings with other servers, public links, and the like. The first account is one, and an admin can make someone else one (**Make admin**, in Users & access).
- **A Plex server's owner** can also manage that library's artwork, music files and playlist image looks.

## Other apps

Apps that play from Humpback (Symfonium, Feishin and the like) don't use your password: you make one for each in your settings. See [Other apps](/music/other-apps/).
