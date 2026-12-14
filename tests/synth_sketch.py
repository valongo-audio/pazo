"""Shared test sketches: minimal, deliberately non-subtractive sound designs.

Authoring tools start from a silent base, so every test preset must design its own
sound. These sketches avoid the saw-into-lowpass archetype on purpose.
"""

from __future__ import annotations

from typing import Any


POLY_ROLES = ("chords", "pad")


def vital_sketch(role: str | None = None, **overrides: Any) -> dict[str, Any]:
    """Sine-fold oscillator straight to Effects (no filter), wavefold driven by CC 1 / velocity."""
    sketch: dict[str, Any] = {
        "wavetables": {"osc_1": "fold"},
        "params": {
            "osc_1_on": 1.0,
            "osc_1_level": 1.0,
            "osc_1_destination": 3.0,
            "osc_1_wave_frame": 40.0,
            "osc_1_distortion_type": 2.0,
            "osc_1_distortion_amount": 0.5,
            "osc_1_random_phase": 1.0,
            "volume_db": -11.0 if role in POLY_ROLES else -4.0,
        },
        "modulations": [
            {"source": "mod_wheel", "destination": "osc_1_wave_frame", "amount": 0.6},
            {"source": "slide", "destination": "osc_1_distortion_amount", "amount": 0.4},
            {"source": "velocity", "destination": "osc_1_wave_frame", "amount": 0.3},
            {"source": "macro_control_1", "destination": "osc_1_wave_frame", "amount": 0.5},
            {"source": "macro_control_2", "destination": "osc_1_spectral_morph_amount", "amount": 0.4},
            {"source": "macro_control_3", "destination": "osc_1_pan", "amount": 0.3},
            {"source": "macro_control_4", "destination": "osc_1_distortion_amount", "amount": 0.4},
        ],
        "macro_names": ["Fold", "Smear", "Drift", "Warp"],
    }
    for key, val in overrides.items():
        if key == "params" and isinstance(val, dict):
            sketch["params"] = {**sketch["params"], **val}
        else:
            sketch[key] = val
    return sketch


def surge_sketch(role: str | None = None, **overrides: Any) -> dict[str, Any]:
    """Two-operator FM oscillator into a wavefolder, no filter; CC 74 (Macro 3) opens the reverb send."""
    sketch: dict[str, Any] = {
        "params": {
            "osc1_type": "fm2",
            "osc1_param0": 0.35,
            "waveshaper_type": "fold",
            "waveshaper_drive_db": 3.0,
            "a_vca_level": 10.0,
            "volume_db": -4.0 if role in POLY_ROLES else 0.0,
        },
        "modulations": [
            {"source": "mod_wheel", "destination": "osc1_param0", "depth": 0.5},
            {"source": "velocity", "destination": "waveshaper_drive", "depth": 8.0},
            {"source": "macro1", "destination": "osc1_param0", "depth": 0.4},
            {"source": "macro2", "destination": "a_lfo0_magnitude", "depth": 0.5},
            {"source": "macro3", "destination": "send1", "depth": 0.6},
            {"source": "macro4", "destination": "waveshaper_drive", "depth": 12.0},
        ],
        "macro_names": ["Index", "Wobble", "Bloom", "Fold"],
    }
    for key, val in overrides.items():
        if key == "params" and isinstance(val, dict):
            sketch["params"] = {**sketch["params"], **val}
        else:
            sketch[key] = val
    return sketch
