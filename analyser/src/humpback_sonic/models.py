"""The models: where they come from, and running them.

All are ONNX files run with ONNX Runtime on the CPU. They're downloaded on first use into a
cache folder and checked against the digests below, so a changed file upstream is refused
rather than silently giving different numbers.

- Discogs-EffNet and its small classifiers: Music Technology Group, Universitat Pompeu Fabra
  (essentia.upf.edu/models), CC BY-NC-SA 4.0.
- CLAP (laion/clap-htsat-unfused), as exported to ONNX by Xenova on Hugging Face: Apache 2.0.
- YAMNet (AudioSet's sound events, for talk at a track's edges), as Essentia converted it:
  Apache 2.0.
- PP-OCRv4's text detection (PaddleOCR, for the words on album covers), as exported to ONNX by
  RapidOCR: Apache 2.0.
"""

from __future__ import annotations

import hashlib
import json
import os
import urllib.request
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import onnx
import onnxruntime as ort

from humpback_sonic import mel
from humpback_sonic.mel import Floats
from humpback_sonic.store import MODERN_POP

_ESSENTIA = "https://essentia.upf.edu/models"
_CLAP = "https://huggingface.co/Xenova/clap-htsat-unfused/resolve/main"

EFFNET = "discogs-effnet-bsdynamic-1"
EFFNET_TRACK = "discogs_track_embeddings-effnet-bs64-1"
CLAP = "clap-htsat-unfused-q8"
YAMNET = "audioset-yamnet-1"


@dataclass(frozen=True)
class File:
    name: str
    url: str
    sha256: str


def _head(name: str, sha256: str) -> File:
    file = f"{name}-discogs-effnet-1.onnx"
    return File(file, f"{_ESSENTIA}/classification-heads/{name}/{file}", sha256)


ANALYSIS_FILES = (
    File(
        f"{EFFNET}.onnx",
        f"{_ESSENTIA}/feature-extractors/discogs-effnet/{EFFNET}.onnx",
        "a280825b334797cf677939db8cd5762c0392aedd0ca6415dbc1cd083f045e43c",
    ),
    File(
        f"{EFFNET_TRACK}.onnx",
        f"{_ESSENTIA}/feature-extractors/discogs-effnet/{EFFNET_TRACK}.onnx",
        "121cec42cf2f2973d9eb86aa1e65a88c5e18087d8faf1a96ddde577fb0a53fa0",
    ),
    File(
        "genre_discogs400-discogs-effnet-1.json",
        f"{_ESSENTIA}/classification-heads/genre_discogs400/genre_discogs400-discogs-effnet-1.json",
        "2d367319d9b782ffa10f69abf0e805b3ac4e10899025e5bdbaceda3919b243e0",
    ),
    _head("mood_aggressive", "de36550b5d1660791ad732ed6de6ebfdc3e65dcf50b928b2578ddf103dbfb400"),
    _head("mood_relaxed", "8ba6515a1e5943a72b3b475e3a25fc7a2ff04142c3eaa6aa0716fca371efdfff"),
    _head("mood_happy", "0ca322819ef137b4b87e9866bffe7370a630e6f1165184ec106326cef6f81e06"),
    _head("mood_sad", "1a50d11c23181bdfdeabc7d6032a2dad829dfc19c3776d2ee57ef1724cb08805"),
    _head("mood_party", "c50ac2106ec2f209dd04ad48756582df0e3f3512235310d1a4a3fcc453745f04"),
    _head("mood_acoustic", "56b02abf772b9c1cf528e4d6521d6e09515cedccce47895ee5de8de33fbdf848"),
    _head("mood_electronic", "4cc09140d5b078cf39e55975a23cba813e6bd4014092b78e8c415fa32a382149"),
    _head("danceability", "9ce9b8c44f1dd5df5ffc124e5d41d67acf254232c1b90c7e057e079ab7cead73"),
    _head("voice_instrumental", "20155e4c439714b0c45c08644b73c8e12d9dccb173bd4ab9934bf1e5aee837ca"),
    File(
        f"{YAMNET}.onnx",
        f"{_ESSENTIA}/audio-event-recognition/yamnet/{YAMNET}.onnx",
        "9bc15ac91426e431527196ee6663de78dffcc7db53ac002d5afbda61429b456f",
    ),
    File(
        f"{YAMNET}.json",
        f"{_ESSENTIA}/audio-event-recognition/yamnet/{YAMNET}.json",
        "0c0499e4cedf01ba3012a1d0649e8fb9498106fb12fa74f0ea824d06f5e64f07",
    ),
    # The 8-bit version: twice as fast as the full one, and its numbers agree to 0.998.
    File(
        "clap-audio-q8.onnx",
        f"{_CLAP}/onnx/audio_model_quantized.onnx",
        "3fcff2c8824e7bcb83a983f2a49edab3b60cbcf4872ac70efee517355173bd1f",
    ),
)
# Only for asking in words (`humpback-sonic ask`): not needed to analyse.
TEXT_FILES = (
    File(
        "clap-text.onnx",
        f"{_CLAP}/onnx/text_model.onnx",
        "6df7c51f2d78e236a03f2b816e613d538c815639d13644fe7c2124f439da9648",
    ),
    File(
        "clap-tokenizer.json",
        f"{_CLAP}/tokenizer.json",
        "dc239041d98de27ffc3975473a1a23e3db4c937b23c138c38bbc66588bd247e5",
    ),
)

# Only for the words on album covers (humpback_sonic.covers).
WRITING_FILE = File(
    "pp-ocrv4-det.onnx",
    "https://huggingface.co/SWHL/RapidOCR/resolve/1cfba2e90fc938db55889873735088de210cc173"
    "/PP-OCRv4/ch_PP-OCRv4_det_infer.onnx",
    "d2a7720d45a54257208b1e13e36a8479894cb74155a5efe29462512d42f49da9",
)

# The classifiers, as (the value's name, the file's stem, which of its two outputs is meant).
HEADS = (
    ("aggressive", "mood_aggressive", 0),
    ("relaxed", "mood_relaxed", 1),
    ("happy", "mood_happy", 0),
    ("sad", "mood_sad", 1),
    ("party", "mood_party", 1),
    ("acoustic", "mood_acoustic", 0),
    ("electronic", "mood_electronic", 0),
    ("danceable", "danceability", 0),
    ("voice", "voice_instrumental", 1),
)
# (Essentia's timbre classifier, "bright", was tried and dropped: across 100,000 tracks nine in
# ten scored between 0.44 and 0.53, and it told albums apart more than sounds.)

PATCH = 128  # EffNet looks at 128 frames at a time: about two seconds


def models_dir(given: Path | None = None) -> Path:
    if given:
        return given
    if env := os.environ.get("HUMPBACK_SONIC_MODELS"):
        return Path(env)
    cache = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
    return cache / "humpback-sonic" / "models"


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(1 << 20):
            digest.update(chunk)
    return digest.hexdigest()


def fetch(files: tuple[File, ...], folder: Path, *, say: bool = True) -> None:
    """Download what's missing, and refuse anything that isn't the file we expect."""
    folder.mkdir(parents=True, exist_ok=True)
    for file in files:
        target = folder / file.name
        if target.exists():
            continue
        if say:
            print(f"Downloading {file.name}…", flush=True)
        partial = target.with_suffix(target.suffix + ".part")
        request = urllib.request.Request(file.url, headers={"User-Agent": "humpback-sonic"})  # noqa: S310
        with urllib.request.urlopen(request, timeout=60) as response, partial.open("wb") as out:  # noqa: S310
            while chunk := response.read(1 << 20):
                out.write(chunk)
        if (found := _sha256(partial)) != file.sha256:
            partial.unlink()
            raise RuntimeError(f"{file.name}: not the expected file (sha256 {found})")
        partial.rename(target)


# Nothing about what's analysed leaves the machine: ONNX Runtime's own usage reports are off.
ort.disable_telemetry_events()


def _session(path: Path, threads: int, *, any_count: bool = False) -> ort.InferenceSession:
    """`any_count`: the model was saved for exactly so many patches at a time; open it to
    take any number. (Each patch goes through on its own, so the answers are the same.)"""
    options = ort.SessionOptions()
    options.intra_op_num_threads = threads
    options.inter_op_num_threads = 1
    options.log_severity_level = 3
    model: str | bytes = str(path)
    if any_count:
        graph = onnx.load(str(path))
        for value in [*graph.graph.input, *graph.graph.output]:
            value.type.tensor_type.shape.dim[0].dim_param = "patches"
        del graph.graph.value_info[:]
        model = graph.SerializeToString()
    return ort.InferenceSession(model, options, providers=["CPUExecutionProvider"])


@dataclass
class EffnetResult:
    embedding: Floats  # 1280: what kind of music it is
    track_embedding: Floats  # 512: trained to tell tracks apart, for "sounds alike"
    styles: Floats  # 400 scores, in the order of Analyser.style_names
    values: dict[str, float]  # the classifiers: 0–1 each


def clap_starts(samples: int) -> list[int]:
    """Where each ten-second window of a track this long (at 48 kHz) starts."""
    size = mel.CLAP_WINDOW
    starts = list(range(0, max(1, samples - size + 1), size))
    if samples - (starts[-1] + size) >= size // 2:
        starts.append(starts[-1] + size)
    return starts


class Analyser:
    """The models, loaded once (about a second), then run on track after track."""

    def __init__(self, folder: Path | None = None, *, threads: int = 1, download: bool = True):
        self.folder = models_dir(folder)
        if download:
            fetch(ANALYSIS_FILES, self.folder)
        self._effnet = _session(self.folder / f"{EFFNET}.onnx", threads)
        self._track = _session(self.folder / f"{EFFNET_TRACK}.onnx", threads, any_count=True)
        self._heads = [
            (name, _session(self.folder / f"{stem}-discogs-effnet-1.onnx", threads), column)
            for name, stem, column in HEADS
        ]
        self._clap = _session(self.folder / "clap-audio-q8.onnx", threads)
        labels = json.loads((self.folder / "genre_discogs400-discogs-effnet-1.json").read_text())
        renamed = dict([MODERN_POP[::-1]])
        self.style_names: list[str] = [renamed.get(name, name) for name in labels["classes"]]
        self._yamnet = _session(self.folder / f"{YAMNET}.onnx", threads)
        events = json.loads((self.folder / f"{YAMNET}.json").read_text())["classes"]
        self.event_index: dict[str, int] = {name: i for i, name in enumerate(events)}

    def effnet(self, frames: Floats) -> EffnetResult:
        """From the log-mel spectrogram (mel.effnet_mel): the two-second patches, one after
        another, through both networks and the classifiers, averaged over the track."""
        count = len(frames) // PATCH
        if count == 0:  # under two seconds: repeat what there is
            frames = np.tile(frames, (int(np.ceil(PATCH / max(1, len(frames)))), 1))
            count = 1
        patches = frames[: count * PATCH].reshape(count, PATCH, mel.EFFNET_BANDS)
        if count >= 16:
            # Every other patch: half the work, and the track's averages hardly move (they
            # agree with all patches to 0.999).
            patches = patches[::2]
            count = len(patches)
        styles, embeddings, tracks = [], [], []
        for start in range(0, count, 64):
            batch = patches[start : start + 64]
            # (Sixteen at a time: a quarter of the memory of all 64 at once, for a twentieth
            # more time.)
            for few in range(0, len(batch), 16):
                activations, embedding = self._effnet.run(
                    None, {"melspectrogram": batch[few : few + 16]}
                )
                styles.append(activations)
                embeddings.append(embedding)
            tracks.append(self._track.run(None, {"melspectrogram": batch})[0])
        every = np.concatenate(embeddings)
        values = {}
        for name, session, column in self._heads:
            scores = session.run(None, {session.get_inputs()[0].name: every})[0]
            values[name] = float(scores[:, column].mean())
        return EffnetResult(
            embedding=every.mean(axis=0),
            track_embedding=np.concatenate(tracks).mean(axis=0),
            styles=np.concatenate(styles).mean(axis=0),
            values=values,
        )

    def clap(self, mono48: Floats, every: int = 1) -> Floats:
        """CLAP's numbers for every ten seconds of the track: (windows, 512), each of length
        one. An ending of five seconds or more counts as a window of its own. With `every`
        2, only every other ten seconds is heard (the first, the third…): half the work."""
        size = mel.CLAP_WINDOW
        starts = clap_starts(len(mono48))[::every]
        out = []
        for i in range(0, len(starts), 8):
            features = np.stack([mel.clap_mel(mono48[s : s + size]) for s in starts[i : i + 8]])
            out.append(self._clap.run(None, {"input_features": features[:, None]})[0])
        windows = np.concatenate(out)
        unit: Floats = (windows / np.linalg.norm(windows, axis=1, keepdims=True)).astype(np.float32)
        return unit

    def events(self, mono16: Floats) -> Floats:
        """YAMNet's sound events (AudioSet's 521, by `event_index`) for every 0.96 s of 16 kHz
        sound, 0.48 s apart: (patches, 521), each 0–1. Under a second: none."""
        patches = mel.yamnet_patches(mono16)
        if not len(patches):
            return np.zeros((0, len(self.event_index)), np.float32)
        out = [
            self._yamnet.run(["activations:0"], {"melspectrogram:0": patches[i : i + 64]})[0]
            for i in range(0, len(patches), 64)
        ]
        found: Floats = np.concatenate(out).astype(np.float32)
        return found


class Words:
    """CLAP's text half: turns a phrase into the same 512 numbers as the sound, so a track's
    windows can be asked "is this a Hammond organ?" long after they were analysed."""

    def __init__(self, folder: Path | None = None, *, download: bool = True):
        from tokenizers import Tokenizer

        self.folder = models_dir(folder)
        if download:
            fetch(TEXT_FILES, self.folder)
        self._tokenizer = Tokenizer.from_file(str(self.folder / "clap-tokenizer.json"))
        self._tokenizer.no_padding()
        self._session = _session(self.folder / "clap-text.onnx", 1)

    def embed(self, phrases: list[str]) -> Floats:
        out = []
        for phrase in phrases:  # one at a time: the model takes no padding mask
            ids = np.array([self._tokenizer.encode(phrase).ids[:77]], np.int64)
            out.append(self._session.run(None, {"input_ids": ids})[0][0])
        vectors = np.stack(out)
        unit: Floats = (vectors / np.linalg.norm(vectors, axis=1, keepdims=True)).astype(np.float32)
        return unit


class Writing:
    """Finds writing in pictures: how likely each pixel is to be the middle of some."""

    # What it was trained with (ImageNet's), blue first.
    MIDDLE = np.array([0.485, 0.456, 0.406], np.float32)
    SPREAD = np.array([0.229, 0.224, 0.225], np.float32)

    def __init__(self, folder: Path | None = None, *, threads: int = 1):
        where = models_dir(folder)
        fetch((WRITING_FILE,), where)
        self._net = _session(where / WRITING_FILE.name, threads)
        self._input = self._net.get_inputs()[0].name

    def find(self, pixels: Floats) -> Floats:
        """`pixels`: (height, width, 3), red first, 0 to 255; sides that are multiples of 32."""
        x = (pixels[:, :, ::-1] / 255 - self.MIDDLE) / self.SPREAD
        out = self._net.run(None, {self._input: x.astype(np.float32).transpose(2, 0, 1)[None]})[0]
        likely: Floats = np.asarray(out, np.float32)[0, 0]
        return likely
