#!/usr/bin/env python3
"""NPC Dialogue Voice-Blip Lite CLI (MIT Edition).

Pure Python 3.9+ standard-library starter synthesizer for the 4 free CC0 voices.
Zero third-party dependencies, zero generative AI audio.
Code: MIT License. Starter presets and rendered WAV outputs: CC0 1.0.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import struct
import sys
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

PRESET_SCHEMA = "voice_blip_preset_v1"
ALLOWED_WAVES = ("sine", "triangle", "saw", "pulse")
DEFAULT_SAMPLE_RATE = 44100
MIN_SAMPLE_RATE = 8000
MAX_SAMPLE_RATE = 96000
DEFAULT_PEAK_TARGET = 0.85
MAX_STARTER_PRESETS = 4
TWO_PI = 2.0 * math.pi

BASE_DIR = Path(__file__).resolve().parent
DEFAULT_PRESETS_PATH = BASE_DIR / "presets" / "presets_lite.json"

REQUIRED_PRESET_FIELDS = (
    "id",
    "name",
    "tier",
    "wave",
    "base_hz",
    "duty",
    "blip_ms",
    "gap_ms",
    "attack_ms",
    "release_ms",
    "jitter_semi",
    "contour",
    "vib_hz",
    "vib_depth",
    "fm_index",
    "step_semitones",
    "pause_comma_ms",
    "pause_period_ms",
    "seed",
)

FIELD_RANGES: Dict[str, Tuple[float, float]] = {
    "base_hz": (40.0, 4000.0),
    "duty": (0.05, 0.95),
    "blip_ms": (20.0, 180.0),
    "gap_ms": (10.0, 120.0),
    "attack_ms": (1.0, 25.0),
    "release_ms": (2.0, 80.0),
    "jitter_semi": (0.0, 6.0),
    "contour": (-0.6, 0.6),
    "vib_hz": (0.0, 20.0),
    "vib_depth": (0.0, 0.12),
    "fm_index": (0.0, 2.0),
    "step_semitones": (0.0, 4.0),
    "pause_comma_ms": (40.0, 350.0),
    "pause_period_ms": (80.0, 600.0),
    "seed": (0.0, float(0xFFFFFFFF)),
}

_FREE_IDS = frozenset(("knight_calm", "sage_elder", "peddler_brisk", "clockwork_unit"))
_VOWELS = frozenset("aeiouy")


def clamp(val: float, lo: float, hi: float) -> float:
    """Clamp a float into [lo, hi]."""
    if val < lo:
        return lo
    if val > hi:
        return hi
    return val


def js_round(val: float) -> int:
    """Match JavaScript Math.round half-toward-+infinity semantics."""
    return int(math.floor(val + 0.5))


def _imul_u32(a: int, b: int) -> int:
    """Unsigned 32-bit multiply matching (Math.imul(a, b) >>> 0)."""
    return ((a & 0xFFFFFFFF) * (b & 0xFFFFFFFF)) & 0xFFFFFFFF


def hash_u32(seed: int, idx: int) -> int:
    """Deterministic uint32 hash matching the shared JS/Python DSP spec."""
    x = ((seed & 0xFFFFFFFF) ^ _imul_u32(idx, 0x9E3779B1)) & 0xFFFFFFFF
    x = _imul_u32((x ^ (x >> 16)) & 0xFFFFFFFF, 0x85EBCA6B)
    x = _imul_u32((x ^ (x >> 13)) & 0xFFFFFFFF, 0xC2B2AE35)
    return (x ^ (x >> 16)) & 0xFFFFFFFF


def rand_signed(seed: int, idx: int) -> float:
    """Return deterministic float in [-1.0, 1.0)."""
    return (hash_u32(seed, idx) / 2147483648.0) - 1.0


def wave_sample(wave: str, phase: float, duty: float = 0.5) -> float:
    """Evaluate unit-amplitude waveform at normalized phase in [0, 1)."""
    p = phase % 1.0
    if wave == "sine":
        return math.sin(TWO_PI * p)
    if wave == "triangle":
        return (4.0 * p - 1.0) if p < 0.5 else (3.0 - 4.0 * p)
    if wave == "saw":
        return 2.0 * p - 1.0
    if wave == "pulse":
        return 1.0 if p < duty else -1.0
    raise ValueError(f"Unsupported waveform: {wave!r}")


def _is_ascii_alnum(ch: str) -> bool:
    if len(ch) != 1:
        return False
    code = ord(ch)
    return (48 <= code <= 57) or (65 <= code <= 90) or (97 <= code <= 122)


def validate_sample_rate(sr: int) -> int:
    sr_int = int(sr)
    if sr_int < MIN_SAMPLE_RATE or sr_int > MAX_SAMPLE_RATE:
        raise ValueError(
            f"Sample rate must be between {MIN_SAMPLE_RATE} and {MAX_SAMPLE_RATE} Hz, got {sr_int}"
        )
    return sr_int


def validate_starter_preset(raw: dict) -> dict:
    """Validate one free starter preset entry."""
    if not isinstance(raw, dict):
        raise ValueError("Preset entry must be a JSON object")
    missing = [field for field in REQUIRED_PRESET_FIELDS if field not in raw]
    if missing:
        raise ValueError(f"Preset missing required fields: {', '.join(missing)}")

    preset_id = str(raw["id"]).strip()
    if not preset_id or not re.fullmatch(r"[a-z0-9_]+", preset_id):
        raise ValueError(f"Invalid preset id: {preset_id!r}")
    if preset_id not in _FREE_IDS:
        raise ValueError(f"Preset {preset_id!r} is not included in the Lite starter edition")

    tier = str(raw["tier"]).strip().lower()
    if tier != "free":
        raise ValueError(f"Lite edition only permits tier='free', got {tier!r}")

    wave = str(raw["wave"]).strip().lower()
    if wave not in ALLOWED_WAVES:
        raise ValueError(f"Preset {preset_id!r} has invalid wave: {wave!r}")

    out: Dict[str, object] = {
        "schema": PRESET_SCHEMA,
        "id": preset_id,
        "name": str(raw["name"]).strip() or preset_id,
        "tier": "free",
        "wave": wave,
    }
    for key, (lo, hi) in FIELD_RANGES.items():
        val = raw[key]
        if isinstance(val, bool) or not isinstance(val, (int, float)):
            raise ValueError(f"Preset {preset_id!r} field {key!r} must be numeric")
        fval = float(val)
        if not math.isfinite(fval) or fval < lo or fval > hi:
            raise ValueError(f"Preset {preset_id!r} field {key!r}={fval} out of range [{lo}, {hi}]")
        out[key] = (int(val) & 0xFFFFFFFF) if key == "seed" else fval
    return out


def load_starter_presets(path: Optional[Path] = None) -> List[dict]:
    """Load the 4 free starter presets for the Lite edition."""
    target = Path(path) if path is not None else DEFAULT_PRESETS_PATH
    with open(target, "r", encoding="utf-8") as fh:
        payload = json.load(fh)

    if isinstance(payload, dict) and "presets" in payload:
        items = payload["presets"]
    elif isinstance(payload, list):
        items = payload
    else:
        raise ValueError(f"Unrecognized starter preset JSON layout in {target}")

    if not isinstance(items, list) or not items:
        raise ValueError(f"Starter preset list in {target} is empty or invalid")
    if len(items) > MAX_STARTER_PRESETS:
        raise ValueError(f"Lite edition supports at most {MAX_STARTER_PRESETS} starter presets")

    presets: List[dict] = []
    seen = set()
    for item in items:
        p = validate_starter_preset(item)
        pid = str(p["id"])
        if pid in seen:
            raise ValueError(f"Duplicate starter preset id: {pid!r}")
        seen.add(pid)
        presets.append(p)
    return presets


def render_blip_samples(
    preset: dict,
    char_idx: int = 0,
    ch: str = "a",
    sr: int = DEFAULT_SAMPLE_RATE,
    question_lift: bool = False,
    gain: float = 1.0,
) -> List[float]:
    """Render one raw starter voice blip."""
    sr = validate_sample_rate(sr)
    p = validate_starter_preset(preset)

    n = max(16, js_round(sr * float(p["blip_ms"]) / 1000.0))
    r = rand_signed(int(p["seed"]), int(char_idx))
    vowel_lift = 1.0 if ch.lower() in _VOWELS else 0.0
    raw_semi = r * float(p["jitter_semi"]) + vowel_lift + (2.5 if question_lift else 0.0)
    step_semi = float(p["step_semitones"])
    if step_semi > 0.0:
        raw_semi = js_round(raw_semi / step_semi) * step_semi
    f0 = float(p["base_hz"]) * (2.0 ** (raw_semi / 12.0))

    atk_n = max(1, js_round(sr * float(p["attack_ms"]) / 1000.0))
    rel_n = max(1, js_round(sr * float(p["release_ms"]) / 1000.0))
    denom = float(max(1, n - 1))
    nyquist_cap = sr * 0.42
    contour = float(p["contour"])
    vib_hz = float(p["vib_hz"])
    vib_depth = float(p["vib_depth"])
    fm_index = float(p["fm_index"])
    wave = str(p["wave"])
    duty = float(p["duty"])
    gain_f = float(gain)

    phase = 0.0
    out: List[float] = [0.0] * n
    for i in range(n):
        u = i / denom
        t = i / float(sr)
        f_inst = clamp(
            f0 * (1.0 + contour * (u - 0.5)) * (1.0 + vib_depth * math.sin(TWO_PI * vib_hz * t)),
            40.0,
            nyquist_cap,
        )
        phase_mod = (phase + (fm_index * math.sin(TWO_PI * phase * 2.0)) / TWO_PI) % 1.0
        if i == 0 or i == n - 1:
            env = 0.0
        else:
            a_env = (i / float(atk_n)) if i < atk_n else 1.0
            rem = n - 1 - i
            r_env = (rem / float(rel_n)) if rem < rel_n else 1.0
            env = clamp(min(a_env, r_env), 0.0, 1.0)
        out[i] = wave_sample(wave, phase_mod, duty) * env * gain_f
        phase = (phase + f_inst / float(sr)) % 1.0
    return out


def finalize_samples(samples: Sequence[float], target_peak: float = DEFAULT_PEAK_TARGET) -> List[float]:
    """Remove DC offset and normalize peak to target_peak (if peak > 1e-6)."""
    count = len(samples)
    if count == 0:
        return []
    mean = sum(samples) / float(count)
    centered = [float(s) - mean for s in samples]
    peak = max(abs(s) for s in centered)
    if peak > 1e-6:
        scale = float(target_peak) / peak
        return [s * scale for s in centered]
    return centered


def quantize_int16(samples: Sequence[float]) -> List[int]:
    """Quantize float samples to signed 16-bit ints clamped to [-32767, 32767]."""
    out: List[int] = [0] * len(samples)
    for i, s in enumerate(samples):
        q = int(math.floor(float(s) * 32767.0 + 0.5))
        if q < -32767:
            q = -32767
        elif q > 32767:
            q = 32767
        out[i] = q
    return out


def _annotate_line_modifiers(text: str) -> Tuple[Dict[int, bool], Dict[int, float]]:
    q_lifts: Dict[int, bool] = {}
    gains: Dict[int, float] = {}
    for idx, ch in enumerate(text):
        if ch == "?" or ch == "!":
            for j in range(idx - 1, -1, -1):
                prev = text[j]
                if prev == ".":
                    break
                if _is_ascii_alnum(prev):
                    if ch == "?":
                        q_lifts[j] = True
                    else:
                        gains[j] = 1.08
                    break
    return q_lifts, gains


def render_line_samples(
    preset: dict,
    text: str,
    sr: int = DEFAULT_SAMPLE_RATE,
    finalize: bool = True,
) -> List[float]:
    """Render one dialogue line using a starter preset."""
    sr = validate_sample_rate(sr)
    p = validate_starter_preset(preset)
    gap_ms = float(p["gap_ms"])
    pause_comma_ms = float(p["pause_comma_ms"])
    pause_period_ms = float(p["pause_period_ms"])

    q_lifts, gains = _annotate_line_modifiers(text)
    audio: List[float] = []
    for idx, ch in enumerate(text):
        if ch in (" ", "\t", "\r", "\n"):
            audio.extend([0.0] * max(1, js_round(sr * gap_ms / 1000.0)))
        elif ch in (",", ";", ":"):
            audio.extend([0.0] * max(0, js_round(sr * pause_comma_ms / 1000.0)))
        elif ch == ".":
            audio.extend([0.0] * max(0, js_round(sr * pause_period_ms / 1000.0)))
        elif ch == "?":
            audio.extend([0.0] * max(0, js_round(sr * pause_period_ms * 1.1 / 1000.0)))
        elif ch == "!":
            audio.extend([0.0] * max(0, js_round(sr * pause_period_ms * 0.95 / 1000.0)))
        elif _is_ascii_alnum(ch):
            blip = render_blip_samples(
                p,
                char_idx=idx,
                ch=ch,
                sr=sr,
                question_lift=q_lifts.get(idx, False),
                gain=gains.get(idx, 1.0),
            )
            audio.extend(blip)
            audio.extend([0.0] * max(1, js_round(sr * gap_ms * 0.45 / 1000.0)))

    if finalize:
        audio = finalize_samples(audio, target_peak=DEFAULT_PEAK_TARGET)
    return audio


def write_wav_16bit_mono(
    path: Path,
    samples: Sequence[float],
    sr: int = DEFAULT_SAMPLE_RATE,
    finalize: bool = False,
) -> int:
    """Write mono 16-bit signed little-endian PCM WAV file; returns byte count."""
    sr = validate_sample_rate(sr)
    work = finalize_samples(samples, target_peak=DEFAULT_PEAK_TARGET) if finalize else list(samples)
    pcm = quantize_int16(work)
    data_bytes = len(pcm) * 2
    header = struct.pack(
        "<4sI4s4sIHHIIHH4sI",
        b"RIFF",
        36 + data_bytes,
        b"WAVE",
        b"fmt ",
        16,
        1,
        1,
        sr,
        sr * 2,
        2,
        16,
        b"data",
        data_bytes,
    )
    body = struct.pack(f"<{len(pcm)}h", *pcm) if pcm else b""
    out_path = Path(path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, "wb") as fh:
        fh.write(header + body)
    return len(header) + len(body)


def _cmd_list_presets(args: argparse.Namespace) -> int:
    presets = load_starter_presets(Path(args.presets) if args.presets else None)
    if args.json:
        print(json.dumps({"schema": PRESET_SCHEMA, "presets": presets}, indent=2))
    else:
        for p in presets:
            print(
                f"{p['id']:16s} {p['wave']:8s} "
                f"{p['base_hz']:6.1f} Hz  blip={int(p['blip_ms']):3d}ms  {p['name']}"
            )
    return 0


def _cmd_render_line(args: argparse.Namespace) -> int:
    presets = load_starter_presets(Path(args.presets) if args.presets else None)
    preset_map = {str(p["id"]): p for p in presets}
    if args.preset not in preset_map:
        valid = ", ".join(sorted(preset_map.keys()))
        raise ValueError(
            f"Preset {args.preset!r} is unavailable in Lite edition. Available starter presets: {valid}"
        )
    samples = render_line_samples(preset_map[args.preset], args.text, sr=args.sr, finalize=True)
    byte_count = write_wav_16bit_mono(Path(args.out), samples, sr=args.sr, finalize=False)
    dur_ms = round(len(samples) * 1000.0 / float(args.sr), 2)
    print(f"Wrote {args.out} ({byte_count} bytes, {dur_ms} ms, {args.sr} Hz mono 16-bit PCM)")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="NPC Dialogue Voice-Blip Lite CLI (4 starter voices, MIT)"
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_list = sub.add_parser("list-presets", help="List the 4 free starter voice presets")
    p_list.add_argument("--presets", help="Optional path to starter presets JSON")
    p_list.add_argument("--json", action="store_true", help="Emit JSON output")
    p_list.set_defaults(func=_cmd_list_presets)

    p_line = sub.add_parser("render-line", help="Render one dialogue line to mono 16-bit PCM WAV")
    p_line.add_argument("--preset", required=True, help="Starter preset id")
    p_line.add_argument("--text", required=True, help="Dialogue line text")
    p_line.add_argument("--sr", type=int, default=DEFAULT_SAMPLE_RATE, help="Sample rate (Hz)")
    p_line.add_argument("--presets", help="Optional path to starter presets JSON")
    p_line.add_argument("-o", "--out", required=True, help="Output WAV path")
    p_line.set_defaults(func=_cmd_render_line)

    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except (ValueError, OSError, json.JSONDecodeError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
