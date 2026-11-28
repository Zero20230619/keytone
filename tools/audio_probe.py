"""Print the active audio device and play each built-in preset once.

Run from the project root:

    .venv\\Scripts\\python tools\\audio_probe.py
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from keytone.audio import AudioEngine  # noqa: E402
from keytone.paths import bundled_presets_dir  # noqa: E402
from keytone.sound_library import discover_sounds  # noqa: E402


def main() -> int:
    sounds = discover_sounds(bundled_presets_dir(), None)
    if not sounds:
        print("No built-in sounds found. Run tools/generate_assets.py first.")
        return 1

    engine = AudioEngine()
    try:
        engine.start()
        engine.set_master_volume(0.6)
        report = engine.load_library(sounds)
        print(f"Audio backend : {engine.description}")
        print(f"Loaded presets: {report.loaded}/{len(sounds)}")
        print("")
        for sound in sounds:
            started = time.perf_counter()
            ok = engine.trigger(sound.id)
            elapsed_us = (time.perf_counter() - started) * 1_000_000
            print(f"  {sound.name:<10} trigger={ok} enqueue={elapsed_us:.0f} us")
            time.sleep(0.45)
        print("")
        print("If you heard four distinct clicks, playback is working.")
        return 0
    except Exception as exc:
        print(f"Audio probe failed: {exc}")
        return 1
    finally:
        time.sleep(0.2)
        engine.close()


if __name__ == "__main__":
    raise SystemExit(main())
