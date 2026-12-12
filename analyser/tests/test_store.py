"""The results file keeps every model's numbers for a track, and a file from before it could
is brought up to that where it stands."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import numpy as np

from humpback_sonic import store


def _analysis(model: str, value: float, **kinds: int) -> store.Analysis:
    return store.Analysis(
        audio_id="flac-md5:abc",
        duration_s=200.0,
        sample_rate=44100,
        channels=2,
        codec="flac",
        measures={"loudness_lufs": value},
        vectors={
            kind: (model, np.full((rows, 4), value, dtype=np.float32))
            for kind, rows in (kinds or {"clap": 1}).items()
        },
    )


def test_a_newer_models_numbers_stay_beside_the_older(tmp_path: Path) -> None:
    s = store.Store(tmp_path / "sonic.db")
    s.save(_analysis("clap-1", 0.25, clap=1, clap_windows=3))
    s.save(_analysis("clap-2", 0.5))
    s.commit()
    assert s.models() == {"clap": {"clap-1": 1, "clap-2": 1}, "clap_windows": {"clap-1": 1}}
    assert float(s.vectors("clap", "clap-1")[1][0][0, 0]) == 0.25
    assert float(s.vectors("clap", "clap-2")[1][0][0, 0]) == 0.5
    # (Measurements are the newest analysis's: there's one set of those.)
    assert s.measures("flac-md5:abc") == {"loudness_lufs": 0.5}
    # The same model again, at a level with fewer kinds: its own numbers are replaced, all
    # of them, and the other model's are left alone.
    s.save(_analysis("clap-1", 0.75))
    s.commit()
    assert s.models() == {"clap": {"clap-1": 1, "clap-2": 1}}
    assert float(s.vectors("clap", "clap-1")[1][0][0, 0]) == 0.75
    assert len(s.vectors("clap")[0]) == 1  # (with no model named: one model's, never both)
    s.close()


def test_a_format_1_file_is_brought_up(tmp_path: Path) -> None:
    path = tmp_path / "sonic.db"
    s = store.Store(path)
    s.save(_analysis("clap-1", 0.25))
    s.commit()
    s.close()
    # As it was laid out before: the model not in the key.
    db = sqlite3.connect(path)
    db.executescript(
        """
        ALTER TABLE vectors RENAME TO was;
        CREATE TABLE vectors (audio_id TEXT NOT NULL, kind TEXT NOT NULL, model TEXT NOT NULL,
            dims INTEGER NOT NULL, rows INTEGER NOT NULL, data BLOB NOT NULL,
            PRIMARY KEY (audio_id, kind)) WITHOUT ROWID;
        INSERT INTO vectors SELECT * FROM was;
        DROP TABLE was;
        UPDATE meta SET value = '1' WHERE key = 'format';
        """
    )
    db.close()

    s = store.Store(path)
    assert s.db.execute("SELECT value FROM meta WHERE key = 'format'").fetchone() == ("2",)
    assert float(s.vectors("clap", "clap-1")[1][0][0, 0]) == 0.25
    s.save(_analysis("clap-2", 0.5))
    s.commit()
    assert s.models() == {"clap": {"clap-1": 1, "clap-2": 1}}
    s.close()
