# NPC Voice-Blip Lite (MIT / CC0)

[![License: MIT code / CC0 presets](https://img.shields.io/badge/License-MIT_code_%7C_CC0_presets-brightgreen.svg)](LICENSE)
[![Python: 3.9+ stdlib](https://img.shields.io/badge/Python-3.9%2B_zero_deps-blue.svg)](#quick-start)

Zero-dependency Python 3.9+ deterministic dialogue voice-blip synthesizer (16-bit mono PCM WAV, pure math DSP, zero generative AI audio).

<p align="center">
  <strong><a href="https://p054007089.itch.io/npc-dialogue-voice-blip-studio" target="_blank" rel="noopener">Try the Free Browser Studio on itch.io</a></strong>
  &nbsp;&middot;&nbsp;
  <a href="https://hocheung5.gumroad.com/l/npc-dialogue-voice-blip-studio/LAUNCH" target="_blank" rel="noopener">Pro Studio: 16 Voices + Batch CSV + Blip Banks + Godot 4 / Unity Cues ($4.99 w/ Code LAUNCH, Reg. $6.99)</a>
</p>

## Lite vs. Pro

| Capability | Lite (this repo, MIT) | [Pro Studio ($4.99 w/ `LAUNCH`, Reg. $6.99)](https://hocheung5.gumroad.com/l/npc-dialogue-voice-blip-studio/LAUNCH) |
| :--- | :---: | :---: |
| Deterministic pure-math DSP WAV synthesis (44.1 kHz, DC-centered) | Included | Included |
| Starter CC0 character voice presets | `4` voices | **`16` voices** |
| Single-line WAV render CLI | Included | Included |
| **Offline HTML5 WebAudio typewriter studio** | Free 4-voice preview | **Full 16-voice + CSV studio** |
| **Batch Dialogue CSV (`speaker,line`) -> blip bank + line WAVs** | — | **Included** |
| **Godot 4 `.import` stubs / GDScript player + Unity cue JSON** | — | **Included** |

## Quick start

```bash
python3 voice_blip_lite.py list-presets
python3 voice_blip_lite.py render-line --preset knight_calm --text "Safe travels, friend!" --out out/knight.wav
python3 -I -B -W error::ResourceWarning -m unittest discover -s tests -v
```

## Honest scope

All audio is generated mathematically with Python standard library only (zero generative AI audio or art). Lite includes 4 starter voices (`knight_calm`, `sage_elder`, `peddler_brisk`, `clockwork_unit`) and single-line rendering only. Pro Godot 4 and Unity cue exports follow documented formats and are verified by automated unit tests (not live-opened inside an editor binary). AI coding and documentation assistants were used during authoring. MIT licensed (code); CC0 1.0 (presets and rendered audio outputs).
