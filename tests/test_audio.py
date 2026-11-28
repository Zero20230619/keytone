from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

from keytone.audio import (
    AudioDecodeError,
    AudioEngine,
    decode_audio_file,
    resample_linear,
)


def _write_wav(path: Path, duration: float = 0.2, samplerate: int = 22050) -> Path:
    t = np.arange(int(samplerate * duration)) / samplerate
    data = (0.4 * np.sin(2 * np.pi * 880 * t) * np.exp(-t * 12)).astype(np.float32)
    stereo = np.column_stack([data, data * 0.5])
    sf.write(path, stereo, samplerate, subtype="PCM_16")
    return path


def test_decode_mono_resample_and_normalise(tmp_path: Path) -> None:
    path = _write_wav(tmp_path / "tone.wav")
    data = decode_audio_file(path, target_samplerate=48000)
    assert data.ndim == 1
    assert data.dtype == np.float32
    assert data.flags["C_CONTIGUOUS"]
    assert 0.15 * 48000 <= data.size <= 0.22 * 48000
    assert 0.85 <= float(np.max(np.abs(data))) <= 0.901


def test_leading_silence_is_trimmed(tmp_path: Path) -> None:
    sr = 44100
    silence = np.zeros(int(sr * 0.4), dtype=np.float32)
    t = np.arange(int(sr * 0.08)) / sr
    click = (0.6 * np.sin(2 * np.pi * 1500 * t) * np.exp(-t * 80)).astype(
        np.float32
    )
    path = tmp_path / "delay.wav"
    sf.write(path, np.concatenate([silence, click]), sr, subtype="PCM_16")
    data = decode_audio_file(path, target_samplerate=sr)
    assert data.size < int(sr * 0.18)


def test_silent_and_overlong_are_rejected(tmp_path: Path) -> None:
    silent = tmp_path / "silent.wav"
    sf.write(silent, np.zeros(44100, dtype=np.float32), 44100)
    with pytest.raises(AudioDecodeError):
        decode_audio_file(silent, 44100)

    long_path = _write_wav(tmp_path / "long.wav", duration=1.4)
    with pytest.raises(AudioDecodeError, match="过长"):
        decode_audio_file(long_path, 44100, max_duration=1.0)


def test_resample_length() -> None:
    source = np.linspace(-0.5, 0.5, 1000, dtype=np.float32)
    result = resample_linear(source, 44100, 48000)
    assert result.size == round(1000 * 48000 / 44100)
    assert result.dtype == np.float32


def test_mp3_decode_when_encoder_is_available(tmp_path: Path) -> None:
    path = _write_wav(tmp_path / "tone.wav", duration=0.15, samplerate=44100)
    data, sr = sf.read(path, dtype="float32", always_2d=True)
    mp3_path = tmp_path / "tone.mp3"
    try:
        sf.write(
            mp3_path,
            data,
            sr,
            format="MP3",
            subtype="MPEG_LAYER_III",
        )
    except Exception as exc:  # pragma: no cover - depends on libsndfile build
        pytest.skip(f"MP3 encoder unavailable: {exc}")
    decoded = decode_audio_file(mp3_path, 44100)
    assert decoded.size > 1000
    assert float(np.max(np.abs(decoded))) > 0.5


def test_mixer_callback_produces_audio() -> None:
    engine = AudioEngine()
    engine._sounds["tone"] = np.full(2000, 0.1, dtype=np.float32)
    engine.set_master_volume(1.0)
    assert engine.trigger("tone") is True
    assert engine.trigger("missing") is False

    output = np.zeros((512, 2), dtype=np.float32)
    engine._audio_callback(output, 512, None, None)
    assert np.allclose(output[:, 0], 0.1, atol=1e-5)
    assert np.allclose(output[:, 1], 0.1, atol=1e-5)

    engine.set_master_volume(0.0)
    engine.trigger("tone")
    output.fill(0.0)
    engine._audio_callback(output, 512, None, None)
    assert np.all(output == 0.0)
    engine.close()


def test_trigger_is_fast_and_non_blocking() -> None:
    import time

    engine = AudioEngine()
    engine._sounds["tone"] = np.zeros(1000, dtype=np.float32)
    started = time.perf_counter()
    for _ in range(1000):
        engine.trigger("tone")
    elapsed = time.perf_counter() - started
    assert elapsed < 0.1
    engine.close()
