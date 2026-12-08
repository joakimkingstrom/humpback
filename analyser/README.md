# plek-sonic

Sonic analysis for a music library: what each track *sounds* like, worked out from the audio
and kept in one open SQLite file that any program can read.

It's part of [Plekstender](https://github.com/joakimkingstrom/plekstender) but doesn't need
it: no server, no account, no GPU. Point it at a folder of music.

```sh
uv tool install ./analyser          # or: pip install ./analyser
plek-sonic analyse /music           # writes /music/.sonic/sonic.db
plek-sonic --db /music/.sonic/sonic.db similar "/music/Sleep/…/Giza Butler.flac"
plek-sonic --db /music/.sonic/sonic.db ask "a Hammond organ" --against "an electric guitar" --against "a piano"
```

## What it works out

For every track:

- **What kind of music it is**: scores for 400 styles (Doom Metal, Trip Hop, Celtic…), and
  numbers for comparing tracks ("sounds alike").
- **Moods and character**, each from 0 to 1: aggressive, relaxed, happy, sad, party,
  danceable, acoustic, electronic, bright, and voice (sung, or instrumental).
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
- **Results belong to the audio, not the file name.** Rename, move or retag a file and it's
  recognised again without being analysed again. Two copies of the same audio share one
  record.
- **Run it again whenever you like.** Only new and changed files are analysed. It can be
  stopped at any moment and carries on from where it was.
- **One track per core** (`--jobs`, half the cores by default), at low priority. Each takes
  about a gigabyte of memory while it's on a long track, so fewer run at once when there
  isn't that much to spare, and should the machine run out anyway and stop one, the rest
  carry on.
- **Tracks over 30 minutes** are analysed on their first 30.

### As a service

`plek-sonic watch FOLDER` analyses the folder and then looks again every hour (`--every`
minutes) for what's new, saying something only when it found something. Files it couldn't
read are tried again about once a day. That's what its container image runs:

```sh
docker run -d --read-only --tmpfs /tmp \
  -v /mnt/music:/music:ro -v sonic:/sonic -v sonic-models:/models \
  ghcr.io/joakimkingstrom/plek-sonic
```

The results are in `/sonic/sonic.db`, the downloaded models in `/models`;
`PLEK_SONIC_JOBS` sets how many tracks it does at once. Plekstender's `compose.yaml` has
it as the optional `sonic` service (`docker compose --profile sonic up -d`).

### How long it takes

About 5 seconds of one core for a four-minute track. On a four-core Apple M2, 32 tracks
averaging 5½ minutes took 85 seconds: about 2.7 seconds a track. Expect a library of 100,000
tracks to take two to three days the first time on such a machine, and longer on a small NAS.

### The models

Downloaded on first use (about 90 MB; `ask` needs another 500 MB) into `~/.cache/plek-sonic`,
or wherever `--models` or `PLEK_SONIC_MODELS` says, and checked against known digests.

- **Discogs-EffNet** and its classifiers, from the Music Technology Group at Universitat
  Pompeu Fabra ([Essentia models](https://essentia.upf.edu/models.html)), licensed
  **CC BY-NC-SA 4.0**: non-commercial use only.
- **CLAP** ([laion/clap-htsat-unfused](https://huggingface.co/laion/clap-htsat-unfused)), in
  [Xenova's ONNX export](https://huggingface.co/Xenova/clap-htsat-unfused), Apache 2.0.

plek-sonic's own code is MIT. It doesn't use the Essentia library, PyTorch or TensorFlow: the
models run in ONNX Runtime, and the spectrograms they need are computed here, checked against
the originals.

### How good it is

Honestly: the measurements are solid (loudness agrees with FFmpeg's EBU R128 meter to within
0.1 LU), the styles and moods are what the models say and are usually sensible, and the key
and tempo are simple estimates that are sometimes wrong (the tempo by a factor of two, the key
by a related key). Treat the 0-to-1 values as leanings, not facts.

## Using it from Python

```python
from pathlib import Path
from plek_sonic.analyse import analyse_file
from plek_sonic.models import Analyser

analysis = analyse_file(Path("track.flac"), Analyser())
analysis.measures["loudness_lufs"], analysis.styles[:3], analysis.vectors["effnet_track"]
```

## Developing

```sh
cd analyser
uv sync
uv run ruff check . && uv run ruff format --check . && uv run mypy && uv run pytest
PLEK_SONIC_TEST_MODELS=1 uv run pytest -m models   # with the real models (downloads them)
```

The tests make their own sounds (tones, clicks, noise), so they need no music and no models.
