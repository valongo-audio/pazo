"""Unified synth selector across all installed Pazo-compatible synths.

Ranks Vital, Surge XT, and installed Arturia instruments (both verified authoring
models and read-only catalog-exportable instruments) using:
1. Real environment availability (installed plugins & DAW/OS compatibility).
2. Sound/architecture fit against the user's musical brief (English + Spanish terms).
3. Installed catalog preset quality vs. fresh authoring capability.
4. Diversity against excluded or recently used synths.
5. Explicit ambiguity detection (`needs_user_choice`) so agents ask the user when
   candidates are genuinely close or the brief is underspecified.
"""

from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .arturia_catalog import (
    ArturiaCatalog,
    arturia_preset_root,
    arturia_vst3_bundles,
    read_arturia_catalog,
)
from .external_plugins import default_vst3_dirs
from .paths import (
    get_plugin_checks,
    normalize_platform,
    surge_user_presets_root,
    vital_user_presets_root,
)

# DAW profiles normalized to canonical names.
_DAW_ALIASES: dict[str, str] = {
    "": "standalone",
    "standalone": "standalone",
    "preset": "standalone",
    "bitwig": "bitwig",
    "bitwig studio": "bitwig",
    "reaper": "reaper",
    "morningdaw": "morningdaw",
    "cubase": "cubase",
    "studiopro": "studiopro",
    "studio pro": "studiopro",
    "studio pro 8": "studiopro",
    "fender": "studiopro",
    "live": "live",
    "template": "live",
    "live_template": "live",
    "logic": "live",
    "logic pro": "live",
    "ableton": "live",
    "ableton live": "live",
    "luna": "live",
}

_ARTURIA_SUPPORTED_DAWS = frozenset({"standalone", "live", "bitwig", "reaper"})
_KNOWN_DAWS = frozenset({"standalone", "bitwig", "reaper", "morningdaw", "cubase", "studiopro", "live"})
_CLAP_ONLY_DAWS = frozenset({"bitwig"})
_VST3_ONLY_DAWS = frozenset({"reaper", "morningdaw", "cubase", "studiopro"})
_VALID_STRATEGIES = frozenset({"auto", "author", "catalog", "hero", "supporting"})

# Normalize common role aliases (English + Spanish) to canonical Pazo roles.
_ROLE_ALIASES: dict[str, str] = {
    "bass": "bass",
    "bajo": "bass",
    "sub": "bass",
    "subbass": "bass",
    "chords": "chords",
    "chord": "chords",
    "acordes": "chords",
    "acorde": "chords",
    "keys": "chords",
    "teclas": "chords",
    "keyboard": "chords",
    "piano": "chords",
    "ep": "chords",
    "organ": "chords",
    "organo": "chords",
    "arpeggio": "arpeggio",
    "arp": "arpeggio",
    "arpegio": "arpeggio",
    "sequence": "arpeggio",
    "seq": "arpeggio",
    "pluck": "arpeggio",
    "melody": "melody",
    "melodia": "melody",
    "lead": "melody",
    "solo": "melody",
    "pad": "pad",
    "pads": "pad",
    "strings": "pad",
    "cuerdas": "pad",
    "atmosphere": "pad",
    "texture": "pad",
    "textura": "pad",
    "drone": "pad",
    "brass": "chords",
    "metales": "chords",
    "fx": "fx",
    "sfx": "fx",
    "sweep": "fx",
    "riser": "fx",
    "impact": "fx",
}

# Bilingual musical synonym expansion (normalized ASCII tokens -> canonical English tags).
_TOKEN_SYNONYMS: dict[str, tuple[str, ...]] = {
    # Spanish musical roles & instruments
    "bajo": ("bass",),
    "bajos": ("bass",),
    "subgrave": ("sub", "bass"),
    "acorde": ("chords",),
    "acordes": ("chords",),
    "arpegio": ("arpeggio", "arp"),
    "arpegios": ("arpeggio", "arp"),
    "melodia": ("melody", "lead"),
    "solista": ("lead", "melody"),
    "tecla": ("keys",),
    "teclas": ("keys",),
    "teclado": ("keys",),
    "organo": ("organ",),
    "campana": ("bell", "bells"),
    "campanas": ("bell", "bells"),
    "cuerda": ("strings", "string"),
    "cuerdas": ("strings", "string"),
    "pulsada": ("pluck", "plucked", "string"),
    "pulsadas": ("pluck", "plucked", "string"),
    "arpa": ("harp", "plucked", "string"),
    "coro": ("choir", "vocal"),
    "coros": ("choir", "vocal"),
    "voz": ("vocal", "voice"),
    "voces": ("vocal", "voices"),
    "viento": ("winds", "woodwinds", "brass"),
    "vientos": ("winds", "woodwinds", "brass"),
    "metales": ("brass",),
    "flauta": ("flute", "woodwinds"),
    "maderas": ("woodwinds",),
    "marimba": ("mallets", "marimba"),
    "xilofono": ("mallets",),
    "electrico": ("electric",),
    "acustico": ("acoustic",),
    # Timbre / character adjectives (Spanish -> English)
    "analogico": ("analog",),
    "analogo": ("analog",),
    "calido": ("warm",),
    "calida": ("warm",),
    "oscuro": ("dark",),
    "oscura": ("dark",),
    "brillante": ("bright",),
    "agresivo": ("aggressive", "gritty"),
    "agresiva": ("aggressive", "gritty"),
    "sucio": ("dirty", "gritty"),
    "sucia": ("dirty", "gritty"),
    "suave": ("soft", "warm"),
    "limpio": ("clean",),
    "limpia": ("clean",),
    "evolutivo": ("evolving",),
    "evolutiva": ("evolving",),
    "espectral": ("spectral",),
    "cinematografico": ("cinematic",),
    "cinematico": ("cinematic",),
    "espacial": ("ambient", "cinematic", "evolving"),
    "profundo": ("deep", "sub"),
    "profunda": ("deep", "sub"),
    "acido": ("acid", "303"),
    "acida": ("acid", "303"),
    "cinta": ("tape", "lofi"),
    "cristalino": ("glass", "bell", "bright"),
    "cristalina": ("glass", "bell", "bright"),
    "metalico": ("metallic", "fm"),
    "metalica": ("metallic", "fm"),
    "retro": ("vintage", "80s"),
    "ochentero": ("80s", "vintage", "synthwave"),
    "ochentera": ("80s", "vintage", "synthwave"),
    "moderno": ("modern",),
    "moderna": ("modern",),
    "hibrido": ("hybrid",),
    "hibrida": ("hybrid",),
    "percusivo": ("pluck", "percussive"),
    "percusiva": ("pluck", "percussive"),
    "resonante": ("resonant",),
    "ancho": ("wide", "stereo"),
    "ancha": ("wide", "stereo"),
    "estereo": ("stereo", "wide"),
    "grueso": ("fat", "thick"),
    "gruesa": ("fat", "thick"),
    "redondo": ("round", "warm"),
    "redonda": ("round", "warm"),
    "textura": ("texture", "pad"),
    "texturas": ("texture", "pad"),
    "efecto": ("fx",),
    "efectos": ("fx",),
    "ruido": ("noise",),
    "barrido": ("sweep",),
    "subida": ("riser",),
    "impacto": ("impact",),
    # English shorthand / variants
    "303": ("acid", "303", "squelch"),
    "tb303": ("acid", "303", "squelch"),
    "tb-303": ("acid", "303", "squelch"),
    "rhodes": ("rhodes", "tine", "ep", "electric"),
    "wurlitzer": ("wurli", "reed", "ep", "electric"),
    "wurli": ("wurli", "reed", "ep", "electric"),
    "hammond": ("organ", "drawbar", "rotary"),
    "b3": ("organ", "drawbar", "rotary"),
    "clav": ("clavinet", "funk"),
    "juno": ("juno", "chorus", "bbd", "dco", "80s", "synthwave"),
    "moog": ("moog", "ladder", "mono", "analog", "fat"),
    "minimoog": ("moog", "ladder", "mono", "analog", "fat"),
    "oberheim": ("oberheim", "wide", "stereo", "brass", "80s", "analog"),
    "jupiter": ("jupiter", "lush", "brass", "80s", "stereo", "analog"),
    "prophet": ("prophet", "vintage", "brass", "sync", "analog"),
    "buchla": ("buchla", "westcoast", "wavefold", "lpg", "modular"),
    "west-coast": ("westcoast", "wavefold"),
    "west": ("westcoast",),
    "lo-fi": ("lofi", "tape", "dusty"),
    "lofi": ("lofi", "tape", "dusty"),
    "karplus": ("karplus", "plucked", "string"),
    "karplus-strong": ("karplus", "plucked", "string"),
    "supersaws": ("supersaw", "unison", "trance"),
    "hoovers": ("hoover", "unison"),
    "plucks": ("pluck", "plucked"),
    "pads": ("pad",),
    "leads": ("lead", "melody"),
    "basses": ("bass",),
    "stabs": ("stab", "chords"),
    "formants": ("formant", "vocal"),
    "vowels": ("vowel", "formant", "vocal"),
    "wavetables": ("wavetable",),
    "wavefolding": ("wavefold", "westcoast"),
    "wavefolded": ("wavefold", "westcoast"),
    "bitcrushed": ("bitcrush", "chip", "lofi"),
    "chiptune": ("chip", "lofi", "bitcrush"),
    "dnb": ("reese", "neuro", "bass"),
    "drumandbass": ("reese", "neuro", "bass"),
    "neo-soul": ("neosoul", "soul", "rhodes"),
}

# Mapping from Pazo role to Arturia Types_V2 names that match that role.
_ROLE_TO_ARTURIA_TYPES: dict[str, frozenset[str]] = {
    "bass": frozenset({"bass"}),
    "chords": frozenset({"keys", "electric piano", "piano", "organ", "brass & winds", "pad", "strings"}),
    "arpeggio": frozenset({"sequence", "keys", "lead", "bass"}),
    "melody": frozenset({"lead", "brass & winds", "keys", "vocal", "strings"}),
    "pad": frozenset({"pad", "strings", "vocal", "brass & winds"}),
    "fx": frozenset({"sound effects"}),
}

_STOP_WORDS = frozenset({
    "a", "an", "and", "con", "de", "del", "el", "en", "for", "from", "in", "la", "las", "los",
    "of", "on", "or", "para", "por", "que", "sound", "sonido", "synth", "sinte", "the", "to",
    "un", "una", "unos", "unas", "with", "y",
})

_SIMPLE_SPLIT_RE = re.compile(r"[^a-z0-9]+")

# In-process cache for Arturia catalog reads keyed by (db_path, db_mtime_ns, vst3_dirs).
_ARTURIA_CATALOG_CACHE: dict[tuple[str, int, tuple[str, ...]], ArturiaCatalog] = {}


@dataclass(frozen=True)
class SynthProfile:
    """Acoustic/architectural strengths of a synth."""

    name: str
    family: str  # "vital" | "surge" | "arturia"
    roles: frozenset[str]
    signature_tags: frozenset[str]  # strong specialty match
    secondary_tags: frozenset[str]  # solid capability match
    summary: str
    model_aliases: frozenset[str] = frozenset()  # explicit brand/model names only
    specificity_bonus: float = 0.0  # small tie-breaker for dedicated engines vs. wrappers


_SYNTH_PROFILES: dict[str, SynthProfile] = {
    "Vital": SynthProfile(
        name="Vital",
        family="vital",
        roles=frozenset({"bass", "chords", "arpeggio", "melody", "pad", "fx"}),
        signature_tags=frozenset({
            "wavetable", "spectral", "reese", "neuro", "growl", "formant", "vowel", "talking",
            "supersaw", "hoover", "trance", "unison", "shepard", "shimmer", "additive",
            "drawbar", "dubstep", "edm", "modern", "morph", "vocode", "vocal", "choir",
            "evolving", "riser",
        }),
        secondary_tags=frozenset({
            "sub", "bass", "pad", "lead", "pluck", "arp", "arpeggio", "acid", "diode",
            "ringmod", "noise", "sweep", "impact", "organ", "wide", "stereo", "clean",
            "bright", "dark", "house", "techno", "pop", "ambient", "future",
        }),
        summary="Spectral wavetable synth with 16-voice unison, FM/RM warps, formant filter, and custom additive/wavetable frames.",
        model_aliases=frozenset({"vital"}),
    ),
    "Surge XT": SynthProfile(
        name="Surge XT",
        family="surge",
        roles=frozenset({"bass", "chords", "arpeggio", "melody", "pad", "fx"}),
        signature_tags=frozenset({
            "fm", "fm2", "fm3", "metallic", "karplus", "plucked", "harp", "kalimba", "bowed",
            "string", "granular", "nimbus", "glitch", "frozen", "lofi", "chip", "bitcrush",
            "alias", "westcoast", "wavefold", "bongo", "dub", "spring", "tape", "rotary",
            "tine", "bell", "bells", "mallets", "glass", "ringmod", "inharmonic",
            "analog", "round", "ladder", "obxd", "k35", "brass",
        }),
        secondary_tags=frozenset({
            "bass", "chords", "keys", "pad", "lead", "pluck", "arp", "arpeggio", "acid",
            "diode", "warm", "vintage", "organ", "noise", "sweep", "impact", "dark",
            "deep", "house", "techno", "ambient", "electro", "funk", "dubstep", "electric",
        }),
        summary="Multi-engine hybrid synth (analog filters, FM2/FM3, Karplus-Strong string, wavefolding, alias lo-fi, Nimbus granular, tape/spring/rotary FX).",
        model_aliases=frozenset({"surge", "surgext"}),
    ),
    # --- 10 Verified Arturia Authoring Models ---
    "Mini V4": SynthProfile(
        name="Mini V4",
        family="arturia",
        roles=frozenset({"bass", "melody", "arpeggio"}),
        signature_tags=frozenset({
            "mono", "monosynth", "ladder", "moog", "punchy", "fat", "thick", "funk", "funky",
            "analog", "warm", "saturation", "drive", "round", "disco",
        }),
        secondary_tags=frozenset({
            "bass", "lead", "sub", "vintage", "80s", "70s", "deep", "house", "pop", "rock",
            "glide", "legato", "solo", "pluck", "synthwave", "classic",
        }),
        summary="Classic 3-oscillator analog monosynth for punchy, warm, saturated basses and leads.",
        model_aliases=frozenset({"miniv", "miniv4", "minimoog"}),
        specificity_bonus=2.0,
    ),
    "Jun-6 V": SynthProfile(
        name="Jun-6 V",
        family="arturia",
        roles=frozenset({"chords", "pad", "arpeggio", "bass"}),
        signature_tags=frozenset({
            "juno", "chorus", "bbd", "dco", "synthwave", "80s", "lush", "warm", "nostalgic",
            "dreamy", "retrowave",
        }),
        secondary_tags=frozenset({
            "chords", "pad", "arp", "arpeggio", "bass", "sub", "analog", "vintage",
            "soft", "clean", "wide", "stereo", "keys", "pluck", "dub", "lofi", "pop", "house", "indie",
        }),
        summary="Polyphonic DCO synth with iconic stereo BBD chorus for lush chords, pads, arpeggios, and punchy synth bass.",
        model_aliases=frozenset({"jun6", "jun6v", "juno"}),
        specificity_bonus=2.0,
    ),
    "Prophet-5 V": SynthProfile(
        name="Prophet-5 V",
        family="arturia",
        roles=frozenset({"chords", "pad", "melody", "arpeggio", "bass"}),
        signature_tags=frozenset({
            "prophet", "brass", "brassy", "sync", "vintage", "analog", "poly", "warm",
            "synthpop",
        }),
        secondary_tags=frozenset({
            "chords", "pad", "lead", "arp", "bass", "fat", "rich", "rock", "pop", "80s",
            "synthwave", "cinematic", "stab", "resonant", "keys", "pluck", "classic",
        }),
        summary="Dual-VCO polyphonic analog synth for brassy chords, warm pads, sync leads, and punchy plucks.",
        model_aliases=frozenset({"prophet5", "prophet5v", "prophet"}),
        specificity_bonus=2.0,
    ),
    "Jup-8 V4": SynthProfile(
        name="Jup-8 V4",
        family="arturia",
        roles=frozenset({"pad", "chords", "arpeggio", "melody"}),
        signature_tags=frozenset({
            "jupiter", "lush", "bright", "brass", "80s", "crossmod", "sparkling",
            "synthwave", "glossy", "poly",
        }),
        secondary_tags=frozenset({
            "pad", "chords", "arp", "arpeggio", "lead", "analog", "vintage", "strings",
            "cinematic", "warm", "keys", "stereo", "wide", "pop", "bell", "bells",
        }),
        summary="Iconic dual-VCO polyphonic synth for lush pads, bright brass, cross-mod bells, and stereo arps.",
        model_aliases=frozenset({"jup8", "jup8v4", "jupiter"}),
        specificity_bonus=2.0,
    ),
    "OP-Xa V": SynthProfile(
        name="OP-Xa V",
        family="arturia",
        roles=frozenset({"chords", "pad", "melody", "bass"}),
        signature_tags=frozenset({
            "oberheim", "wide", "stereo", "brass", "80s", "thick", "detuned", "anthem",
            "poly", "stadium",
        }),
        secondary_tags=frozenset({
            "chords", "pad", "keys", "lead", "bass", "vintage", "warm", "synthwave",
            "fat", "rock", "pop", "strings", "analog", "cinematic",
        }),
        summary="Wide Oberheim-style polyphonic analog synth for 80s brass, cinematic pads, and stereo synth keys.",
        model_aliases=frozenset({"opxa", "opxav", "obxa"}),
        specificity_bonus=2.0,
    ),
    "CS-80 V4": SynthProfile(
        name="CS-80 V4",
        family="arturia",
        roles=frozenset({"pad", "melody", "chords"}),
        signature_tags=frozenset({
            "cinematic", "expressive", "epic", "orchestral", "scifi", "blade", "sweep",
            "brass", "ringmod", "dramatic", "soundtrack", "film",
        }),
        secondary_tags=frozenset({
            "pad", "lead", "strings", "chords", "warm", "analog", "vintage", "ambient",
            "evolving", "wide", "vibrato", "tremolo", "lush",
        }),
        summary="Expressive dual-layer analog synth with parallel HPF/LPF filters, ring modulator, and cinematic brass/pad character.",
        model_aliases=frozenset({"cs80", "cs80v4"}),
        specificity_bonus=2.0,
    ),
    "KORG MS-20 V": SynthProfile(
        name="KORG MS-20 V",
        family="arturia",
        roles=frozenset({"bass", "melody", "arpeggio", "fx"}),
        signature_tags=frozenset({
            "gritty", "aggressive", "screaming", "industrial", "dirty", "raw", "harsh",
            "semimodular", "ebm", "punk",
        }),
        secondary_tags=frozenset({
            "bass", "lead", "pluck", "fx", "analog", "mono", "dark", "acid", "distortion",
            "drive", "noise", "percussive", "arp", "resonant", "techno", "electro",
        }),
        summary="Gritty semi-modular dual-filter monosynth (resonant HPF + LPF) for aggressive basses, screaming leads, and industrial plucks.",
        model_aliases=frozenset({"ms20", "ms20v", "korg"}),
        specificity_bonus=2.0,
    ),
    "Acid V": SynthProfile(
        name="Acid V",
        family="arturia",
        roles=frozenset({"bass", "arpeggio", "melody"}),
        signature_tags=frozenset({
            "acid", "303", "tb303", "squelch", "squelchy", "acidhouse", "liquid",
        }),
        secondary_tags=frozenset({
            "bass", "arp", "arpeggio", "lead", "sequence", "distortion", "drive", "sub",
            "aggressive", "gritty", "electro", "house", "techno", "mono", "resonant",
            "slide", "accent", "rave",
        }),
        summary="Classic TB-303 acid bassline synth with sub-oscillator, bass boost, and distortion stage.",
        model_aliases=frozenset({"acidv", "tb303"}),
        specificity_bonus=2.5,
    ),
    "SEM V3": SynthProfile(
        name="SEM V3",
        family="arturia",
        roles=frozenset({"bass", "melody", "arpeggio", "chords"}),
        signature_tags=frozenset({
            "statevariable", "notch", "bandpass", "creamy", "italo",
        }),
        secondary_tags=frozenset({
            "bass", "lead", "pluck", "arp", "chords", "resonant", "fat", "punchy",
            "drive", "sweep", "unison", "synthwave", "analog", "warm", "vintage",
            "disco", "funk", "morph",
        }),
        summary="Oberheim SEM 2-oscillator + sub synth with continuous state-variable LP/Notch/HP/BP filter.",
        model_aliases=frozenset({"sem", "semv3"}),
        specificity_bonus=1.5,
    ),
    "MiniFreak V": SynthProfile(
        name="MiniFreak V",
        family="arturia",
        roles=frozenset({"arpeggio", "melody", "bass", "pad", "chords", "fx"}),
        signature_tags=frozenset({
            "hybrid", "quirky", "experimental", "idm", "glitch", "micro",
            "karplus", "wavefold",
        }),
        secondary_tags=frozenset({
            "arp", "arpeggio", "lead", "bass", "pad", "chords", "evolving", "bright",
            "metallic", "fm", "electronica", "techno", "electro", "ambient", "modern",
            "pluck", "texture", "digital", "granular",
        }),
        summary="Hybrid dual-engine digital/analog synth for modern plucks, quirky basses, and evolving textures.",
        model_aliases=frozenset({"minifreak", "minifreakv"}),
        specificity_bonus=1.5,
    ),
    # --- Notable Arturia Catalog-Only Instruments ---
    "Pigments": SynthProfile(
        name="Pigments",
        family="arturia",
        roles=frozenset({"pad", "bass", "chords", "arpeggio", "melody", "fx"}),
        signature_tags=frozenset({
            "polychrome", "cinematic", "evolving", "granular", "wavetable", "modern",
            "hybrid", "ambient", "texture", "shimmer", "spectral", "soundtrack", "edm",
            "trap", "future", "modal", "harmonic",
        }),
        secondary_tags=frozenset({
            "pad", "bass", "chords", "arp", "lead", "pluck", "fx", "dark", "bright",
            "wide", "deep", "techno", "house", "dnb", "reese",
        }),
        summary="Flagship multi-engine modern synth (wavetable, granular, harmonic, sample, analog) with a massive catalog.",
        model_aliases=frozenset({"pigments"}),
        specificity_bonus=1.5,
    ),
    "DX7 V": SynthProfile(
        name="DX7 V",
        family="arturia",
        roles=frozenset({"chords", "bass", "melody", "arpeggio", "pad"}),
        signature_tags=frozenset({
            "fm", "tine", "bell", "bells", "glass", "crystalline", "marimba",
            "mallets", "metallic", "slap",
        }),
        secondary_tags=frozenset({
            "keys", "piano", "ep", "electric", "bass", "chords", "pad", "lead", "pluck",
            "pop", "80s", "synthwave", "rnb", "bright", "clean", "percussive", "digital",
        }),
        summary="Classic 6-operator FM synth for 80s electric pianos, glassy bells, FM bass, and metallic keys.",
        model_aliases=frozenset({"dx7", "dx7v"}),
        specificity_bonus=1.5,
    ),
    "Stage-73 V2": SynthProfile(
        name="Stage-73 V2",
        family="arturia",
        roles=frozenset({"chords", "melody"}),
        signature_tags=frozenset({
            "rhodes", "ep", "tine", "neosoul", "electric",
        }),
        secondary_tags=frozenset({
            "piano", "keys", "chords", "soul", "jazz", "lofi", "warm", "house",
            "deep", "rnb", "funk", "chill", "soft", "vintage", "tremolo", "bell",
        }),
        summary="Authentic electric tine piano (Rhodes) for jazz, neo-soul, deep house, and lo-fi chords.",
        model_aliases=frozenset({"stage73", "stage73v2", "rhodes"}),
        specificity_bonus=2.5,
    ),
    "Wurli V3": SynthProfile(
        name="Wurli V3",
        family="arturia",
        roles=frozenset({"chords", "melody"}),
        signature_tags=frozenset({
            "wurli", "reed", "ep", "bark", "electric",
        }),
        secondary_tags=frozenset({
            "piano", "keys", "chords", "soul", "funk", "indie", "rock", "gritty",
            "warm", "vintage", "pop", "jazz", "lofi", "tremolo", "drive",
        }),
        summary="Classic reed electric piano with warm bark and gritty soul/funk/indie character.",
        model_aliases=frozenset({"wurli", "wurliv3", "wurlitzer"}),
        specificity_bonus=2.5,
    ),
    "Clavinet V": SynthProfile(
        name="Clavinet V",
        family="arturia",
        roles=frozenset({"chords", "arpeggio", "melody"}),
        signature_tags=frozenset({
            "clavinet", "wah", "muted", "funky",
        }),
        secondary_tags=frozenset({
            "keys", "chords", "pluck", "funk", "percussive", "disco", "reggae", "dub",
            "vintage", "70s", "bright", "rhythmic",
        }),
        summary="Electromechanical funk clavinet for percussive, wah-infused, and dub rhythmic keys.",
        model_aliases=frozenset({"clavinet", "clavinetv"}),
        specificity_bonus=2.5,
    ),
    "Piano V3": SynthProfile(
        name="Piano V3",
        family="arturia",
        roles=frozenset({"chords", "melody", "arpeggio"}),
        signature_tags=frozenset({
            "acoustic", "grand", "upright", "felt", "classical", "ballad",
        }),
        secondary_tags=frozenset({
            "piano", "keys", "chords", "melody", "jazz", "warm", "soft", "clean",
            "pop", "cinematic", "lofi",
        }),
        summary="Physically modeled acoustic pianos (concert grand, upright, felt, jazz).",
        model_aliases=frozenset({"pianov3"}),
        specificity_bonus=2.0,
    ),
    "CP-70 V": SynthProfile(
        name="CP-70 V",
        family="arturia",
        roles=frozenset({"chords", "melody"}),
        signature_tags=frozenset({
            "cp70", "electric", "grand", "ballad",
        }),
        secondary_tags=frozenset({
            "piano", "keys", "chords", "80s", "rock", "pop", "bright", "vintage", "chorus", "warm",
        }),
        summary="Classic 80s electro-acoustic grand piano for pop, rock, and synth-era ballads.",
        model_aliases=frozenset({"cp70", "cp70v"}),
        specificity_bonus=2.0,
    ),
    "B-3 V2": SynthProfile(
        name="B-3 V2",
        family="arturia",
        roles=frozenset({"chords", "melody", "pad", "bass"}),
        signature_tags=frozenset({
            "organ", "drawbar", "rotary", "leslie", "gospel",
        }),
        secondary_tags=frozenset({
            "keys", "chords", "jazz", "soul", "dub", "rock", "warm", "vintage",
            "house", "funk", "blues", "reggae", "drive",
        }),
        summary="Tonewheel drawbar organ with rotary speaker for jazz, soul, rock, house, and dub.",
        model_aliases=frozenset({"b3v2", "hammond"}),
        specificity_bonus=2.5,
    ),
    "Farfisa V": SynthProfile(
        name="Farfisa V",
        family="arturia",
        roles=frozenset({"chords", "melody"}),
        signature_tags=frozenset({
            "farfisa", "combo", "organ", "60s", "garage", "surf",
        }),
        secondary_tags=frozenset({"keys", "vintage", "bright", "rock", "pop", "psychedelic", "indie"}),
        summary="Vintage Italian transistor combo organ for 60s garage, indie, and psychedelic keys.",
        model_aliases=frozenset({"farfisa", "farfisav"}),
        specificity_bonus=2.0,
    ),
    "VOX Continental V2": SynthProfile(
        name="VOX Continental V2",
        family="arturia",
        roles=frozenset({"chords", "melody"}),
        signature_tags=frozenset({
            "vox", "continental", "combo", "organ", "60s", "ska",
        }),
        secondary_tags=frozenset({"keys", "vintage", "bright", "pop", "reggae", "garage", "punk", "indie", "rock"}),
        summary="Classic transistor combo organ for 60s rock, ska, punk, and bright vintage keys.",
        model_aliases=frozenset({"voxcontinental", "continental"}),
        specificity_bonus=2.0,
    ),
    "Mellotron V": SynthProfile(
        name="Mellotron V",
        family="arturia",
        roles=frozenset({"pad", "chords", "melody"}),
        signature_tags=frozenset({
            "mellotron", "tape", "flute", "choir", "psychedelic",
        }),
        secondary_tags=frozenset({
            "pad", "chords", "strings", "lofi", "nostalgic", "indie", "vintage",
            "cinematic", "warm", "dark", "ambient", "retro", "70s",
        }),
        summary="Iconic tape-replay keyboard for haunting tape strings, flutes, choirs, and lo-fi nostalgia.",
        model_aliases=frozenset({"mellotron", "mellotronv"}),
        specificity_bonus=2.0,
    ),
    "Solina V2": SynthProfile(
        name="Solina V2",
        family="arturia",
        roles=frozenset({"pad", "chords"}),
        signature_tags=frozenset({
            "solina", "strings", "ensemble", "french",
        }),
        secondary_tags=frozenset({
            "pad", "chords", "70s", "disco", "chorus", "vintage", "warm", "lush",
            "synthwave", "ambient",
        }),
        summary="Classic 70s string ensemble machine for lush vintage disco, ambient, and electronic strings.",
        model_aliases=frozenset({"solina", "solinav2"}),
        specificity_bonus=2.0,
    ),
    "Buchla Easel V": SynthProfile(
        name="Buchla Easel V",
        family="arturia",
        roles=frozenset({"arpeggio", "bass", "melody", "fx"}),
        signature_tags=frozenset({
            "buchla", "westcoast", "wavefold", "lpg", "bongo",
        }),
        secondary_tags=frozenset({
            "arp", "bass", "lead", "fx", "modular", "experimental", "idm", "organic",
            "percussive", "pluck", "metallic", "sequence", "techno",
        }),
        summary="West-coast complex oscillator + wavefolder + low-pass gate synth for organic plucks and experimental sequences.",
        model_aliases=frozenset({"buchla", "easel"}),
        specificity_bonus=2.0,
    ),
    "ARP 2600 V3": SynthProfile(
        name="ARP 2600 V3",
        family="arturia",
        roles=frozenset({"bass", "melody", "fx", "arpeggio"}),
        signature_tags=frozenset({
            "arp2600", "2600", "semimodular", "modular", "scifi",
        }),
        secondary_tags=frozenset({
            "bass", "lead", "arp", "fx", "sweep", "funk", "analog", "vintage",
            "ringmod", "noise", "electro", "70s", "raw",
        }),
        summary="Semi-modular classic analog synth for punchy funk basses, sci-fi FX, and expressive mono leads.",
        model_aliases=frozenset({"arp2600", "2600"}),
        specificity_bonus=1.5,
    ),
    "Jup-8000 V": SynthProfile(
        name="Jup-8000 V",
        family="arturia",
        roles=frozenset({"melody", "chords", "arpeggio", "pad"}),
        signature_tags=frozenset({
            "supersaw", "trance", "rave", "90s", "eurodance", "euphoric",
        }),
        secondary_tags=frozenset({
            "lead", "chords", "arp", "pad", "stab", "bright", "wide", "unison", "edm", "anthem",
        }),
        summary="90s virtual-analog supersaw legend for trance leads, rave stabs, and euphoric chords.",
        model_aliases=frozenset({"jup8000", "jp8000"}),
        specificity_bonus=2.0,
    ),
    "Pure LoFi": SynthProfile(
        name="Pure LoFi",
        family="arturia",
        roles=frozenset({"chords", "pad", "melody", "bass"}),
        signature_tags=frozenset({
            "lofi", "dusty", "wobble", "degraded", "vinyl",
        }),
        secondary_tags=frozenset({
            "keys", "chords", "pad", "tape", "chill", "nostalgic", "hiphop", "bitcrush",
            "warm", "soft", "ambient", "vintage",
        }),
        summary="Dedicated lo-fi texture/keys instrument with tape wear, vinyl dust, and bit-reduced warmth.",
        model_aliases=frozenset({"purelofi"}),
        specificity_bonus=2.0,
    ),
    "Pure SUB": SynthProfile(
        name="Pure SUB",
        family="arturia",
        roles=frozenset({"bass"}),
        signature_tags=frozenset({
            "sub", "808", "lowend",
        }),
        secondary_tags=frozenset({
            "bass", "deep", "trap", "hiphop", "dnb", "club", "clean", "modern",
            "warm", "fat", "techno", "house", "dubstep",
        }),
        summary="Dedicated modern sub-bass engine for clean, heavy, club-ready low-end foundation.",
        model_aliases=frozenset({"puresub"}),
        specificity_bonus=2.0,
    ),
    "Vocoder V": SynthProfile(
        name="Vocoder V",
        family="arturia",
        roles=frozenset({"melody", "chords", "pad"}),
        signature_tags=frozenset({
            "vocoder", "robot", "robotic", "talkbox",
        }),
        secondary_tags=frozenset({
            "vocal", "voice", "choir", "electro", "formant", "synthpop", "funk",
            "disco", "pad", "chords", "lead", "vintage",
        }),
        summary="16-band vintage vocoder and voice-synth for robotic vocals, electro hooks, and vocal pads.",
        model_aliases=frozenset({"vocoderv"}),
        specificity_bonus=2.5,
    ),
    "Augmented STRINGS": SynthProfile(
        name="Augmented STRINGS",
        family="arturia",
        roles=frozenset({"pad", "chords", "melody"}),
        signature_tags=frozenset({
            "strings", "orchestral", "bowed", "violin", "cello",
        }),
        secondary_tags=frozenset({
            "pad", "chords", "cinematic", "hybrid", "soundtrack", "film", "evolving",
            "ambient", "lush", "dramatic", "modern", "dark",
        }),
        summary="Hybrid sampled + synthesized strings for cinematic, evolving, and modern orchestral pads.",
        model_aliases=frozenset({"augmentedstrings"}),
        specificity_bonus=2.0,
    ),
    "Augmented BRASS": SynthProfile(
        name="Augmented BRASS",
        family="arturia",
        roles=frozenset({"chords", "melody", "pad"}),
        signature_tags=frozenset({
            "brass", "horn", "orchestral", "trumpet", "trombone",
        }),
        secondary_tags=frozenset({
            "chords", "lead", "pad", "cinematic", "epic", "hybrid", "soundtrack",
            "film", "dramatic", "modern", "dark", "wide",
        }),
        summary="Hybrid acoustic + synth brass for cinematic swells, dark horns, and dramatic cues.",
        model_aliases=frozenset({"augmentedbrass"}),
        specificity_bonus=2.0,
    ),
    "Augmented VOICES": SynthProfile(
        name="Augmented VOICES",
        family="arturia",
        roles=frozenset({"pad", "melody", "chords"}),
        signature_tags=frozenset({
            "vocal", "voices", "choir", "ethereal", "haunting",
        }),
        secondary_tags=frozenset({
            "pad", "cinematic", "hybrid", "ambient", "evolving", "modern", "lush",
            "soundtrack", "shimmer",
        }),
        summary="Hybrid human voice + synth engine for ethereal choirs, haunting vocal pads, and textures.",
        model_aliases=frozenset({"augmentedvoices"}),
        specificity_bonus=2.0,
    ),
    "Augmented GRAND PIANO": SynthProfile(
        name="Augmented GRAND PIANO",
        family="arturia",
        roles=frozenset({"chords", "melody", "pad"}),
        signature_tags=frozenset({
            "grand", "felt", "piano",
        }),
        secondary_tags=frozenset({
            "keys", "chords", "pad", "cinematic", "hybrid", "ambient", "evolving",
            "soundtrack", "modern", "soft", "warm", "lush",
        }),
        summary="Hybrid grand piano + synth morphing for cinematic, ambient, and modern piano textures.",
        model_aliases=frozenset({"augmentedgrandpiano"}),
        specificity_bonus=2.0,
    ),
    "Augmented MALLETS": SynthProfile(
        name="Augmented MALLETS",
        family="arturia",
        roles=frozenset({"arpeggio", "melody", "chords"}),
        signature_tags=frozenset({
            "mallets", "marimba", "vibraphone", "celesta",
        }),
        secondary_tags=frozenset({
            "bell", "bells", "pluck", "percussive", "hybrid", "arp", "melody",
            "cinematic", "organic", "modern", "ambient",
        }),
        summary="Hybrid acoustic mallets + synth engine for marimba, vibraphone, bells, and modern plucks.",
        model_aliases=frozenset({"augmentedmallets"}),
        specificity_bonus=2.0,
    ),
    "Augmented WOODWINDS": SynthProfile(
        name="Augmented WOODWINDS",
        family="arturia",
        roles=frozenset({"melody", "pad", "chords"}),
        signature_tags=frozenset({
            "woodwinds", "flute", "clarinet", "winds", "oboe",
        }),
        secondary_tags=frozenset({
            "pad", "melody", "orchestral", "cinematic", "hybrid", "organic",
            "ambient", "soundtrack", "soft", "evolving",
        }),
        summary="Hybrid woodwinds + synth morphing for atmospheric flutes, reeds, and cinematic textures.",
        model_aliases=frozenset({"augmentedwoodwinds"}),
        specificity_bonus=2.0,
    ),
    "Augmented YANGTZE": SynthProfile(
        name="Augmented YANGTZE",
        family="arturia",
        roles=frozenset({"melody", "arpeggio", "pad"}),
        signature_tags=frozenset({
            "asian", "chinese", "guzheng", "erhu", "ethnic", "traditional",
        }),
        secondary_tags=frozenset({
            "plucked", "bowed", "hybrid", "pluck", "strings", "cinematic",
            "organic", "ambient", "evolving",
        }),
        summary="Hybrid traditional Chinese instruments + synth for plucked/bowed cinematic textures.",
        model_aliases=frozenset({"yangtze", "augmentedyangtze"}),
        specificity_bonus=2.0,
    ),
    "Prophet-VS V": SynthProfile(
        name="Prophet-VS V",
        family="arturia",
        roles=frozenset({"pad", "chords", "arpeggio", "melody"}),
        signature_tags=frozenset({"vector", "crystalline", "glass"}),
        secondary_tags=frozenset({
            "digital", "80s", "evolving", "bell", "pad", "chords", "arp",
            "synthwave", "ambient", "bright", "vintage",
        }),
        summary="Vector synthesis classic for evolving crystalline pads, glassy keys, and 80s digital textures.",
        model_aliases=frozenset({"prophetvs", "prophetvsv"}),
        specificity_bonus=1.5,
    ),
    "SQ80 V": SynthProfile(
        name="SQ80 V",
        family="arturia",
        roles=frozenset({"pad", "chords", "bass", "arpeggio"}),
        signature_tags=frozenset({"darkwave", "crosswave", "sq80"}),
        secondary_tags=frozenset({
            "hybrid", "lofi", "80s", "gritty", "digital", "synthwave", "industrial",
            "pad", "chords", "bass", "keys", "vintage", "dark", "bell",
        }),
        summary="Cross-wave hybrid 80s synth with gritty digital oscillators and analog filter for darkwave and synthwave.",
        model_aliases=frozenset({"sq80", "sq80v"}),
        specificity_bonus=1.5,
    ),
    "Synclavier V": SynthProfile(
        name="Synclavier V",
        family="arturia",
        roles=frozenset({"pad", "melody", "chords", "fx"}),
        signature_tags=frozenset({"synclavier", "additive", "scifi"}),
        secondary_tags=frozenset({
            "fm", "bell", "glass", "cinematic", "80s", "metallic", "pad", "keys",
            "lead", "fx", "evolving", "bright", "vintage",
        }),
        summary="Additive + FM digital workstation legend for cinematic bells, sci-fi pads, and glassy leads.",
        model_aliases=frozenset({"synclavier", "synclavierv"}),
        specificity_bonus=1.5,
    ),
    "CMI V": SynthProfile(
        name="CMI V",
        family="arturia",
        roles=frozenset({"pad", "chords", "melody", "fx"}),
        signature_tags=frozenset({"fairlight", "sampler", "orchestral", "hit"}),
        secondary_tags=frozenset({
            "80s", "lofi", "choir", "vintage", "pad", "strings", "vocal", "keys",
            "pop", "synthpop", "nostalgic",
        }),
        summary="Vintage 80s Fairlight-style sampler/additive synth for iconic lo-fi choirs, orchestral hits, and pads.",
        model_aliases=frozenset({"cmiv", "fairlight"}),
        specificity_bonus=1.5,
    ),
    "Emulator II V": SynthProfile(
        name="Emulator II V",
        family="arturia",
        roles=frozenset({"pad", "chords", "melody"}),
        signature_tags=frozenset({"emulator", "sampler", "synthpop"}),
        secondary_tags=frozenset({
            "80s", "lofi", "dusty", "nostalgic", "strings", "choir", "pad", "keys",
            "vintage", "warm", "flute", "darkwave", "chill",
        }),
        summary="80s lo-fi 8-bit/analog-filtered sampler for dusty synthpop strings, flutes, and nostalgic pads.",
        model_aliases=frozenset({"emulator", "emulatorii"}),
        specificity_bonus=1.5,
    ),
    "CZ V": SynthProfile(
        name="CZ V",
        family="arturia",
        roles=frozenset({"bass", "chords", "arpeggio", "melody"}),
        signature_tags=frozenset({"phasedistortion", "casio"}),
        secondary_tags=frozenset({
            "digital", "80s", "electro", "bell", "pluck", "metallic", "glass",
            "bass", "keys", "arp", "lead", "synthpop", "bright", "vintage", "house",
        }),
        summary="Phase-distortion 80s digital synth for snappy electro basses, glassy plucks, and bright keys.",
        model_aliases=frozenset({"czv", "cz101"}),
        specificity_bonus=1.5,
    ),
    "Matrix-12 V2": SynthProfile(
        name="Matrix-12 V2",
        family="arturia",
        roles=frozenset({"pad", "chords", "melody", "fx"}),
        signature_tags=frozenset({"multimode", "oberheim", "matrix"}),
        secondary_tags=frozenset({
            "evolving", "lush", "analog", "brass", "wide", "cinematic", "poly",
            "pad", "chords", "strings", "warm", "80s", "vintage", "sweep", "ambient",
        }),
        summary="12-voice multi-mode filter analog powerhouse for huge evolving pads and lush polyphonic textures.",
        model_aliases=frozenset({"matrix12", "matrix12v2"}),
        specificity_bonus=1.5,
    ),
    "MiniBrute V": SynthProfile(
        name="MiniBrute V",
        family="arturia",
        roles=frozenset({"bass", "melody", "arpeggio"}),
        signature_tags=frozenset({"brute", "metalizer", "raw", "aggressive", "gritty"}),
        secondary_tags=frozenset({
            "mono", "techno", "electro", "bass", "lead", "acid", "analog", "drive",
            "dirty", "industrial", "arp",
        }),
        summary="Raw aggressive analog monosynth with Steiner-Parker filter and Brute Factor drive.",
        model_aliases=frozenset({"minibrute", "minibrutev"}),
        specificity_bonus=1.5,
    ),
    "Modular V3": SynthProfile(
        name="Modular V3",
        family="arturia",
        roles=frozenset({"bass", "melody", "arpeggio", "fx"}),
        signature_tags=frozenset({"modular", "berlin", "moog"}),
        secondary_tags=frozenset({
            "vintage", "70s", "sequence", "analog", "experimental", "scifi",
            "bass", "lead", "arp", "fx", "warm", "fat", "ladder", "ambient",
        }),
        summary="Classic Moog-style modular system for Berlin-school sequences, massive analog basses, and sci-fi FX.",
        model_aliases=frozenset({"modularv3"}),
        specificity_bonus=1.5,
    ),
    "Analog Lab V": SynthProfile(
        name="Analog Lab V",
        family="arturia",
        roles=frozenset({"bass", "chords", "arpeggio", "melody", "pad", "fx"}),
        signature_tags=frozenset({"collection", "layered", "multi", "curated"}),
        secondary_tags=frozenset({"analog", "vintage", "keys", "pad", "bass", "lead", "chords", "synthwave", "80s"}),
        summary="Curated multi-instrument macro host across V Collection presets.",
        model_aliases=frozenset({"analoglab", "analoglabv"}),
        specificity_bonus=-3.0,  # Prefer dedicated single-engine synths unless requested or standout favorite
    ),
}


def _strip_accents(text: str) -> str:
    nfkd = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in nfkd if not unicodedata.combining(ch))


def _normalize_text(text: str) -> str:
    return _strip_accents(text or "").lower().strip()


def _tokenize(text: str) -> set[str]:
    """Extract normalized tokens and expand Spanish/English musical synonyms."""
    norm = _normalize_text(text)
    if not norm:
        return set()
    raw_tokens = re.findall(r"[a-z0-9]+(?:-[a-z0-9]+)?", norm)
    tokens: set[str] = set()
    for tok in raw_tokens:
        if tok in _STOP_WORDS:
            continue
        tokens.add(tok)
        compact = tok.replace("-", "")
        if compact != tok and compact not in _STOP_WORDS:
            tokens.add(compact)
        for expanded in _TOKEN_SYNONYMS.get(tok, ()) + _TOKEN_SYNONYMS.get(compact, ()):
            tokens.add(expanded)
    return tokens


def _normalize_daw(daw: str | None) -> str:
    key = _normalize_text(daw or "")
    if key in _DAW_ALIASES:
        return _DAW_ALIASES[key]
    return key or "standalone"


def _normalize_role(role: str | None) -> str:
    key = _normalize_text(role or "")
    if not key:
        return ""
    if key in _ROLE_ALIASES:
        return _ROLE_ALIASES[key]
    for tok in re.findall(r"[a-z0-9]+", key):
        if tok in _ROLE_ALIASES:
            return _ROLE_ALIASES[tok]
    return key


def _read_arturia_catalog_cached(home: Path, plat: str, *, need_presets: bool) -> ArturiaCatalog:
    """Read the Arturia catalog quickly, skipping full preset scans when DAW filters Arturia out."""
    if not need_presets:
        if plat != "darwin":
            return ArturiaCatalog([], [], None, "Arturia catalog discovery is currently supported on macOS.")
        bundles = arturia_vst3_bundles(default_vst3_dirs(home, platform_name=plat))
        instruments = [
            {**info, "authoring_supported": False, "preset_count": 0, "license_status": "unchecked"}
            for info in sorted(bundles.values(), key=lambda i: i["name"].casefold())
        ]
        return ArturiaCatalog(instruments, [], None)

    root = arturia_preset_root(plat)
    if root is None:
        return ArturiaCatalog([], [], None, "Arturia catalog discovery is currently supported on macOS.")
    db_path = root / "db.db3"
    try:
        mtime_ns = db_path.stat().st_mtime_ns
    except OSError:
        return read_arturia_catalog(home=home, platform_name=plat)
    vst3_dirs = default_vst3_dirs(home, platform_name=plat)
    cache_key = (str(db_path), mtime_ns, tuple(str(d) for d in vst3_dirs))
    cached = _ARTURIA_CATALOG_CACHE.get(cache_key)
    if cached is not None:
        return cached
    catalog = read_arturia_catalog(home=home, platform_name=plat)
    _ARTURIA_CATALOG_CACHE.clear()
    _ARTURIA_CATALOG_CACHE[cache_key] = catalog
    return catalog


def _scan_vital_presets(home: Path) -> list[dict[str, Any]]:
    """Scan only Vital's User/Presets tree (Casal factory bank + Pazo/user presets)."""
    vroot = vital_user_presets_root(home)
    if not vroot.is_dir():
        return []
    items: list[dict[str, Any]] = []
    for p in sorted(vroot.rglob("*.vital")):
        name = p.stem
        style = ""
        comments = ""
        try:
            data = json.loads(p.read_text(encoding="utf-8", errors="ignore"))
            if isinstance(data, dict):
                name = str(data.get("preset_name") or p.stem)
                style = str(data.get("preset_style") or "")
                comments = str(data.get("comments") or "")
        except (OSError, ValueError):
            pass
        try:
            rel_parts = tuple(part.lower() for part in p.relative_to(vroot).parts[:-1])
        except ValueError:
            rel_parts = ()
        origin = "factory" if any(part in ("casal", "factory") for part in rel_parts) else "user"
        items.append({
            "name": name,
            "role": p.parent.name.lower(),
            "type": style or p.parent.name,
            "subtype": "",
            "characteristics": [],
            "comments": comments,
            "origin": origin,
            "favorite": False,
            "rating": 0,
            "path": str(p),
        })
    return items


def _scan_surge_presets(home: Path) -> list[dict[str, Any]]:
    """Scan only Surge XT's user Patches tree (Casal + Pazo/user + opt-in Additional Content)."""
    sroot = surge_user_presets_root(home)
    if not sroot.is_dir():
        return []
    items: list[dict[str, Any]] = []
    for p in sorted(sroot.rglob("*.fxp")):
        try:
            rel_parts = tuple(part.lower() for part in p.relative_to(sroot).parts[:-1])
        except ValueError:
            rel_parts = ()
        if "additional content" in rel_parts:
            origin = "additional_content"
        elif any(part in ("casal", "factory") for part in rel_parts):
            origin = "factory"
        else:
            origin = "user"
        items.append({
            "name": p.stem,
            "role": p.parent.name.lower(),
            "type": p.parent.name,
            "subtype": "",
            "characteristics": [],
            "comments": "",
            "origin": origin,
            "favorite": False,
            "rating": 0,
            "path": str(p),
        })
    return items


def _detect_vital_surge(
    home: Path,
    platform_name: str | None,
    daw: str = "standalone",
) -> list[str]:
    """Detect Vital and Surge XT matching the plugin format required by the target DAW."""
    plat = normalize_platform(platform_name)
    norm_daw = _normalize_daw(daw)
    if norm_daw not in _KNOWN_DAWS:
        return []
    checks = get_plugin_checks(home, platform_name=plat)
    installed: set[str] = set()
    for name, candidates in checks:
        if any(Path(c).exists() for c in candidates):
            installed.add(name)
    found: list[str] = []
    if norm_daw in _CLAP_ONLY_DAWS:
        if "Vital CLAP" in installed:
            found.append("vital")
        if "Surge XT CLAP" in installed:
            found.append("surge")
    elif norm_daw in _VST3_ONLY_DAWS:
        if "Vital VST3" in installed:
            found.append("vital")
        if "Surge XT VST3" in installed:
            found.append("surge")
    else:
        if "Vital CLAP" in installed or "Vital VST3" in installed:
            found.append("vital")
        if "Surge XT CLAP" in installed or "Surge XT VST3" in installed:
            found.append("surge")
    return found


def _score_preset_match(
    preset: dict[str, Any],
    *,
    canonical_role: str,
    query_tokens: set[str],
    descriptive_query_tokens: set[str],
    family: str,
) -> float:
    """Score one catalog preset for relevance and quality signals (0.0 .. 32.0)."""
    ptype = str(preset.get("type") or "").lower().strip()
    if ptype == "template":
        return 0.0

    score = 0.0
    role_matched = False

    if canonical_role:
        if family == "arturia":
            accepted = _ROLE_TO_ARTURIA_TYPES.get(canonical_role, frozenset())
            if ptype and ptype in accepted:
                score += 8.0
                role_matched = True
            elif ptype:
                return 0.0
        else:
            p_role = _normalize_role(str(preset.get("role") or ptype))
            if p_role == canonical_role:
                score += 8.0
                role_matched = True
            elif p_role and p_role in {"bass", "chords", "arpeggio", "melody", "pad", "fx"}:
                return 0.0

    descriptive_hits = 0
    if query_tokens:
        chars = preset.get("characteristics")
        blob = " ".join((
            str(preset.get("name") or ""),
            ptype,
            str(preset.get("subtype") or ""),
            str(preset.get("pack") or ""),
            " ".join(chars) if chars else "",
            str(preset.get("comments") or ""),
        )).lower()
        if any(tok in blob for tok in query_tokens):
            preset_tokens = set(_SIMPLE_SPLIT_RE.split(blob))
            descriptive_overlap = descriptive_query_tokens & preset_tokens
            if descriptive_overlap:
                descriptive_hits = len(descriptive_overlap)
                score += min(16.0, 5.5 * descriptive_hits)
            elif (query_tokens & preset_tokens) and not role_matched:
                score += 4.5
    elif role_matched:
        score += 3.0

    # If the user supplied descriptive terms but this preset matched ZERO of them,
    # cap it as a low-confidence role-only fallback so irrelevant presets don't pollute top_presets.
    if descriptive_query_tokens and descriptive_hits == 0:
        if not role_matched:
            return 0.0
        bonus = 2.0 if preset.get("favorite") else 0.0
        return round(min(5.0, 3.0 + bonus), 2)

    if score <= 0.0:
        return 0.0

    if preset.get("favorite"):
        score += 5.0
    rating = preset.get("rating")
    if isinstance(rating, (int, float)) and rating > 0:
        score += min(4.0, float(rating) * 0.8)
    origin = str(preset.get("origin") or "")
    if origin == "user":
        score += 2.5
    elif origin == "factory":
        score += 1.0

    return round(min(32.0, max(0.0, score)), 2)


def _score_sound_fit(
    profile: SynthProfile,
    *,
    canonical_role: str,
    query_tokens: set[str],
) -> tuple[float, list[str]]:
    """Score acoustic/architectural fit (0.0 .. 54.0) and return concise reasons."""
    score = 0.0
    reasons: list[str] = []

    if canonical_role:
        if canonical_role in profile.roles:
            score += 10.0
        else:
            score -= 6.0
            reasons.append(f"Not typically tailored for {canonical_role}")

    sig_hits = sorted(query_tokens & profile.signature_tags)
    sec_hits = sorted((query_tokens & profile.secondary_tags) - profile.signature_tags)

    if sig_hits:
        sig_pts = min(32.0, 12.0 + 7.5 * (len(sig_hits) - 1))
        score += sig_pts
        reasons.append(f"Signature match: {', '.join(sig_hits[:5])}")
    if sec_hits:
        sec_pts = min(14.0, 4.0 * len(sec_hits))
        score += sec_pts
        if not sig_hits:
            reasons.append(f"Solid fit for: {', '.join(sec_hits[:5])}")

    # Direct mention of an explicit synth brand/model alias in the brief.
    if profile.model_aliases and (query_tokens & profile.model_aliases):
        score += 18.0
        reasons.append("Directly matches named synth model in brief")

    if sig_hits or sec_hits or (canonical_role and canonical_role in profile.roles):
        score += profile.specificity_bonus

    return round(min(54.0, max(0.0, score)), 2), reasons


def _daw_delivery_info(synth: str, family: str, daw: str) -> dict[str, Any]:
    if family == "vital":
        return {
            "chain": "casal_vital",
            "synth_profile": "vital",
            "author_tool": "create_vital_preset",
            "catalog_tool": "list_catalog(category='vital_presets')",
            "daw_note": f"Supported natively in {daw}.",
        }
    if family == "surge":
        return {
            "chain": "casal_surge",
            "synth_profile": "surge",
            "author_tool": "create_surge_preset",
            "catalog_tool": "list_catalog(category='surge_presets')",
            "daw_note": f"Supported natively in {daw}.",
        }
    if daw == "live":
        daw_note = (
            "Live session (experimental): route Casal (synth_profile='arturia') to an open Arturia VST3 "
            "instance; tweak exposed parameters via an optional DAW MCP if connected (Arturia's UI rejects .vstpreset)."
        )
    elif daw == "reaper":
        daw_note = (
            "REAPER (experimental): route Casal (synth_profile='arturia') to an Arturia VST3 instance; "
            "tweak live or load preset state via an optional DAW MCP that supports preset state loading if connected."
        )
    elif daw == "bitwig":
        daw_note = (
            "Bitwig .dawproject (experimental; DAW loading not verified): use returned manifest_instrument "
            "on a chain='casal' track with casal.synth_profile='arturia'."
        )
    else:
        daw_note = "Standalone .vstpreset output (experimental; Arturia's own browser does not import .vstpreset; license status unchecked)."
    return {
        "chain": "casal",
        "synth_profile": "arturia",
        "author_tool": "create_arturia_preset",
        "catalog_tool": "export_arturia_preset",
        "daw_note": daw_note,
    }


def _preference_matches(preference: str, synth_name: str, family: str) -> bool:
    pref = _normalize_text(preference)
    if not pref or pref == "auto":
        return True
    if pref in ("vital", "surge", "arturia"):
        return family == pref
    if pref == "surge xt":
        return family == "surge"
    return _normalize_text(synth_name) == pref or pref in _normalize_text(synth_name)


def _format_top_preset(preset: dict[str, Any], score: float, family: str) -> dict[str, Any]:
    out: dict[str, Any] = {
        "name": preset["name"],
        "origin": preset.get("origin", ""),
        "score": score,
    }
    if family == "arturia":
        out["id"] = preset.get("id")
        out["type"] = preset.get("type", "")
        if preset.get("subtype"):
            out["subtype"] = preset["subtype"]
        if preset.get("characteristics"):
            out["characteristics"] = preset["characteristics"][:6]
        if preset.get("favorite"):
            out["favorite"] = True
        if preset.get("rating"):
            out["rating"] = preset["rating"]
    else:
        out["role"] = preset.get("role", "")
        out["path"] = preset.get("path", "")
    return out


def select_synth(
    role: str = "",
    sound: str = "",
    genre: str = "",
    daw: str = "standalone",
    strategy: str = "auto",
    preference: str = "auto",
    exclude: list[str] | None = None,
    recent_synths: list[str] | None = None,
    limit: int = 5,
    *,
    home: Path | None = None,
    platform_name: str | None = None,
    available_synths: list[str] | None = None,
    arturia_catalog: ArturiaCatalog | None = None,
    vital_presets: list[dict[str, Any]] | None = None,
    surge_presets: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Select the best installed synth (Vital, Surge XT, or Arturia) for a musical brief.

    Weighs sound/architecture fit, quality of installed catalog presets vs. authoring
    capability, DAW/OS compatibility, and diversity. Sets `needs_user_choice=True` when
    the brief is underspecified or top candidates are genuinely close so the agent asks
    the user rather than guessing.
    """
    resolved_home = (home or Path.home()).expanduser()
    plat = normalize_platform(platform_name)
    norm_daw = _normalize_daw(daw)
    if norm_daw not in _KNOWN_DAWS:
        return {
            "ok": False,
            "daw": norm_daw,
            "strategy": _normalize_text(strategy) or "auto",
            "query": {"role": _normalize_role(role), "sound": sound, "genre": genre, "preference": (preference or "auto").strip()},
            "available_count": 0,
            "eligible_count": 0,
            "needs_user_choice": False,
            "selected": None,
            "candidates": [],
            "clarification_options": [],
            "filtered_out": [],
            "notes": [],
            "error": f"Unknown DAW {daw!r}; expected one of {sorted(_KNOWN_DAWS)}.",
        }
    norm_strategy = _normalize_text(strategy) or "auto"
    if norm_strategy not in _VALID_STRATEGIES:
        return {
            "ok": False,
            "error": f"Unknown strategy {strategy!r}; expected one of {sorted(_VALID_STRATEGIES)}.",
        }

    norm_role = _normalize_role(role)
    pref = (preference or "auto").strip()
    cap = max(1, min(int(limit or 5), 15))

    query_tokens = _tokenize(" ".join(part for part in (role, sound, genre) if part))
    descriptive_query_tokens = query_tokens - ({norm_role} if norm_role else set())
    has_brief = bool(norm_role or query_tokens)

    # Detect installed synths.
    core_synths = (
        list(available_synths)
        if available_synths is not None
        else _detect_vital_surge(resolved_home, plat, norm_daw)
    )
    need_arturia_presets = norm_daw in _ARTURIA_SUPPORTED_DAWS and _normalize_text(pref) not in ("vital", "surge", "surge xt")
    art_cat = (
        arturia_catalog
        if arturia_catalog is not None
        else _read_arturia_catalog_cached(resolved_home, plat, need_presets=need_arturia_presets)
    )

    v_presets = (
        list(vital_presets)
        if vital_presets is not None
        else (_scan_vital_presets(resolved_home) if "vital" in core_synths else [])
    )
    s_presets = (
        list(surge_presets)
        if surge_presets is not None
        else (_scan_surge_presets(resolved_home) if "surge" in core_synths else [])
    )

    art_presets_by_inst: dict[str, list[dict[str, Any]]] = {}
    for preset in art_cat.presets:
        inst_name = str(preset.get("instrument") or "")
        if inst_name:
            art_presets_by_inst.setdefault(inst_name, []).append(preset)

    exclude_set = {_normalize_text(item) for item in (exclude or ()) if str(item).strip()}
    recent_set = {_normalize_text(item) for item in (recent_synths or ()) if str(item).strip()}

    inventory: list[dict[str, Any]] = []
    if "vital" in core_synths:
        inventory.append({
            "name": "Vital",
            "family": "vital",
            "authoring_supported": True,
            "catalog_export_supported": True,
            "license_status": "free_or_installed",
            "presets": v_presets,
        })
    if "surge" in core_synths:
        inventory.append({
            "name": "Surge XT",
            "family": "surge",
            "authoring_supported": True,
            "catalog_export_supported": True,
            "license_status": "open_source",
            "presets": s_presets,
        })
    for inst in art_cat.instruments:
        inst_name = str(inst.get("name") or "")
        if not inst_name:
            continue
        inventory.append({
            "name": inst_name,
            "family": "arturia",
            "authoring_supported": bool(inst.get("authoring_supported")),
            "catalog_export_supported": True,
            "license_status": str(inst.get("license_status") or "unchecked"),
            "version": inst.get("version"),
            "presets": art_presets_by_inst.get(inst_name, []),
        })

    filtered_out: list[dict[str, str]] = []
    candidates: list[dict[str, Any]] = []

    for item in inventory:
        name = item["name"]
        family = item["family"]
        norm_name = _normalize_text(name)

        if norm_name in exclude_set or family in exclude_set:
            filtered_out.append({"synth": name, "reason": "Excluded by caller."})
            continue

        if not _preference_matches(pref, name, family):
            filtered_out.append({"synth": name, "reason": f"Does not match preference {pref!r}."})
            continue

        if family == "arturia" and norm_daw not in _ARTURIA_SUPPORTED_DAWS:
            filtered_out.append({
                "synth": name,
                "reason": (
                    f"Arturia workflows are currently supported for live sessions, REAPER, Bitwig (experimental), "
                    f"and standalone presets on macOS, not {norm_daw}."
                ),
            })
            continue

        if norm_strategy == "author" and not item["authoring_supported"]:
            filtered_out.append({
                "synth": name,
                "reason": "Catalog-only instrument (cannot author a new preset from scratch).",
            })
            continue

        non_template_presets = [
            p for p in item["presets"] if str(p.get("type") or "").lower().strip() != "template"
        ]
        if norm_strategy == "catalog" and not non_template_presets:
            filtered_out.append({
                "synth": name,
                "reason": "No installed catalog presets available for catalog-only strategy.",
            })
            continue

        profile = _SYNTH_PROFILES.get(
            name,
            SynthProfile(
                name=name,
                family=family,
                roles=frozenset({"bass", "chords", "arpeggio", "melody", "pad", "fx"}),
                signature_tags=frozenset(),
                secondary_tags=frozenset(),
                summary=f"Installed {family.title()} instrument ({len(non_template_presets)} catalog presets).",
            ),
        )

        # --- Score 1: Sound / architecture fit ---
        sound_fit, reasons = _score_sound_fit(
            profile,
            canonical_role=norm_role,
            query_tokens=query_tokens,
        )

        # --- Score 2: Installed catalog preset quality & relevance ---
        scored_presets: list[tuple[float, dict[str, Any]]] = []
        for preset in non_template_presets:
            pscore = _score_preset_match(
                preset,
                canonical_role=norm_role,
                query_tokens=query_tokens,
                descriptive_query_tokens=descriptive_query_tokens,
                family=family,
            )
            if pscore > 0.0:
                scored_presets.append((pscore, preset))
        scored_presets.sort(
            key=lambda pair: (-pair[0], -int(bool(pair[1].get("favorite"))), str(pair[1].get("name", "")).casefold())
        )
        min_display = 6.0 if descriptive_query_tokens else 0.1
        top_presets = [
            _format_top_preset(p, pscore, family)
            for pscore, p in scored_presets[:3]
            if pscore >= min_display
        ]
        if norm_strategy == "catalog" and not top_presets:
            filtered_out.append({
                "synth": name,
                "reason": "No matching installed catalog presets for this brief (catalog-only strategy).",
            })
            continue
        best_preset_score = scored_presets[0][0] if scored_presets else 0.0
        strong_hits = sum(1 for s, _ in scored_presets[:10] if s >= 14.0)
        catalog_breadth = min(3.0, strong_hits * 0.75) if strong_hits > 1 else 0.0
        preset_quality = round(min(30.0, best_preset_score + catalog_breadth), 2)

        # --- Score 3: Creation / authoring fit ---
        if item["authoring_supported"]:
            if norm_strategy in ("author", "hero"):
                creation_fit = 26.0
            elif norm_strategy == "catalog":
                creation_fit = 4.0
            elif norm_strategy == "supporting":
                creation_fit = 16.0
            else:
                creation_fit = 22.0
            if family in ("vital", "surge"):
                creation_fit += 1.5
        else:
            creation_fit = 0.0

        # --- Decide recommended approach for this candidate ---
        approach_ambiguous = False
        if not item["authoring_supported"]:
            approach = "catalog"
            if top_presets:
                reasons.append(f"Catalog-only: top preset '{top_presets[0]['name']}' (score {best_preset_score:.1f})")
        elif norm_strategy in ("author", "hero"):
            approach = "author"
            reasons.append("Authoring new preset (requested strategy)")
        elif norm_strategy == "catalog":
            approach = "catalog"
            reasons.append(f"Catalog reuse: top preset '{top_presets[0]['name']}'")
        else:
            catalog_threshold = 19.0 if norm_strategy == "supporting" else 25.0
            if best_preset_score >= catalog_threshold and top_presets:
                approach = "catalog"
                reasons.append(
                    f"Standout installed preset match: '{top_presets[0]['name']}' (score {best_preset_score:.1f})"
                )
                if norm_strategy == "auto" and best_preset_score < 28.5:
                    approach_ambiguous = True
            elif best_preset_score >= 22.0 and norm_strategy == "auto" and top_presets:
                approach = "author"
                approach_ambiguous = True
                reasons.append(
                    f"Verified authoring available; catalog also has '{top_presets[0]['name']}' (score {best_preset_score:.1f})"
                )
            else:
                approach = "author"
                reasons.append("Verified custom authoring from init")

        # --- Combine score based on strategy ---
        if norm_strategy == "catalog":
            combined = sound_fit * 0.75 + preset_quality * 1.25 + creation_fit * 0.1
        elif norm_strategy in ("author", "hero"):
            combined = sound_fit + creation_fit + preset_quality * 0.15
        elif norm_strategy == "supporting":
            combined = sound_fit + max(preset_quality * 1.1, creation_fit) + min(preset_quality, creation_fit) * 0.15
        else:
            primary_source = max(creation_fit, preset_quality)
            secondary_synergy = min(creation_fit, preset_quality) * 0.2
            combined = sound_fit + primary_source + secondary_synergy

        # --- Score 4: Diversity adjustment ---
        diversity_adj = 0.0
        if norm_name in recent_set or (family in ("vital", "surge") and family in recent_set):
            diversity_adj = -12.0
            reasons.append("Penalized for recent use on this role")

        total_score = round(max(0.0, combined + diversity_adj), 2)

        delivery = _daw_delivery_info(name, family, norm_daw)
        if not item["authoring_supported"]:
            delivery = {**delivery, "author_tool": None}

        candidate: dict[str, Any] = {
            "synth": name,
            "family": family,
            "score": total_score,
            "recommended_approach": approach,
            "approach_ambiguous": approach_ambiguous,
            "authoring_supported": item["authoring_supported"],
            "catalog_export_supported": item["catalog_export_supported"],
            "license_status": item["license_status"],
            "summary": profile.summary,
            "daw_delivery": delivery,
            "score_breakdown": {
                "sound_fit": sound_fit,
                "preset_quality": preset_quality,
                "creation_fit": round(creation_fit, 2),
                "diversity_adjustment": diversity_adj,
            },
            "reasons": reasons[:4],
            "top_presets": top_presets,
        }
        candidates.append(candidate)

    candidates.sort(
        key=lambda c: (
            -c["score"],
            -int(c["authoring_supported"]),
            -c["score_breakdown"]["sound_fit"],
            c["synth"].casefold(),
        )
    )

    notes: list[str] = [
        "Selection is metadata-based (sound profiles and catalog tags), not listening or DAW playback evidence."
    ]
    if art_cat.warning and norm_daw in _ARTURIA_SUPPORTED_DAWS:
        notes.append(art_cat.warning)
    if any(c["family"] == "arturia" for c in candidates[:cap]):
        notes.append(
            "Arturia license status is unchecked locally; confirm license/Viewer status if unsure."
        )

    if not candidates:
        return {
            "ok": False,
            "daw": norm_daw,
            "strategy": norm_strategy,
            "query": {"role": norm_role, "sound": sound, "genre": genre, "preference": pref},
            "available_count": len(inventory),
            "eligible_count": 0,
            "needs_user_choice": False,
            "selected": None,
            "candidates": [],
            "clarification_options": [],
            "filtered_out": filtered_out[:25],
            "notes": notes,
            "error": (
                "No installed synth matches the requested DAW, strategy, and preference. "
                "Inspect `filtered_out` or run `doctor` to see what is installed."
            ),
        }

    top = candidates[0]
    second = candidates[1] if len(candidates) > 1 else None
    margin = round(top["score"] - second["score"], 2) if second else 999.0

    needs_user_choice = False
    decision_reason = ""
    clarification_options: list[dict[str, Any]] = []

    if not has_brief and len(candidates) > 1 and _normalize_text(pref) in ("", "auto"):
        needs_user_choice = True
        decision_reason = (
            "No role or sound character was specified and multiple synths are installed; "
            "ask the user which synth or sound direction they prefer."
        )
    elif second is not None and margin <= 6.0 and _normalize_text(pref) in ("", "auto"):
        needs_user_choice = True
        decision_reason = (
            f"Close match between {top['synth']} ({top['score']:.1f}) and "
            f"{second['synth']} ({second['score']:.1f}); ask the user to choose."
        )
    elif top["approach_ambiguous"] and norm_strategy == "auto" and top["top_presets"]:
        needs_user_choice = True
        decision_reason = (
            f"{top['synth']} is the best fit, and both authoring a new preset and reusing "
            f"installed preset '{top['top_presets'][0]['name']}' are strong options; confirm with the user."
        )
    else:
        decision_reason = (
            f"{top['synth']} leads for this brief ({top['recommended_approach']}) "
            f"with score {top['score']:.1f}"
            + (f" (+{margin:.1f} over {second['synth']})." if second else ".")
        )

    if needs_user_choice:
        if top["approach_ambiguous"] and top["top_presets"] and (second is None or margin > 6.0):
            clarification_options = [
                {
                    "label": f"{top['synth']} — author new preset (recommended)"
                    if top["recommended_approach"] == "author"
                    else f"{top['synth']} — author new custom preset",
                    "synth": top["synth"],
                    "approach": "author",
                },
                {
                    "label": f"{top['synth']} — use catalog preset '{top['top_presets'][0]['name']}'"
                    + (" (recommended)" if top["recommended_approach"] == "catalog" else ""),
                    "synth": top["synth"],
                    "approach": "catalog",
                    "preset": top["top_presets"][0],
                },
            ]
        else:
            for idx, cand in enumerate(candidates[: min(4, cap)]):
                approach_text = (
                    f"catalog: {cand['top_presets'][0]['name']}"
                    if cand["recommended_approach"] == "catalog" and cand["top_presets"]
                    else "author new preset"
                )
                suffix = " (recommended)" if idx == 0 else ""
                opt: dict[str, Any] = {
                    "label": f"{cand['synth']} ({approach_text}){suffix}",
                    "synth": cand["synth"],
                    "approach": cand["recommended_approach"],
                    "score": cand["score"],
                }
                if cand["recommended_approach"] == "catalog" and cand["top_presets"]:
                    opt["preset"] = cand["top_presets"][0]
                clarification_options.append(opt)

    return {
        "ok": True,
        "daw": norm_daw,
        "strategy": norm_strategy,
        "query": {"role": norm_role, "sound": sound, "genre": genre, "preference": pref},
        "available_count": len(inventory),
        "eligible_count": len(candidates),
        "needs_user_choice": needs_user_choice,
        "decision_reason": decision_reason,
        "selected": top,
        "candidates": candidates[:cap],
        "clarification_options": clarification_options,
        "filtered_out": filtered_out[:25],
        "notes": notes,
    }
