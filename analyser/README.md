# humpback-sonic

Sonic analysis for a music library: what each track *sounds* like, worked out from the audio
and kept in one open SQLite file that any program can read.

It's part of [Humpback](https://github.com/joakimkingstrom/humpback), but works without it. It needs
no server, account, or GPU, only a folder of music.

```sh
uv tool install ./analyser          # or: pip install ./analyser
humpback-sonic analyse /music           # writes /music/.sonic/sonic.db
humpback-sonic --db /music/.sonic/sonic.db similar "/music/Sleep/…/Giza Butler.flac"
humpback-sonic --db /music/.sonic/sonic.db ask "a Hammond organ" --against "an electric guitar" --against "a piano"
```

## What it works out

For every track:

- **What kind of music it is**: scores for 400 styles (Doom Metal, Trip Hop, Celtic…), and
  numbers for comparing tracks ("sounds alike").
- **Moods and character**, each from 0 to 1: aggressive, relaxed, happy, sad, party,
  danceable, acoustic, electronic, and voice (sung, or instrumental).
- **Measurements**: loudness (LUFS) and loudness range, peak, clipping, stereo width, how much
  of the energy is sub-bass and bass, tempo, key, where the sound really starts and ends, how
  long the ending fades, and where the frequencies stop (which gives away a "lossless" file
  made from an MP3).
- **A description of every ten seconds**, in numbers that can be compared with words. That's
  what `ask` uses: any phrase, long after the analysis, without reading the audio again.

The full list, and how it's stored, is in [FORMAT.md](FORMAT.md).

## How it behaves

- **It only reads your music.** Nothing is written into the files or beside them; the results
  go in one file (by default `.sonic/sonic.db` in the music folder; `--db` puts it elsewhere).
- **Results belong to the audio, not the file name.** Rename, move, or retag a file and it's
  recognised again without being analysed again. Two copies of the same audio share one
  record. (A file that isn't FLAC is recognised when it's retagged where it is; renamed and
  retagged at once, it's analysed again.)
- **Run it again whenever you like.** Only new and changed files are analysed. It can be
  stopped at any moment, and carries on from where it was.
- **One track per core** (`--jobs`, half the cores by default), at low priority. Each
  takes about a gigabyte of memory while it's on a long track. So fewer run at once when
  there isn't that much to spare, and if the machine runs out anyway and stops one, the
  rest carry on.
- **Tracks over 30 minutes** are analysed on their first 30.
- **Talk at the start and end** (a spoken introduction, a skit) is listened for at every
  level, in the first and last minute. Tracks analysed before that are topped up after
  anything new: only their edges are read, about a second a track.

### Three levels

How much of each track is heard is yours to choose (`--level`):

| Level | What's heard | What you get | Time |
|---|---|---|---|
| `quick` | The whole track is skimmed; its loudest half-minute goes through the models | Where the sound starts and ends, the loudness, and a first idea of what the track sounds like: the numbers for comparing, styles, and moods. Key, tempo, and the rest from that half-minute alone | About a quarter |
| `good` | The whole track, with every other ten seconds described | Everything, with half the detail along the track | About four fifths |
| `thorough` (the default) | Everything | Everything, every ten seconds | 1 |

Measured on 59 tracks averaging just under four minutes. Against `thorough`, a track's
"sounds alike" numbers at `good` are the same to three decimals. At `quick` they're 0.99
alike (0.93 at worst), with three in five of a track's five nearest neighbours the same:
enough for a first idea. Starts, ends, and fades come out the same as at any level,
and the loudness within a third of a dB. The key is where `quick` is weakest: it came out
the same for two tracks in three.

Numbers from different levels can be compared, so a library can be partly one and partly
another. A track is analysed again when a better level is asked for, never for a lower one.

`--quick-first` does everything at `quick` before anything at the level asked for: the whole
library is usable in a quarter of the time, and improves in the background. As a service the
better level is done 500 tracks at a time, with a look for new music (at `quick`) in between,
so a new album never waits for the second round to finish.

### As a service

`humpback-sonic watch FOLDER` analyses the folder and then looks again every hour (`--every`
minutes) for what's new, saying something only when it found something. A file it couldn't
read is tried again once it changes (`analyse --retry-failed` tries them all again). That's what its container image runs (built from the
repository's root, for a script it shares with Humpback's images):

```sh
docker build -t humpback-sonic -f analyser/Dockerfile .
docker run -d --read-only --tmpfs /tmp \
  -v /mnt/music:/music:ro -v sonic:/sonic -v sonic-models:/models \
  humpback-sonic
```

The results are in `/sonic/sonic.db`, the downloaded models in `/models`;
`HUMPBACK_SONIC_JOBS` sets how many tracks it does at once, `HUMPBACK_SONIC_LEVEL` the level, and
`HUMPBACK_SONIC_QUICK_FIRST=1` the quick level first.

A `settings.json` beside the results file is read at every look, and has the last word
over those; the command line has it over both. So the service can be changed while it
runs, by hand or by another program:
`{"jobs": 4, "level": "thorough", "quick_first": true}`, each one optional.

More music folders go in the same file: `{"folders": ["/music2", "/mnt/vinyl"]}`. Each is
analysed after the folder the command was given, into the same results, and has to be there
as this program sees it. One that's missing or empty is left alone (with a line saying so),
so what was analysed in it is kept; one that's inside another isn't read a second time.

A `first.txt` beside it, if there is one, lists the files to analyse before the rest: a path
a line, as the analyser sees them, the most wanted first (the most played, say). Files not
on the list follow in the folder's order. It's read at every look too.

A `words.json` beside them asks for words to be worked out: `{"dial": {"a name": "heavy
music", ...}}`. Their numbers (the same 512 as the sound's, so the two can be compared) are
kept in the results file's `words` table under the kind `dial`, by those names, and removed
when they're no longer asked for. Humpback asks this way for the words at the two ends of
its dials. (Needs the words model: not with `--no-words`.)

While it runs as a service, a change to any of these files is taken up at once. It
finishes the tracks in hand and looks again, so a new level doesn't wait for a first pass
that can take days. (Humpback writes all three: the choices made on its Sonic page, the
most played tracks, and the words at its dials' ends.)

How long each level takes on your machine: `humpback-sonic benchmark FOLDER` analyses twenty of
the folder's tracks (spread through it) at each level, keeps nothing, and says the seconds a
track and what that comes to for the whole folder. The same is written beside the results as
`benchmark.json`. As a service it does this once, before its first look (a few minutes;
`--no-benchmark` to skip it), and Humpback shows the times where the level is chosen.

Humpback's `compose.yaml` has the analyser as the optional `sonic` service
(`docker compose --profile sonic up -d`).

### How long it takes

About 5 seconds of one core for a four-minute track. On a four-core Apple M2, 32 tracks
averaging 5½ minutes took 85 seconds: about 2.7 seconds a track. Expect a library of 100,000
tracks to take two to three days the first time on such a machine, and longer on a small NAS.

### The models

Downloaded on first use (about 105 MB; `ask` needs another 500 MB) into `~/.cache/humpback-sonic`,
or wherever `--models` or `HUMPBACK_SONIC_MODELS` says, and checked against known digests.

- **Discogs-EffNet** and its classifiers, from the Music Technology Group at Universitat
  Pompeu Fabra ([Essentia models](https://essentia.upf.edu/models.html)), licensed
  **CC BY-NC-SA 4.0**: non-commercial use only.
- **CLAP** ([laion/clap-htsat-unfused](https://huggingface.co/laion/clap-htsat-unfused)), in
  [Xenova's ONNX export](https://huggingface.co/Xenova/clap-htsat-unfused), Apache 2.0.
- **YAMNet** (sound events from Google's AudioSet), for talk at a track's start and end, in
  [Essentia's ONNX conversion](https://essentia.upf.edu/models.html#audio-event-recognition),
  Apache 2.0.
- **PP-OCRv4's text detection** (PaddleOCR), for the words on album covers, as
  [RapidOCR's ONNX export](https://huggingface.co/SWHL/RapidOCR), Apache 2.0.

humpback-sonic's own code is under the GNU Affero General Public License, version 3 or later, like
the rest of Humpback. It doesn't use the Essentia library, PyTorch, or TensorFlow: the models run in ONNX Runtime, and
the spectrograms they need are computed here, checked against the originals.

### How good it is

The measurements are solid: loudness agrees with FFmpeg's EBU R128 meter to
within 0.1 LU. The styles and moods are what the models say, and are usually sensible. The
key and tempo are simple estimates that are sometimes wrong: the tempo by a factor of two,
the key by a related key. Treat the 0-to-1 values as leanings, not facts.

## Using it from Python

```python
from pathlib import Path
from humpback_sonic.analyse import analyse_file
from humpback_sonic.models import Analyser

analysis = analyse_file(Path("track.flac"), Analyser())
analysis.measures["loudness_lufs"], analysis.styles[:3], analysis.vectors["effnet_track"]
```

## Developing

```sh
cd analyser
uv sync
uv run ruff check . && uv run ruff format --check . && uv run mypy && uv run pytest
HUMPBACK_SONIC_TEST_MODELS=1 uv run pytest -m models   # with the real models (downloads them)
```

The tests make their own sounds (tones, clicks, noise), so they need no music and no models.
