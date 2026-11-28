"""Generate built-in mechanical switch sounds and the application icon.

Run from the project root:

    python tools/generate_assets.py

The generated WAV files are mono, 48 kHz, 16-bit PCM.  They are deterministic
so rebuilding the assets does not produce random diffs.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import soundfile as sf
from PIL import Image, ImageDraw, ImageFont

PROJECT_ROOT = Path(__file__).resolve().parent.parent
ASSETS = PROJECT_ROOT / "assets"
PRESETS = ASSETS / "presets"
SR = 48_000


# --------------------------------------------------------------------- audio
def _t(duration: float) -> np.ndarray:
    return np.arange(int(SR * duration), dtype=np.float64) / SR


def _envelope(t: np.ndarray, attack: float, decay: float) -> np.ndarray:
    return np.exp(-t / decay) * (1.0 - np.exp(-t / max(attack, 1e-6)))


def _bandpass_fft(
    signal: np.ndarray, low: float, high: float, order: float = 4.0
) -> np.ndarray:
    if signal.size == 0:
        return signal
    freqs = np.fft.rfftfreq(signal.size, d=1.0 / SR)
    freqs[0] = 1e-6
    highpass = 1.0 / (1.0 + (low / freqs) ** order)
    lowpass = 1.0 / (1.0 + (freqs / high) ** order)
    spectrum = np.fft.rfft(signal)
    return np.fft.irfft(spectrum * highpass * lowpass, n=signal.size)


def _noise(rng: np.random.Generator, duration: float) -> np.ndarray:
    return rng.standard_normal(int(SR * duration))


def _partials(
    t: np.ndarray,
    specs: list[tuple[float, float, float, float]],
) -> np.ndarray:
    """specs: (frequency, amplitude, decay, phase)."""
    out = np.zeros_like(t)
    for frequency, amplitude, decay, phase in specs:
        out += amplitude * np.sin(2 * np.pi * frequency * t + phase) * np.exp(
            -t / decay
        )
    return out


def _add(buffer: np.ndarray, signal: np.ndarray, start_seconds: float, gain: float = 1.0) -> None:
    start = int(start_seconds * SR)
    end = min(buffer.size, start + signal.size)
    if end > start:
        buffer[start:end] += signal[: end - start] * gain


def _finish(
    signal: np.ndarray,
    *,
    duration: float,
    peak: float = 0.9,
    fade_out: float = 0.01,
    seed: int = 0,
) -> np.ndarray:
    total = int(SR * duration)
    if signal.size < total:
        signal = np.pad(signal, (0, total - signal.size))
    else:
        signal = signal[:total]

    # A tiny, short "room" makes headphones sound less sterile.
    room = np.zeros_like(signal)
    for delay_ms, gain in ((5.3, 0.10), (9.7, 0.06), (14.1, 0.035)):
        delay = int(SR * delay_ms / 1000)
        room[delay:] += signal[:-delay] * gain
    signal = signal + room

    fade = min(int(SR * fade_out), signal.size)
    if fade > 1:
        signal[-fade:] *= np.linspace(1.0, 0.0, fade)
    # 1 ms fade-in prevents a DC click on some drivers.
    attack = min(int(SR * 0.001), signal.size)
    if attack > 1:
        signal[:attack] *= np.linspace(0.0, 1.0, attack)

    maximum = float(np.max(np.abs(signal)))
    if maximum > 0:
        signal *= peak / maximum
    return np.asarray(signal, dtype=np.float32)


def blue_switch() -> np.ndarray:
    rng = np.random.default_rng(11)
    duration = 0.22
    total = int(SR * duration)
    out = np.zeros(total)
    t_click = _t(0.055)

    click = _noise(rng, 0.055) * _envelope(t_click, 0.00025, 0.0075)
    click = _bandpass_fft(click, 1800, 9000)
    _add(out, click, 0.0, 0.85)

    tick = _partials(
        _t(0.05),
        [
            (3150, 0.44, 0.011, 0.3),
            (4380, 0.26, 0.0075, 1.7),
            (2200, 0.18, 0.018, 2.6),
        ],
    )
    _add(out, tick, 0.0006, 0.7)

    body = _partials(
        _t(0.09),
        [
            (286, 0.32, 0.035, 0.1),
            (615, 0.16, 0.024, 1.4),
            (940, 0.09, 0.017, 2.0),
        ],
    )
    _add(out, body, 0.0, 0.6)

    bottom = _noise(rng, 0.06) * _envelope(_t(0.06), 0.0008, 0.013)
    bottom = _bandpass_fft(bottom, 380, 2300)
    _add(out, bottom, 0.021, 0.32)

    return _finish(out, duration=duration, peak=0.91, seed=1)


def red_switch() -> np.ndarray:
    rng = np.random.default_rng(23)
    duration = 0.28
    total = int(SR * duration)
    out = np.zeros(total)

    thud = _partials(
        _t(0.16),
        [
            (86, 0.62, 0.075, 0.5),
            (132, 0.34, 0.05, 1.9),
            (214, 0.14, 0.03, 3.2),
        ],
    )
    _add(out, thud, 0.0, 0.95)

    noise = _noise(rng, 0.10) * _envelope(_t(0.10), 0.0008, 0.018)
    noise = _bandpass_fft(noise, 180, 2200)
    _add(out, noise, 0.0, 0.34)

    plastic = _partials(
        _t(0.08),
        [
            (740, 0.16, 0.013, 0.2),
            (1120, 0.09, 0.009, 2.1),
        ],
    )
    _add(out, plastic, 0.002, 0.45)

    return _finish(out, duration=duration, peak=0.88, seed=2)


def brown_tactile() -> np.ndarray:
    rng = np.random.default_rng(37)
    duration = 0.24
    total = int(SR * duration)
    out = np.zeros(total)

    body = _partials(
        _t(0.13),
        [
            (148, 0.42, 0.052, 0.8),
            (330, 0.28, 0.036, 1.3),
            (620, 0.15, 0.022, 2.8),
            (1050, 0.08, 0.014, 0.1),
        ],
    )
    _add(out, body, 0.0, 0.8)

    click = _noise(rng, 0.045) * _envelope(_t(0.045), 0.0003, 0.006)
    click = _bandpass_fft(click, 1200, 5200)
    _add(out, click, 0.0, 0.48)

    bump = _noise(rng, 0.08) * _envelope(_t(0.08), 0.001, 0.015)
    bump = _bandpass_fft(bump, 250, 1800)
    _add(out, bump, 0.019, 0.25)

    return _finish(out, duration=duration, peak=0.89, seed=3)


def typewriter() -> np.ndarray:
    rng = np.random.default_rng(51)
    duration = 0.38
    total = int(SR * duration)
    out = np.zeros(total)

    clack = _noise(rng, 0.09) * _envelope(_t(0.09), 0.0002, 0.011)
    clack = _bandpass_fft(clack, 700, 6500)
    _add(out, clack, 0.0, 0.95)

    metal = _partials(
        _t(0.24),
        [
            (1760, 0.22, 0.075, 0.4),
            (2410, 0.17, 0.055, 1.8),
            (3230, 0.10, 0.038, 2.7),
            (207, 0.22, 0.05, 0.9),
        ],
    )
    _add(out, metal, 0.004, 0.65)

    bell = _partials(
        _t(0.28),
        [
            (1860, 0.10, 0.16, 0.3),
            (2790, 0.06, 0.11, 1.1),
            (4090, 0.03, 0.08, 2.2),
        ],
    )
    _add(out, bell, 0.012, 0.42)

    return _finish(out, duration=duration, peak=0.9, fade_out=0.04, seed=4)


# ---------------------------------------------------------------------- icon
def _load_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = [
        Path(r"C:\Windows\Fonts\seguisb.ttf"),
        Path(r"C:\Windows\Fonts\segoeuib.ttf"),
        Path(r"C:\Windows\Fonts\arialbd.ttf"),
        Path(r"C:\Windows\Fonts\calibrib.ttf"),
    ]
    for path in candidates:
        if path.is_file():
            try:
                return ImageFont.truetype(str(path), size)
            except OSError:
                continue
    return ImageFont.load_default()


def make_icon() -> Image.Image:
    scale = 4
    size = 256 * scale
    image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)

    margin = int(10 * scale)
    radius = int(54 * scale)
    draw.rounded_rectangle(
        (margin, margin, size - margin, size - margin),
        radius=radius,
        fill=(17, 24, 39, 255),
    )

    # Soft top highlight.
    draw.rounded_rectangle(
        (margin + 2 * scale, margin + 2 * scale, size - margin - 2 * scale, size // 2),
        radius=int(50 * scale),
        fill=(31, 41, 55, 255),
    )

    cap_left, cap_top = int(46 * scale), int(62 * scale)
    cap_right, cap_bottom = size - cap_left, size - int(58 * scale)
    cap_radius = int(30 * scale)
    draw.rounded_rectangle(
        (cap_left, cap_top + int(8 * scale), cap_right, cap_bottom + int(8 * scale)),
        radius=cap_radius,
        fill=(37, 99, 235, 255),
    )
    draw.rounded_rectangle(
        (cap_left, cap_top, cap_right, cap_bottom),
        radius=cap_radius,
        fill=(249, 250, 251, 255),
    )
    draw.rounded_rectangle(
        (cap_left, cap_bottom - int(25 * scale), cap_right, cap_bottom),
        radius=int(18 * scale),
        fill=(219, 234, 254, 255),
    )
    draw.rounded_rectangle(
        (cap_left, cap_bottom - int(14 * scale), cap_right, cap_bottom),
        radius=int(12 * scale),
        fill=(37, 99, 235, 255),
    )

    font = _load_font(int(105 * scale))
    label = "K"
    bbox = draw.textbbox((0, 0), label, font=font)
    text_w = bbox[2] - bbox[0]
    text_h = bbox[3] - bbox[1]
    draw.text(
        (
            (size - text_w) / 2 - bbox[0],
            (size - text_h) / 2 - bbox[1] - int(8 * scale),
        ),
        label,
        font=font,
        fill=(17, 24, 39, 255),
    )

    return image.resize((256, 256), Image.Resampling.LANCZOS)


def save_icon(image: Image.Image) -> None:
    ASSETS.mkdir(parents=True, exist_ok=True)
    png = ASSETS / "icon.png"
    ico = ASSETS / "icon.ico"
    image.save(png, format="PNG")
    sizes = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]
    image.save(ico, format="ICO", sizes=sizes)
    print(f"wrote {png}")
    print(f"wrote {ico}")


# ---------------------------------------------------------------------- main
def main() -> None:
    PRESETS.mkdir(parents=True, exist_ok=True)
    presets = {
        "blue_switch.wav": blue_switch(),
        "red_switch.wav": red_switch(),
        "brown_tactile.wav": brown_tactile(),
        "typewriter.wav": typewriter(),
    }
    for filename, samples in presets.items():
        path = PRESETS / filename
        sf.write(path, samples, SR, subtype="PCM_16", format="WAV")
        print(f"wrote {path} ({samples.size / SR * 1000:.0f} ms)")

    save_icon(make_icon())


if __name__ == "__main__":
    main()
