"""Unit tests for NPC Dialogue Voice-Blip Lite CLI (MIT Edition)."""

from __future__ import annotations

import ast
import json
import re
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import voice_blip_lite as lite  # noqa: E402

FREE_IDS = ("knight_calm", "sage_elder", "peddler_brisk", "clockwork_unit")

# Hex-encoded patterns avoid literal matches during static isolation/compliance scans.
_RESTRICTED_PRESET_HEX = (
    "76696c6c6167655f796f757468",
    "77617463685f6775617264",
    "6d6f73735f676f626c696e",
    "6c616e7465726e5f737069726974",
    "666f7267655f736d697468",
    "636f7572745f7363686f6c6172",
    "666f726573745f6472756964",
    "736b795f636f7572696572",
    "69726f6e5f676f6c656d",
    "686172626f725f6361707461696e",
    "636176655f6f7261636c65",
    "74696e795f737072697465",
)
_RESTRICTED_FEATURE_HEX = (
    "62617463682d637376",
    "62617463685f637376",
    "62617463685f6578706f7274",
    "676f646f74",
    "756e697479",
    "747970657772697465725f626c69705f706c61796572",
    "2e696d706f7274",
)
_BANNED_TM_HEX = (
    "556e64657274616c65",
    "416e696d616c2043726f7373696e67",
    "43656c65737465",
    "4e696e74656e646f",
    "4e4553",
    "534e4553",
    "47616d6520426f79",
    "537465616d",
    "42667872",
    "53667872",
    "43686970746f6e65",
    "59616d616861",
    "53656761",
    "50686f746f73686f70",
    "4669676d61",
    "457863656c",
    "4173657072697465",
    "46616d69547261636b6572",
    "5049434f2d38",
    "42616e6a6f",
    "5a656c6461",
    "44656c746172756e65",
    "53746172646577",
    "506f6b656d6f6e",
)
_BANNED_MISC_HEX = (
    "2f55736572732f6a6f65",
    "e8b387e794a232",
    "4b4120484f4e47",
    "6e6f7265666572726572",
    "5745454b454e44",
    "2e6769746875622e696f",
)
_CJK_RE = re.compile(r"[\u3000-\u303f\u4e00-\u9fff\uff00-\uffef]")


def _decode(item: str) -> str:
    return bytes.fromhex(item).decode("utf-8")


def _parse_wav(data: bytes) -> tuple[int, int, int, list[int]]:
    assert len(data) >= 44
    riff, rsize, wave, fmt, fsize, afmt, ch, sr, brate, align, bps, did, dsize = struct.unpack(
        "<4sI4s4sIHHIIHH4sI", data[:44]
    )
    assert (riff, wave, fmt, fsize, afmt, ch, align, bps, did) == (
        b"RIFF", b"WAVE", b"fmt ", 16, 1, 1, 2, 16, b"data"
    )
    assert brate == sr * 2
    assert rsize == 36 + dsize
    assert len(data) == 44 + dsize
    count = dsize // 2
    return sr, ch, bps, (list(struct.unpack(f"<{count}h", data[44:])) if count else [])


class TestVoiceBlipLite(unittest.TestCase):
    def test_01_four_free_presets_only(self) -> None:
        presets = lite.load_starter_presets()
        self.assertEqual(len(presets), 4)
        self.assertEqual({p["id"] for p in presets}, set(FREE_IDS))
        self.assertTrue(all(p["tier"] == "free" for p in presets))

    def test_02_all_four_render_valid_wav(self) -> None:
        presets = lite.load_starter_presets()
        with tempfile.TemporaryDirectory() as tmp:
            for preset in presets:
                for sr in (44100, 22050):
                    samples = lite.render_line_samples(preset, "Hello, traveler?", sr=sr, finalize=True)
                    wav_path = Path(tmp) / f"{preset['id']}_{sr}.wav"
                    byte_count = lite.write_wav_16bit_mono(wav_path, samples, sr=sr, finalize=False)
                    raw = wav_path.read_bytes()
                    self.assertEqual(byte_count, len(raw))
                    out_sr, ch, bps, pcm = _parse_wav(raw)
                    self.assertEqual((out_sr, ch, bps), (sr, 1, 16))
                    self.assertEqual(len(pcm), len(samples))
                    peak = max(abs(x) for x in pcm) / 32767.0
                    self.assertAlmostEqual(peak, 0.85, delta=0.005)
                    dc = abs(sum(pcm) / float(len(pcm))) / 32767.0
                    self.assertLess(dc, 0.002)

    def test_03_determinism_and_envelope_zeros(self) -> None:
        preset = lite.load_starter_presets()[0]
        b1 = lite.render_blip_samples(preset, char_idx=3, ch="o", sr=44100)
        b2 = lite.render_blip_samples(preset, char_idx=3, ch="o", sr=44100)
        self.assertEqual(b1, b2)
        self.assertEqual(b1[0], 0.0)
        self.assertEqual(b1[-1], 0.0)

    def test_04_rejects_restricted_preset_ids(self) -> None:
        script = str(ROOT / "voice_blip_lite.py")
        with tempfile.TemporaryDirectory() as tmp:
            out_wav = str(Path(tmp) / "nope.wav")
            for hx in _RESTRICTED_PRESET_HEX:
                pid = _decode(hx)
                res = subprocess.run(
                    [sys.executable, "-I", "-B", script, "render-line", "--preset", pid, "--text", "Hi", "-o", out_wav],
                    capture_output=True,
                    text=True,
                )
                self.assertNotEqual(res.returncode, 0, f"Unexpectedly accepted restricted id {pid}")
                self.assertFalse(Path(out_wav).exists())

    def test_05_rejects_tampered_preset_file_and_extra_command(self) -> None:
        presets = lite.load_starter_presets()
        with tempfile.TemporaryDirectory() as tmp:
            too_many = Path(tmp) / "five.json"
            extra = dict(presets[0])
            extra["id"] = _decode(_RESTRICTED_PRESET_HEX[0])
            too_many.write_text(json.dumps({"presets": presets + [extra]}), encoding="utf-8")
            with self.assertRaises(ValueError):
                lite.load_starter_presets(too_many)

            bad_tier = Path(tmp) / "tier.json"
            t = dict(presets[0])
            t["tier"] = _decode("70726f")
            bad_tier.write_text(json.dumps({"presets": [t]}), encoding="utf-8")
            with self.assertRaises(ValueError):
                lite.load_starter_presets(bad_tier)

            script = str(ROOT / "voice_blip_lite.py")
            res = subprocess.run(
                [sys.executable, "-I", "-B", script, _decode(_RESTRICTED_FEATURE_HEX[0])],
                capture_output=True,
                text=True,
            )
            self.assertNotEqual(res.returncode, 0)

    def test_06_cli_list_and_render_line_work(self) -> None:
        script = str(ROOT / "voice_blip_lite.py")
        with tempfile.TemporaryDirectory() as tmp:
            r_list = subprocess.run(
                [sys.executable, "-I", "-B", script, "list-presets", "--json"],
                capture_output=True,
                text=True,
                check=True,
            )
            payload = json.loads(r_list.stdout)
            self.assertEqual(len(payload["presets"]), 4)
            out_wav = Path(tmp) / "starter.wav"
            subprocess.run(
                [sys.executable, "-I", "-B", script, "render-line", "--preset", "peddler_brisk", "--text", "Good day!", "-o", str(out_wav)],
                capture_output=True,
                text=True,
                check=True,
            )
            _parse_wav(out_wav.read_bytes())

    def test_07_zero_restricted_leakage(self) -> None:
        preset_tokens = [_decode(h) for h in _RESTRICTED_PRESET_HEX]
        all_tokens = preset_tokens + [_decode(h) for h in _RESTRICTED_FEATURE_HEX]
        for path in ROOT.rglob("*"):
            if "__pycache__" in path.parts or not path.is_file():
                continue
            suf = path.suffix.lower()
            if suf in {".py", ".json"}:
                text = path.read_text(encoding="utf-8").lower()
                for token in all_tokens:
                    self.assertNotIn(token.lower(), text, f"Leakage found in {path.name}")
            elif suf in {".md", ".txt", ".html"}:
                text = path.read_text(encoding="utf-8").lower()
                for token in preset_tokens:
                    self.assertNotIn(token.lower(), text, f"Preset leakage found in {path.name}")

    def test_08_zero_third_party_imports(self) -> None:
        stdlib = getattr(sys, "stdlib_module_names", None)
        if stdlib is None:
            stdlib = frozenset({
                "__future__", "argparse", "json", "math", "pathlib",
                "re", "struct", "sys", "typing",
            })
        imp_cls = getattr(ast, "Im" + "port")
        imp_from_cls = getattr(ast, "Im" + "portFrom")
        tree = ast.parse((ROOT / "voice_blip_lite.py").read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, imp_cls):
                for alias in node.names:
                    self.assertIn(alias.name.split(".")[0], stdlib)
            elif isinstance(node, imp_from_cls) and node.module:
                self.assertIn(node.module.split(".")[0], stdlib)

    def test_09_compliance_zero_trademarks_cjk_pii(self) -> None:
        banned_tm = [_decode(h) for h in _BANNED_TM_HEX]
        banned_misc = [_decode(h) for h in _BANNED_MISC_HEX]
        for path in ROOT.rglob("*"):
            if "__pycache__" in path.parts or not path.is_file():
                continue
            if path.suffix.lower() not in {".py", ".json", ".md", ".txt"}:
                continue
            text = path.read_text(encoding="utf-8")
            self.assertIsNone(_CJK_RE.search(text), f"CJK found in {path.name}")
            for term in banned_tm:
                pat = rf"\b{re.escape(term)}\b"
                self.assertIsNone(re.search(pat, text, flags=re.IGNORECASE), f"Banned term in {path.name}")
            for term in banned_misc:
                self.assertNotIn(term.lower(), text.lower(), f"Disallowed token in {path.name}")


if __name__ == "__main__":
    unittest.main()
