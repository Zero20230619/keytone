"""Low-latency, polyphonic audio playback for KeyTone.

All files are decoded and resampled once when the sound library loads.  A
single persistent WASAPI output stream mixes short "voices" in its callback,
so pressing a key never opens a file, starts a thread or creates an audio
device.  That keeps the input-to-sound path short (typically ~20 ms with the
Windows WASAPI shared-mode backend).
"""

from __future__ import annotations

import logging
import math
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable

import numpy as np
import sounddevice as sd
import soundfile as sf

from .sound_library import Sound

log = logging.getLogger(__name__)

TARGET_PEAK = 0.9
MAX_DURATION_SECONDS = 15.0
MAX_PENDING_VOICES = 32
DEFAULT_BLOCKSIZE = 512


class AudioError(RuntimeError):
    """No usable output device or the stream could not be started."""


class AudioDecodeError(ValueError):
    """The selected WAV/MP3 cannot be decoded or is unsuitable."""


@dataclass
class _Voice:
    data: np.ndarray
    gain: float = 1.0
    position: int = 0


@dataclass
class _StreamInfo:
    device_index: int | None
    device_name: str
    hostapi_name: str
    samplerate: int
    blocksize: int
    latency: float | None
    channels: int = 2


@dataclass
class LoadReport:
    loaded: int = 0
    failed: list[tuple[Sound, str]] = field(default_factory=list)


def _to_mono(data: np.ndarray) -> np.ndarray:
    if data.ndim == 1:
        return data.astype(np.float32, copy=False)
    if data.shape[1] == 1:
        return data[:, 0].astype(np.float32, copy=False)
    return data.mean(axis=1, dtype=np.float32)


def resample_linear(data: np.ndarray, source_rate: int, target_rate: int) -> np.ndarray:
    if source_rate <= 0 or target_rate <= 0:
        raise AudioDecodeError("无效的音频采样率")
    if source_rate == target_rate or data.size == 0:
        return data.astype(np.float32, copy=False)

    target_length = max(1, int(round(data.size * target_rate / source_rate)))
    source_positions = np.arange(data.size, dtype=np.float64)
    target_positions = np.linspace(
        0.0, float(data.size - 1), target_length, dtype=np.float64
    )
    result = np.interp(target_positions, source_positions, data)
    return result.astype(np.float32, copy=False)


def _trim_silence(data: np.ndarray, samplerate: int) -> np.ndarray:
    peak = float(np.max(np.abs(data))) if data.size else 0.0
    if peak <= 1e-7:
        return data
    threshold = max(peak * 10 ** (-55 / 20), 1e-6)
    loud = np.flatnonzero(np.abs(data) > threshold)
    if loud.size == 0:
        return data
    pad = int(samplerate * 0.002)
    start = max(0, int(loud[0]) - pad)
    end = min(data.size, int(loud[-1]) + pad + 1)
    return data[start:end]


def _fade_edges(data: np.ndarray, samplerate: int) -> np.ndarray:
    if data.size == 0:
        return data
    fade = min(int(samplerate * 0.0015), data.size // 2)
    if fade > 1:
        ramp = np.linspace(0.0, 1.0, fade, dtype=np.float32)
        data[:fade] *= ramp
        data[-fade:] *= ramp[::-1]
    return data


def decode_audio_file(
    path: Path,
    target_samplerate: int = 48000,
    *,
    max_duration: float = MAX_DURATION_SECONDS,
) -> np.ndarray:
    """Decode WAV/MP3 to normalised mono float32 at ``target_samplerate``."""
    path = Path(path)
    try:
        info = sf.info(str(path))
        if info.frames <= 0:
            raise AudioDecodeError("音频文件为空")
        if info.duration > max_duration:
            raise AudioDecodeError(
                f"音频过长（{info.duration:.1f} 秒），请选择 {max_duration:.0f} 秒以内的敲击音效"
            )
        data, source_rate = sf.read(
            str(path), dtype="float32", always_2d=True, frames=-1
        )
    except AudioDecodeError:
        raise
    except Exception as exc:
        raise AudioDecodeError(f"无法解码音频：{exc}") from exc

    if data.size == 0:
        raise AudioDecodeError("音频文件为空")

    mono = _to_mono(data)
    mono = np.nan_to_num(mono, copy=False, nan=0.0, posinf=0.0, neginf=0.0)
    if source_rate <= 0:
        raise AudioDecodeError("无效的音频采样率")

    mono = resample_linear(mono, int(source_rate), target_samplerate)
    mono = _trim_silence(mono, target_samplerate)
    if mono.size < 16:
        raise AudioDecodeError("音频太短，无法作为按键音效")

    peak = float(np.max(np.abs(mono)))
    if peak <= 1e-7:
        raise AudioDecodeError("音频没有可听见的声音")
    mono = mono * (TARGET_PEAK / peak)
    mono = _fade_edges(mono.astype(np.float32, copy=False), target_samplerate)

    if math.isnan(float(mono[0])):
        raise AudioDecodeError("音频数据无效")
    return np.ascontiguousarray(mono, dtype=np.float32)


class AudioEngine:
    """One output stream plus a small real-time mixer."""

    def __init__(self) -> None:
        self._sounds: dict[str, np.ndarray] = {}
        self._pending: list[_Voice] = []
        self._active: list[_Voice] = []
        self._lock = threading.Lock()
        self._stream: sd.OutputStream | None = None
        self._info: _StreamInfo | None = None
        self._master_volume = 0.72
        self._closed = False
        self._last_status_log = 0.0

    # ---------------------------------------------------------------- stream
    def start(self) -> None:
        if self._stream is not None:
            return

        attempts: list[tuple[int | None, int, int]] = []
        seen: set[tuple[int | None, int, int]] = set()

        wasapi_device = self._wasapi_default_output()
        default_device = self._portaudio_default_output()
        device_candidates = [wasapi_device, default_device]
        if wasapi_device is None and default_device is None:
            device_candidates = [None]

        for device in device_candidates:
            if device is not None and device < 0:
                continue
            rates = self._candidate_rates(device)
            for rate in rates:
                for blocksize in (DEFAULT_BLOCKSIZE, 256):
                    key = (device, rate, blocksize)
                    if key not in seen:
                        seen.add(key)
                        attempts.append(key)

        last_error: Exception | None = None
        for device, samplerate, blocksize in attempts:
            stream = None
            try:
                stream = sd.OutputStream(
                    device=device,
                    samplerate=samplerate,
                    channels=2,
                    dtype="float32",
                    blocksize=blocksize,
                    latency="low",
                    callback=self._audio_callback,
                )
                stream.start()
                time.sleep(0.015)
                if not stream.active:
                    raise AudioError("音频流未能启动")

                info = self._describe_stream(device, samplerate, blocksize, stream)
                self._stream = stream
                self._info = info
                log.info(
                    "Audio stream ready: %s / %s, %d Hz, block %d, latency %.1f ms",
                    info.device_name,
                    info.hostapi_name,
                    info.samplerate,
                    info.blocksize,
                    (info.latency or 0.0) * 1000,
                )
                return
            except Exception as exc:
                last_error = exc
                if stream is not None:
                    try:
                        stream.close()
                    except Exception:
                        pass
                log.debug(
                    "Audio attempt failed (device=%s rate=%s block=%s): %s",
                    device,
                    samplerate,
                    blocksize,
                    exc,
                )

        raise AudioError(f"无法打开音频输出设备：{last_error or '未知错误'}")

    def _wasapi_default_output(self) -> int | None:
        try:
            hostapis = sd.query_hostapis()
            for index, api in enumerate(hostapis):
                if "wasapi" in str(api.get("name", "")).lower():
                    device = int(api.get("default_output_device", -1))
                    return device if device >= 0 else None
        except Exception:
            log.debug("Could not query WASAPI devices", exc_info=True)
        return None

    def _portaudio_default_output(self) -> int | None:
        try:
            default = sd.default.device[1]
            if isinstance(default, (list, tuple)):
                default = default[1] if len(default) > 1 else default[0]
            default = int(default)
            return default if default >= 0 else None
        except Exception:
            return None

    def _candidate_rates(self, device: int | None) -> list[int]:
        rates: list[int] = []
        try:
            device_info = sd.query_devices(device, "output")
            default_rate = int(round(float(device_info.get("default_samplerate", 0))))
            if default_rate > 0:
                rates.append(default_rate)
        except Exception:
            pass
        for rate in (48000, 44100):
            if rate not in rates:
                rates.append(rate)
        return [rate for rate in rates if 8000 <= rate <= 192000]

    def _describe_stream(
        self, device: int | None, samplerate: int, blocksize: int, stream: sd.OutputStream
    ) -> _StreamInfo:
        try:
            if device is None:
                device = int(sd.default.device[1])
            device_info = sd.query_devices(device, "output")
            hostapi_name = str(
                sd.query_hostapis(int(device_info["hostapi"])).get("name", "")
            )
            device_name = str(device_info.get("name", "默认输出设备"))
        except Exception:
            device = None
            device_name = "默认输出设备"
            hostapi_name = "PortAudio"
        try:
            latency = float(stream.latency)
        except Exception:
            latency = None
        return _StreamInfo(
            device_index=device,
            device_name=device_name,
            hostapi_name=hostapi_name.replace("Windows ", ""),
            samplerate=samplerate,
            blocksize=blocksize,
            latency=latency,
        )

    @property
    def samplerate(self) -> int:
        return self._info.samplerate if self._info else 48000

    @property
    def description(self) -> str:
        if not self._info:
            return "音频引擎未启动"
        latency = f" · 约 {self._info.latency * 1000:.0f} ms" if self._info.latency else ""
        return (
            f"{self._info.hostapi_name} · {self._info.samplerate / 1000:.1f} kHz"
            f" · 缓冲区 {self._info.blocksize}{latency}"
        )

    @property
    def is_running(self) -> bool:
        try:
            return bool(self._stream and self._stream.active)
        except Exception:
            return False

    # -------------------------------------------------------------- library
    @property
    def sound_ids(self) -> set[str]:
        with self._lock:
            return set(self._sounds)

    def load_library(self, sounds: Iterable[Sound]) -> LoadReport:
        decoded: dict[str, np.ndarray] = {}
        report = LoadReport()
        for sound in sounds:
            try:
                decoded[sound.id] = decode_audio_file(
                    sound.path, self.samplerate, max_duration=MAX_DURATION_SECONDS
                )
                report.loaded += 1
            except Exception as exc:
                log.warning("Could not load sound %s: %s", sound.path, exc)
                report.failed.append((sound, str(exc)))
        with self._lock:
            self._sounds = decoded
        return report

    def load_sound(self, sound: Sound) -> float:
        data = decode_audio_file(
            sound.path, self.samplerate, max_duration=MAX_DURATION_SECONDS
        )
        with self._lock:
            self._sounds[sound.id] = data
        return float(data.size / self.samplerate)

    def set_master_volume(self, volume: float) -> None:
        with self._lock:
            self._master_volume = max(0.0, min(1.0, float(volume)))

    # -------------------------------------------------------------- playback
    def trigger(self, sound_id: str, gain: float = 1.0) -> bool:
        with self._lock:
            data = self._sounds.get(sound_id)
            if data is None:
                return False
            if len(self._pending) >= MAX_PENDING_VOICES:
                del self._pending[0]
            self._pending.append(
                _Voice(data=data, gain=max(0.0, min(1.5, float(gain))))
            )
        return True

    def _audio_callback(self, outdata, frames: int, time_info, status) -> None:
        try:
            with self._lock:
                if self._pending:
                    self._active.extend(self._pending)
                    self._pending.clear()
                master = self._master_volume

            outdata.fill(0.0)
            active = self._active
            if active:
                left = outdata[:, 0]
                right = outdata[:, 1] if outdata.shape[1] > 1 else None
                finished: list[_Voice] = []
                for voice in active:
                    remaining = voice.data.size - voice.position
                    if remaining <= 0:
                        finished.append(voice)
                        continue
                    count = min(frames, remaining)
                    chunk = voice.data[voice.position : voice.position + count]
                    chunk = chunk * (voice.gain * master)
                    left[:count] += chunk
                    if right is not None:
                        right[:count] += chunk
                    voice.position += count
                    if voice.position >= voice.data.size:
                        finished.append(voice)
                if finished:
                    finished_ids = {id(voice) for voice in finished}
                    self._active = [v for v in active if id(v) not in finished_ids]
                np.clip(outdata, -1.0, 1.0, out=outdata)

            if status:
                now = time.monotonic()
                if now - self._last_status_log > 5.0:
                    self._last_status_log = now
                    log.warning("Audio stream status: %s", status)
        except Exception:
            # Never let an exception escape a PortAudio callback.
            log.exception("Audio callback failed")
            try:
                outdata.fill(0.0)
            except Exception:
                pass

    # --------------------------------------------------------------- cleanup
    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        stream = self._stream
        self._stream = None
        if stream is not None:
            try:
                stream.stop()
            except Exception:
                pass
            try:
                stream.close()
            except Exception:
                pass
        with self._lock:
            self._pending.clear()
        self._active.clear()

    def __enter__(self) -> "AudioEngine":
        self.start()
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()
