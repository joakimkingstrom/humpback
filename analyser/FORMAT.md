# The results file

One SQLite database (format **2**). Read it with anything that reads SQLite; humpback-sonic only
ever adds to this layout within a format number, so a reader can ignore tables, measures, and
vector kinds it doesn't know.

```sql
-- Every track's loudness, by file
SELECT f.path, m.value FROM files f JOIN measures m USING (audio_id) WHERE m.name = 'loudness_lufs';
-- The calmest tracks
SELECT f.path FROM files f JOIN measures m USING (audio_id) WHERE m.name = 'relaxed' ORDER BY m.value DESC LIMIT 20;
-- What's known about a MusicBrainz recording
SELECT name, value, text FROM measures JOIN tracks USING (audio_id) WHERE recording_mbid = '…';
```

## Tables

### `meta`
`key`, `value`. `format` is this layout's number; `made_by` is `humpback-sonic`. `revision` goes
up when results already in the file change without the track being analysed again (a style's
name corrected, a measure dropped, or new measures added to tracks analysed before): if you keep
a copy of the results, read them again when it changes. `tidied` says which of those corrections
have been made.

### `tracks`: one row per piece of audio

| Column | |
|---|---|
| `audio_id` | The audio's identity (below). The key everything else hangs on. |
| `duration_s`, `sample_rate`, `channels`, `codec` | Of the file it was analysed from. |
| `truncated` | 1 when the track is over 30 minutes and only the first 30 were analysed. |
| `recording_mbid`, `track_mbid`, `release_mbid`, `acoustid` | From the file's tags, when it has them. |
| `analysis_version` | Which version of the analysis made these numbers. Numbers from different versions shouldn't be compared; humpback-sonic analyses older ones again. |
| `analysed_at` | UTC, ISO 8601. |
| `level` | How much of the track was heard: `quick` (the whole track skimmed for its start, end, and loudness; its loudest half-minute for the rest), `good` (all of it, CLAP on every other ten seconds) or `thorough` (everything). Numbers from different levels can be compared. A file made before there were levels has no such column: all of it is `thorough`. |

**`audio_id`** doesn't change when a file is renamed, moved, or retagged:

- `flac-md5:<32 hex>`: for FLAC, the MD5 of the decoded audio that the file carries in its own
  header. The same for any FLAC of the same audio, however it's compressed.
- `packets-sha256:<64 hex>`: for everything else (and FLACs whose encoder left the MD5 out),
  the SHA-256 of the compressed audio packets, in order, without the tags or the container.
  (Tags after the audio, as MP3s have them, were once counted in: `same_audio` (`packets_id`,
  `audio_id`) names the record of audio that's known under such an older identity.)

### `files`: where the audio is
`path` (absolute, as humpback-sonic saw it), `size`, `mtime`, `audio_id`. Several files can hold
the same audio. Paths are only a way back to the files: on another machine, match by
`audio_id` or the MusicBrainz IDs instead.

### `measures`: one row per value
`audio_id`, `name`, and either `value` (a number) or `text`.

| Name | |
|---|---|
| `aggressive`, `relaxed`, `happy`, `sad`, `party`, `danceable`, `acoustic`, `electronic` | 0–1, from Essentia's classifiers on Discogs-EffNet. |
| `voice` | 0–1: near 1 is sung, near 0 instrumental. |
| `loudness_lufs` | Integrated loudness (ITU-R BS.1770, gated). |
| `loudness_range_lu` | Loudness range (EBU Tech 3342): small for music squashed flat. |
| `peak_dbfs`, `crest_db` | The peak of the sound brought to 48 kHz, and that peak over RMS. Bringing a 44.1 kHz file to 48 kHz fills in what's between its samples, so this is near its true peak and can be over 0 for a loud master, even a lossless one. |
| `clipped_share` | Share of samples at full scale. |
| `stereo_correlation` | 1 mono, 0 unrelated channels, negative out of phase. |
| `stereo_width` | Side energy over mid plus side: 0 mono, about 0.5 unrelated channels. |
| `sub_bass_share`, `bass_share` | Share of the energy at 20–60 Hz (felt) and 60–250 Hz (heard). |
| `centroid_hz` | The spectrum's centre of mass. |
| `flatness` | 0–1, median spectral flatness at 300 Hz–8 kHz: high for noise and distortion. |
| `cutoff_hz` | The highest frequency still within 65 dB of the 1–4 kHz level. Around 16–20 kHz in a file from a lossy source. |
| `key` (text), `mode` (text: `major`/`minor`), `key_strength` | Krumhansl–Kessler profiles; strength is the fit, up to 1. |
| `tempo_bpm`, `tempo_strength` | From the autocorrelation of onsets, between 40 and 250. May be half or double; absent when nothing repeats in that range. |
| `onsets_per_s` | How busy the music is. |
| `start_s`, `end_s` | Where the sound rises above and last falls below -60 dBFS. |
| `fade_out_s` | From the last moment at the track's usual level to `end_s`: under a second for a cold ending. |
| `talk_start_s` | Talk at the start (a spoken introduction): where the music starts after it. 0 when there's none. |
| `talk_end_s` | Talk at the end (a word to the crowd, a skit): how many seconds before the end it begins. 0 when there's none. |
| `talk_share` | 0–1: how much of what was heard for talk is talk. Near 1 for a skit. |

The talk measures come from YAMNet's sound events for each half second of the first and last
minute (all of a track two minutes long or less), at every level. Talk at an edge is a run of
talk that starts within two seconds of it and lasts until there's music or singing for two
seconds; it takes at least one and a half seconds of talk to count. A track analysed before
these measures were made gets them later, from its edges alone: its other numbers stay as
they are.

A measure that couldn't be worked out (silence, a very short track) is simply absent. At the
`quick` level the measures are of the stretch that was heard, so they're close rather than
exact, and `start_s`, `end_s`, and `fade_out_s` are absent.

### `styles`: the ten likeliest styles
`audio_id`, `style` (Discogs's `Genre---Style`, e.g. `Rock---Doom Metal`), `score` (0–1). One
name isn't Discogs's: the model's `Pop---K-pop` is kept as `Pop---Modern Pop`, since that's what
it hears it in (modern chart pop, in any language).

### `vectors`: numbers for comparing

`audio_id`, `kind`, `model`, `dims`, `rows`, `data`. `data` is `rows × dims` little-endian
16-bit floats, row after row (`numpy.frombuffer(data, '<f2').reshape(rows, dims)`).

| Kind | Dims | Rows | |
|---|---|---|---|
| `effnet_track` | 512 | 1 | For "sounds alike": compare with cosine similarity. |
| `effnet` | 1280 | 1 | What kind of music it is; what the classifiers read. |
| `styles` | 400 | 1 | All 400 style scores, in the order of the model's label file. |
| `clap` | 512 | 1 | CLAP for the whole track (the windows' mean, length 1). |
| `clap_windows` | 512 | one per 10 s | Not at the `quick` level; at `good`, every other row repeats the one before it. CLAP for each ten seconds, each of length 1. Compare with a phrase's text embedding from the same CLAP model (`laion/clap-htsat-unfused`) to ask what's in each part of the track. |

Only compare vectors whose `model` is the same. A track has one row for each kind **and
model** (format 2: the key is `audio_id`, `kind`, `model`): when the analyser moves to a
newer model, the older model's numbers stay beside the new ones, so a reader can go by
either. A format 1 file is brought up to this the first time humpback-sonic opens it for
writing (the table is copied once).

### `words`: what the windows can be asked

`name`, `kind`, `phrase`, `model`, `dims`, `data`: a phrase's text embedding from CLAP's text
half (`dims` little-endian 16-bit floats, length 1), to compare with `clap_windows` of the same
`model`. `kind` is `instrument` for the built-in list ("Hammond organ" → "a Hammond organ"),
worked out by `humpback-sonic watch` after analysing (or `humpback-sonic words`); `--no-words` leaves
them out. A phrase alone says little: compare a window with all the phrases of a kind, and
each with how windows usually score for it.

### `failures`
Files that couldn't be read (`path`, `size`, `mtime`, `error`, `at`), so they aren't tried
again until they change. An `error` of `not audio` is a file with no sound in it at all (a
video cover beside the music): nothing went wrong with it, and it isn't counted as a failure.
