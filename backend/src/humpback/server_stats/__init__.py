"""Server stats, for admins: what's playing now, the public links being played, the machine
and Humpback's containers, and the top listeners.

- `machine`: reading what the machine and a container use, from Linux's own numbers.
- `counting`: each process counting what it sends and how fast the database and the media
  service answer, written every minute (`server_samples`, `stream_use`).
- `playing`: what each player is doing (`now_playing`), as it says so.
- `overview`: all of it, for the page.
"""
