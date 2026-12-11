---
title: Pairing with another server
description: Two Humpback servers that know each other, with no central service in between.
---

Two Humpback servers can be paired: yours and a friend's, say. Pairing is the foundation for [sharing a library](/friends/sharing/) and for [passing metadata on](/friends/metadata/). **By itself it shares nothing.**

There is no central service: the two servers talk to each other and to nobody else.

## Pairing

In **Settings → Common → humpback.network → Sharing** (admins):

1. One admin makes a **pairing link**. It works once, and lasts a week.
2. They send it to the other admin, however they like.
3. The other admin pastes it in on the same page of their server.

The server making the link has to be reachable from the other at its address. The other way round isn't needed for pairing, so a server at home with no address of its own can pair with one that has. Sharing a library, though, needs the server that has the music to be reachable by the people listening.

## What a pairing is

Each server has a key of its own, made the first time it's needed. A pairing is each server knowing the other's key, name and address.

- **Every request between the servers is signed** with the sender's key, for that receiver, with the time and a number used once. Anything else is refused.
- **The link names the key** of the server that made it, so nobody in between can answer in its place.
- **Each pairing has a limit** on requests an hour. A server that reaches it is told when to come back, and leaves yours alone until then, apart from what someone is waiting for, such as a track to play.

The page lists your pairings, with when each was last reached and how quickly it answers.

## Ending a pairing

**End pairing** stops everything at once: nothing that server signs is accepted any more. The other side is told if it can be reached. What it shared with people here leaves their libraries, and the metadata it gave is taken out.

## Changing your server's key

If you ever need a new key, the old one vouches for it, and paired servers follow by themselves. A server that missed two changes in a row can't follow: pair again.

## The open network

Pairing is for servers whose admins know each other. The open network is for the rest: Humpback servers that find each other by themselves, so that what one has looked up the others needn't.

It's **off until you turn it on**, under **The open network** in **Settings → Common → humpback.network → General**, and Get started asks once.

- **Your library is never shared this way.** That's only ever for people you name, at servers you've paired with.
- **Nothing these servers say is believed without being checked.** What they've looked up is kept apart and used by nothing. A few of each server's answers a day are checked against the source; a server has *standing* once fifty have matched over three weeks, and is *stopped* when they keep being wrong. The card shows how each one's answers have checked out.
- **What three of them agree on can be used.** When three servers with standing, on unrelated networks, give the same answer about an album, it's offered to you as a suggestion from "The open network". Under **Metadata → Ingest** the open network has its own column: *never*, *suggest* (to start with) or *fill blanks*; it never replaces what's there and never touches titles. Your own server's lookup takes its place as soon as there is one.
- **The more servers and the longer, the surer.** An agreed answer becomes *established* once five servers on unrelated networks give it and your server has held each of those answers for a month without anything turning up against it. *Fill blanks* puts in only established answers; the rest are suggested. Only servers that looked the thing up themselves count, never copies.
- **A long good record doesn't buy a run of lies.** A server is stopped after five wrong answers in a fortnight, however many were right before. And where servers with standing say different things about an album, nothing is agreed: your server asks the source itself.
- **The network's figures.** While you take part, a card shows the network as your server sees it: how many servers, and about how many different tracks, albums and artists they hold between them. Each server gives the ones it meets its counts and three *sketches*, numbers that let different things be counted across servers and can't be turned back into a list. Only servers that have earned standing with yours are counted (what a server says of itself is only its word, so a crowd of new servers can't swell the figures), and the card says how many are waiting. Nobody counts for everyone, so two servers may show different totals. **Be counted** on that card turns your server's part off.
- **A day's budget.** The card sets how many megabytes a day your server gives these servers (100 to start with). Past it they're asked to try later, until the next day.
- **Doubts travel.** When a server's own check finds an answer wrong, it tells the servers it meets. Yours doesn't take its word for it: it sets that answer aside and checks it itself first.
- **Taking part makes your server's address and name known** to servers nobody you know runs. It needs an https address.
- **Getting in:** a paired server that takes part is found by itself. Otherwise give the address of one server that does.
- **Turning it off keeps the servers yours learnt of**, so turning it on again later doesn't start from nothing. Nothing is asked of them while it's off. To clear them, choose **Forget them**, which shows while it's off.
