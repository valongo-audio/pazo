"""Version-scoped Arturia sound design using the installed plugin and init state."""

from __future__ import annotations

import json
import math
import os
import plistlib
import re
import struct
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .arturia_catalog import AUTHORING_VERSIONS, arturia_preset_root, arturia_vst3_bundles, read_arturia_catalog
from .au_render import AuRenderError, AuUnavailableError, export_aupreset, run_au_render_batch
from .external_plugins import default_vst3_dirs
from .paths import normalize_platform
from .state_packers import pack_vst3_preset


class ArturiaPresetError(ValueError):
    """The requested preset cannot be authored or verified safely."""


@dataclass(frozen=True)
class Parameter:
    field: str
    address: int
    steps: int | None = None  # number of normalized intervals for enumerated controls


@dataclass(frozen=True)
class Adapter:
    archive_id: int
    au_subtype: str
    parameters: dict[str, Parameter]


P = Parameter
ADAPTERS = {
    'Mini V4': Adapter(94, 'MIN4', {
        'glide': P('Glide', 0),
        'osc1_range': P('VCO_RangeOsc1', 3, 5), 'osc1_waveform': P('VCO_WaveOsc1', 4, 5),
        'osc2_range': P('VCO_RangeOsc2', 5, 5), 'osc2_detune': P('VCO_CoarseOsc2', 6),
        'osc2_waveform': P('VCO_WaveOsc2', 7, 5), 'osc3_range': P('VCO_RangeOsc3', 8, 5),
        'osc3_detune': P('VCO_CoarseOsc3', 9), 'osc3_waveform': P('VCO_WaveOsc3', 10, 5),
        'osc1_level': P('VCO_LevelOsc1', 11), 'osc2_level': P('VCO_LevelOsc2', 12),
        'osc3_level': P('VCO_LevelOsc3', 13), 'drive': P('VCO_Drive', 14),
        'feedback': P('MiniVExtInPreamp_ExtInFeedback', 15), 'noise_level': P('VCO_LevelNoise', 16),
        'cutoff': P('VCF_Cutoff', 17), 'resonance': P('VCF_Emphasis', 18),
        'filter_env_amount': P('VCF_EnvAmount', 19), 'filter_attack': P('VcfEnv_Attack', 20),
        'filter_decay': P('VcfEnv_Decay', 21), 'filter_sustain': P('VcfEnv_Sustain', 22),
        'attack': P('VcaEnv_Attack', 23), 'decay': P('VcaEnv_Decay', 24),
        'sustain': P('VcaEnv_Sustain', 25), 'volume': P('Synth_Master_Volume', 27),
        'vintage': P('VintageAmt', 28), 'velocity_amount': P('VelocityAmount', 29),
        'lfo_rate': P('LFO_RateUnSynced', 30), 'lfo_amp': P('LFO_Amp', 33),
    }),
    'Jun-6 V': Adapter(57, 'Jun1', {
        'volume': P('Volume', 0), 'unison': P('UnisonOn', 2, 1),
        'unison_detune': P('UnisonDetune', 3), 'voice_detune': P('VoiceDetune', 4),
        'glide': P('Portamento_Time', 5), 'dco_lfo_amount': P('JunoDCO_LFOModAmount', 6),
        'pulse_width': P('JunoDCO_PWMManual', 7), 'pwm_mode': P('JunoDCO_PWMMode', 8, 2),
        'square': P('JunoDCO_SquareOn', 9, 1), 'saw': P('JunoDCO_SawOn', 10, 1),
        'sub': P('JunoDCO_SubOn', 11, 1), 'sub_level': P('JunoDCO_SubVol', 12),
        'noise_level': P('JunoDCO_NoiseVol', 13), 'cutoff': P('JunoVCF_Freq', 14),
        'resonance': P('JunoVCF_Res', 15), 'filter_env_amount': P('JunoVCF_EnvAmt', 17),
        'filter_lfo_amount': P('JunoVCF_LFOAmt', 18), 'filter_keytrack': P('JunoVCF_KeyAmt', 19),
        'hpf_cutoff': P('HPF_Cutoff', 20), 'delay_mix': P('Delay_Wet', 28),
        'reverb_mix': P('Dattorro_Wet', 34), 'attack': P('Env1_JunoADSR_Attack', 35),
        'decay': P('Env1_JunoADSR_Decay', 36), 'sustain': P('Env1_JunoADSR_Sustain', 37),
        'release': P('Env1_JunoADSR_Release', 38), 'lfo_rate': P('JunoLFO_RateUnSynced', 45),
        'chorus_mode': P('Juno6Chorus_ModeSelector', 55, 3),
    }),
    'Prophet-5 V': Adapter(68, 'PRO5', {
        'osc1_freq': P('Prophet5VCO_Freq1', 0, 60), 'osc1_pulse_width': P('Prophet5VCO_PW1', 1),
        'osc1_saw': P('Prophet5VCO_SawOn1', 2, 1), 'osc1_square': P('Prophet5VCO_SquareOn1', 3, 1),
        'osc1_sync': P('Prophet5VCO_HardSyncOn', 4, 1), 'osc2_freq': P('Prophet5VCO_Freq2', 5, 60),
        'osc2_fine': P('Prophet5VCO_FineTune', 6), 'osc2_pulse_width': P('Prophet5VCO_PW2', 7),
        'osc2_saw': P('Prophet5VCO_SawOn2', 8, 1), 'osc2_triangle': P('Prophet5VCO_TriangleOn2', 9, 1),
        'osc2_square': P('Prophet5VCO_SquareOn2', 10, 1), 'osc1_level': P('Prophet5VCO_Osc1Level', 13),
        'osc2_level': P('Prophet5VCO_Osc2Level', 14), 'noise_level': P('Prophet5VCO_NoiseLevel', 15),
        'cutoff': P('Prophet5VCF_Freq', 20), 'resonance': P('Prophet5VCF_Res', 21),
        'filter_keytrack': P('Prophet5VCF_KeyFolOn', 22, 1), 'filter_env_amount': P('Prophet5VCF_EnvAmt', 24),
        'filter_attack': P('VCF_Prophet5ADSR_Attack', 25), 'filter_decay': P('VCF_Prophet5ADSR_Decay', 26),
        'filter_sustain': P('VCF_Prophet5ADSR_Sustain', 27), 'filter_release': P('VCF_Prophet5ADSR_Release', 28),
        'attack': P('VCA_Prophet5ADSR_Attack', 29), 'decay': P('VCA_Prophet5ADSR_Decay', 30),
        'sustain': P('VCA_Prophet5ADSR_Sustain', 31), 'release': P('VCA_Prophet5ADSR_Release', 32),
        'lfo_rate': P('Prophet5Lfo_RateUnSynced', 34), 'unison': P('UnisonSwitch', 46, 1),
        'unison_detune': P('Detune', 47), 'volume': P('Volume', 48),
        'legato': P('LegatoSwitch', 49, 1), 'glide': P('Glider_Time', 50),
        'vintage': P('Prophet5VCO_PitchDispAmt', 69),
    }),
    'MiniFreak V': Adapter(66, 'MnFV', {
        'osc1_coarse': P('Osc1_CoarseTune', 0), 'osc1_type': P('Osc1_Type', 1, 23),
        'osc1_wave': P('Osc1_Param1', 2), 'osc1_timbre': P('Osc1_Param2', 3),
        'osc1_shape': P('Osc1_Param3', 4), 'osc1_level': P('Osc1_Volume', 5),
        'osc2_coarse': P('Osc2_CoarseTune', 6), 'osc2_type': P('Osc2_Type', 7, 29),
        'osc2_wave': P('Osc2_Param1', 8), 'osc2_timbre': P('Osc2_Param2', 9),
        'osc2_shape': P('Osc2_Param3', 10), 'osc2_level': P('Osc2_Volume', 11),
        'glide': P('Osc_Glide', 12), 'cutoff': P('Vcf_Cutoff', 13),
        'resonance': P('Vcf_Resonance', 14), 'filter_env_amount': P('Vcf_EnvAmount', 15),
        'attack': P('Env_Attack', 17), 'decay': P('Env_Decay', 18),
        'sustain': P('Env_Sustain', 19), 'release': P('Env_Release', 20),
        'lfo1_wave': P('LFO1_Wave', 24, 8), 'lfo1_rate': P('LFO1_Rate', 25),
        'lfo2_wave': P('LFO2_Wave', 27, 8), 'lfo2_rate': P('LFO2_Rate', 28),
        'unison_spread': P('Gen_UnisonSpread', 32), 'volume': P('MasterVolume', 159),
    }),
    'Jup-8 V4': Adapter(58, 'JUP4', {
        'lfo_rate': P('LFO_RateUnSynced', 2), 'lfo_waveform': P('LFO_Waveform', 5, 3),
        'osc1_coarse': P('Osc1Coarse', 6, 3), 'osc2_coarse': P('Osc2Coarse', 7, 36),
        'osc2_fine': P('Osc2Finetune', 8), 'osc_sync': P('OscSyncSelect', 9, 2),
        'pulse_width': P('OscPwmAmount', 12), 'cross_mod': P('OscCrossMod', 13),
        'osc1_waveform': P('Osc1Wave', 16, 3), 'osc2_waveform': P('Osc2Wave', 18, 3),
        'osc_mix': P('OscMix', 19), 'hpf_cutoff': P('HPF_Cutoff', 20),
        'cutoff': P('LpfCut', 21), 'resonance': P('LpfRes', 22),
        'filter_slope': P('LpfSlop', 23, 1), 'filter_env_amount': P('LpfEnvAmount', 24),
        'filter_lfo_amount': P('LfoFiltAmount', 26), 'filter_keytrack': P('LPF_KeyFollowAmount', 27),
        'filter_attack': P('Env1_Attack', 30), 'filter_decay': P('Env1_Decay', 31),
        'filter_sustain': P('Env1_Sustain', 32), 'filter_release': P('Env1_Release', 33),
        'attack': P('Env2_Attack', 36), 'decay': P('Env2_Decay', 37),
        'sustain': P('Env2_Sustain', 38), 'release': P('Env2Release', 39),
        'volume': P('Volume', 41), 'unison_detune': P('VoiceDetuneAmount', 43),
        'pan_spread': P('PanSpread', 44), 'glide': P('Portamento_Time', 45),
        'glide_on': P('Portamento_On', 46, 1), 'voice_assign': P('AssignMode', 54, 3),
    }),
    'OP-Xa V': Adapter(51, 'OBXa', {
        'volume': P('Volume', 0), 'osc1_freq': P('Osc_Freq1', 2, 4),
        'osc2_freq': P('Osc_Freq2', 3, 60), 'osc2_detune': P('Osc_Detune2', 4),
        'pulse_width': P('Osc_PW', 5), 'cross_mod': P('Osc_Xmod', 6),
        'osc1_level': P('Osc_Level1', 7), 'osc2_level': P('Osc_Level2', 8),
        'noise_level': P('Osc_NoiseLevel', 9), 'cutoff': P('Filter_Freq', 10),
        'resonance': P('Filter_Res', 11), 'filter_env_amount': P('Filter_EnvModAmount', 12),
        'spread': P('Spread_Global_Amount', 13), 'voice_detune': P('Osc_UnisonSpread', 14),
        'filter_attack': P('Env1_Attack', 15), 'filter_decay': P('Env1_Decay', 16),
        'filter_sustain': P('Env1_Sustain', 17), 'filter_release': P('Env1_Release', 18),
        'attack': P('Env2_Attack', 19), 'decay': P('Env2_Decay', 20),
        'sustain': P('Env2_Sustain', 21), 'release': P('Env2_Release', 22),
        'lfo_rate': P('LFO_RateUnSynced', 23), 'filter_stereo': P('Filter_Spread_Global_Amount', 25),
        'osc_stereo': P('Osc_Spread_Global_Amount', 26), 'fx1_mix': P('FX1_Dry_Wet', 30),
        'fx2_mix': P('FX2_Dry_Wet', 31), 'fx3_mix': P('FX3_Dry_Wet', 32),
    }),
    'CS-80 V4': Adapter(72, 'CSV4', {
        'vco1_pw': P('VCO1_PW', 10), 'vco1_pwm': P('VCO1_PWM', 11),
        'vco1_square': P('VCO1_SquareOn', 12, 1), 'vco1_tri': P('VCO1_TriOn', 13, 1),
        'vco1_saw': P('VCO1_SawOn', 14, 1), 'vco1_noise': P('VCO1_NoiseLevel', 15),
        'vco2_pw': P('VCO2_PW', 16), 'vco2_pwm': P('VCO2_PWM', 17),
        'vco2_square': P('VCO2_SquareOn', 18, 1), 'vco2_tri': P('VCO2_TriOn', 19, 1),
        'vco2_saw': P('VCO2_SawOn', 20, 1), 'vco2_noise': P('VCO2_NoiseLevel', 21),
        'hpf1_cutoff': P('VCF1_HpfCutoffFreq', 23), 'cutoff': P('VCF1_LpfCutoffFreq', 26),
        'resonance': P('VCF1_LpfResonance', 27), 'hpf2_cutoff': P('VCF2_HpfCutoffFreq', 30),
        'cutoff2': P('VCF2_LpfCutoffFreq', 33), 'resonance2': P('VCF2_LpfResonance', 34),
        'filter1_attack': P('VcfEnv1_Attack', 38), 'filter1_decay': P('VcfEnv1_Decay', 39),
        'filter1_release': P('VcfEnv1_Release', 40), 'vca1_sine': P('VCA1_SineLevel', 47),
        'vca1_level': P('VCA1_VcaLevel', 48), 'vca2_sine': P('VCA2_SineLevel', 51),
        'vca2_level': P('VCA2_VcaLevel', 52), 'attack': P('VcaEnv1_Attack', 54),
        'decay': P('VcaEnv1_Decay', 55), 'sustain': P('VcaEnv1_Sustain', 56),
        'release': P('VcaEnv1_Release', 57), 'attack2': P('VcaEnv2_Attack', 58),
        'decay2': P('VcaEnv2_Decay', 59), 'sustain2': P('VcaEnv2_Sustain', 60),
        'release2': P('VcaEnv2_Release', 61), 'detune': P('Detune', 85),
        'layer_mix': P('Mix', 93), 'brilliance': P('Brilliance', 94),
        'global_resonance': P('Resonance', 95), 'ring_mod_speed': P('RingMod_Speed', 97),
        'ring_mod_depth': P('RingMod_Depth', 99), 'glide': P('GlideTime', 117),
        'chorus_speed': P('Cs80Chorus_Speed', 122), 'chorus_depth': P('Cs80Chorus_Depth', 123),
        'chorus': P('Cs80Chorus_Chorus', 124, 1), 'tremolo': P('Cs80Chorus_Tremolo', 125, 1),
        'volume': P('Synth_Master_Volume', 126),
    }),
    'KORG MS-20 V': Adapter(70, 'KMSV', {
        'volume': P('Master Volume', 0), 'osc1_waveform': P('MS20VCO_WaveformOsc1', 2, 3),
        'osc1_pulse_width': P('MS20VCO_PW', 3), 'osc1_scale': P('MS20VCO_ScaleOsc1', 4, 3),
        'osc1_level': P('MS20VCO_VolumeOsc1', 5), 'osc2_waveform': P('MS20VCO_WaveformOsc2', 6, 3),
        'osc2_pitch': P('MS20VCO_FineTuneOsc2', 7), 'osc2_scale': P('MS20VCO_ScaleOsc2', 8, 3),
        'osc2_level': P('MS20VCO_VolumeOsc2', 9), 'osc_sync': P('MS20VCO_HardSyncOn', 10, 1),
        'cutoff': P('LP Cutoff', 15), 'hpf_cutoff': P('HP Cutoff', 16),
        'hpf_resonance': P('VCF_ResHp', 18), 'resonance': P('VCF_ResLp', 19),
        'hpf_mod_amount': P('VCF_FmAmountHp', 20), 'lpf_mod_amount': P('VCF_FmAmountLp', 21),
        'filter_revision': P('VCF_Type', 24, 1), 'velocity_amount': P('VCF_VelocityAmount', 25),
        'eg1_attack': P('EG1_Attack', 27), 'eg1_release': P('EG1_Release', 28),
        'hold': P('EG2_Classic_Hold', 30), 'attack': P('EG2_Attack', 32),
        'decay': P('EG2_Decay', 33), 'sustain': P('EG2_Sustain', 34),
        'release': P('EG2_Release', 35), 'mg_waveform': P('MG_Waveform', 38),
        'mg_rate': P('MG_RateUnSynced', 40), 'glide': P('Portamento_Time', 51),
    }),
    'Acid V': Adapter(87, 'T303', {
        'volume': P('MasterVolume', 0), 'waveform': P('Osc303_Waveform', 1),
        'pitch': P('Osc303_Coarse', 2, 24), 'fine': P('Osc303_Fine', 3),
        'cutoff': P('FilterEnv303_Cutoff', 4), 'resonance': P('Filter303_Resonance', 5),
        'env_mod': P('FilterEnv303_EnvMod', 6), 'decay': P('FilterEnv303_Decay', 7),
        'accent': P('VCAEnv303_AccentAmt', 8), 'sub_octave': P('Osc303_SubOsc_Octave', 9, 2),
        'sub_waveform': P('Osc303_SubOsc_Waveform', 10, 2), 'sub_level': P('Osc303_SubOsc_Volume', 11),
        'vibrato_amount': P('Sequencer_Vibrato_Amp', 12), 'vibrato_rate': P('Sequencer_Vibrato_RateUnSynced', 13),
        'drive': P('Distortion_Disto_Drive', 14), 'distortion_type': P('Distortion_Preset', 15, 13),
        'distortion_mix': P('Distortion_DryWet', 16), 'bass_boost': P('Filter303_BassBoost', 21),
        'pulse_width': P('Osc303_SquarePW', 22), 'accent_attack': P('VCAEnv303_AccentAttack', 23),
        'cutoff_range': P('FilterEnv303_CutoffExtend', 24), 'noise_level': P('OutputNoise_NoiseGain', 26),
        'clipping': P('OutputMixer_MixerInputGain', 27),
    }),
    'SEM V3': Adapter(103, 'SEM3', {
        'osc1_coarse': P('Osc1_Coarse', 4), 'osc1_fine': P('Osc1_Fine', 5),
        'osc1_pulse_width': P('Osc1_PW', 8), 'osc1_waveform': P('Osc1_Waveform', 9),
        'osc1_level': P('Osc1_Volume', 10), 'osc2_coarse': P('Osc2_Coarse', 11),
        'osc2_fine': P('Osc2_Fine', 12), 'osc2_pulse_width': P('Osc2_PW', 15),
        'osc2_waveform': P('Osc2_Waveform', 16), 'osc2_level': P('Osc2_Volume', 17),
        'osc2_sync': P('Sync', 18, 1), 'sub_waveform': P('SubOsc_Waveform', 19, 2),
        'sub_range': P('SubOsc_Range', 20, 2), 'sub_noise_mix': P('SubOsc_Mix', 22),
        'sub_level': P('SubOsc_MixVolume', 23), 'unison': P('UnisonOn', 24, 1),
        'unison_detune': P('UnisonDetune', 25), 'unison_spread': P('UnisonSpread', 26),
        'cutoff': P('Filter_K', 27), 'resonance': P('Filter_Res', 28),
        'filter_mod_amount': P('Filter_ModAmount', 29), 'filter_keytrack': P('Filter_KeyboardAmount', 31),
        'filter_mode': P('Filter_Mix', 32), 'filter_bandpass': P('Filter_FiltType', 33, 1),
        'attack': P('Env1_Attack', 34), 'decay': P('Env1_Decay', 35),
        'sustain': P('Env1_Sustain', 36), 'filter_attack': P('Env2_Attack', 37),
        'filter_decay': P('Env2_Decay', 38), 'filter_sustain': P('Env2_Sustain', 39),
        'drive': P('Drive', 41), 'vintage': P('Vintage', 43),
        'lfo_rate': P('LFO_UnSyncedHardware', 44), 'glide': P('Portamento_Time', 50),
        'volume': P('Synth_Master_Volume', 51),
    }),
}

EXPRESSION_PROFILES: dict[str, dict[str, Any]] = {
    'Mini V4': {
        'casal_profile': 'arturia',
        'cc74': {'name': 'Brightness', 'target': 'cutoff (Macro 1 synced)', 'wired': True},
        'cc71': {'name': 'Timbre', 'target': 'resonance (Macro 2 synced)', 'wired': True},
        'cc77': {'name': 'Movement', 'target': 'modulation mix (Macro 4)', 'wired': True},
        'cc1': {'name': 'Mod Wheel', 'target': 'modulation mix / vibrato (default)', 'wired': True},
    },
    'Jun-6 V': {
        'casal_profile': 'arturia',
        'cc74': {'name': 'Brightness', 'target': 'cutoff (direct & Macro 1 synced)', 'wired': True},
        'cc71': {'name': 'Timbre', 'target': 'resonance (direct & Macro 2 synced)', 'wired': True},
        'cc77': {'name': 'Movement', 'target': 'DCO LFO amount (direct)', 'wired': True},
        'cc1': {'name': 'Mod Wheel', 'target': 'DCO LFO vibrato (default)', 'wired': True},
    },
    'Prophet-5 V': {
        'casal_profile': 'arturia',
        'cc74': {'name': 'Brightness', 'target': 'cutoff (direct & Macro 1 synced)', 'wired': True},
        'cc71': {'name': 'Timbre', 'target': 'resonance (direct & Macro 2 synced)', 'wired': True},
        'cc77': {'name': 'Movement', 'target': 'wheel mod mix (direct)', 'wired': False},
        'cc1': {'name': 'Mod Wheel', 'target': 'filter LFO sweep (FilterWheelModSwitch wired)', 'wired': True},
    },
    'MiniFreak V': {
        'casal_profile': 'arturia',
        'cc74': {'name': 'Brightness', 'target': 'cutoff (direct & Macro 1 synced)', 'wired': True},
        'cc71': {'name': 'Timbre', 'target': 'resonance (direct & Macro 2 synced)', 'wired': True},
        'cc77': {'name': 'Movement', 'target': 'Macro 4 on KeyLab (direct CC 77)', 'wired': False},
        'cc1': {'name': 'Mod Wheel', 'target': 'vibrato / mod matrix', 'wired': False},
    },
    'Jup-8 V4': {
        'casal_profile': 'arturia',
        'cc74': {'name': 'Brightness', 'target': 'Brightness macro (filter & tone)', 'wired': True},
        'cc71': {'name': 'Timbre', 'target': 'Timbre macro (resonance & color)', 'wired': True},
        'cc77': {'name': 'Movement', 'target': 'Movement macro (modulation & chorus)', 'wired': True},
        'cc1': {'name': 'Mod Wheel', 'target': 'VCO/VCF LFO modulation (default)', 'wired': True},
    },
    'OP-Xa V': {
        'casal_profile': 'arturia',
        'cc74': {'name': 'Brightness', 'target': 'cutoff (direct & Macro 1 synced)', 'wired': True},
        'cc71': {'name': 'Timbre', 'target': 'resonance (direct & Macro 2 synced)', 'wired': True},
        'cc77': {'name': 'Movement', 'target': 'LFO rate (audible when LFO mod > 0)', 'wired': False},
        'cc1': {'name': 'Mod Wheel', 'target': 'filter cutoff sweep (ModWheel->Filter wired)', 'wired': True},
    },
    'CS-80 V4': {
        'casal_profile': 'arturia',
        'cc74': {'name': 'Brightness', 'target': 'brilliance (direct & Macro 1 synced)', 'wired': True},
        'cc71': {'name': 'Timbre', 'target': 'global resonance (direct & Macro 2 synced)', 'wired': True},
        'cc77': {'name': 'Movement', 'target': 'sub-osc / LFO modulation (direct)', 'wired': True},
        'cc1': {'name': 'Mod Wheel', 'target': 'expressive modulation (default)', 'wired': True},
    },
    'KORG MS-20 V': {
        'casal_profile': 'arturia',
        'cc74': {'name': 'Brightness', 'target': 'LP cutoff (direct)', 'wired': True},
        'cc71': {'name': 'Timbre', 'target': 'LP resonance (direct)', 'wired': True},
        'cc77': {'name': 'Movement', 'target': 'filter modulation depth (direct)', 'wired': True},
        'cc1': {'name': 'Mod Wheel', 'target': 'MS-20 wheel / vibrato (default)', 'wired': True},
    },
    'Acid V': {
        'casal_profile': 'arturia',
        'cc74': {'name': 'Brightness', 'target': 'cutoff (direct & Macro 1 synced)', 'wired': True},
        'cc71': {'name': 'Timbre', 'target': 'resonance (direct & Macro 2 synced)', 'wired': True},
        'cc77': {'name': 'Movement', 'target': 'Macro 4 on KeyLab (direct CC 77)', 'wired': False},
        'cc1': {'name': 'Mod Wheel', 'target': 'vibrato / mod', 'wired': False},
    },
    'SEM V3': {
        'casal_profile': 'arturia',
        'cc74': {'name': 'Brightness', 'target': 'VCF cutoff (Macro 1 wired)', 'wired': True},
        'cc71': {'name': 'Timbre', 'target': 'VCF resonance (Macro 2 wired)', 'wired': True},
        'cc77': {'name': 'Movement', 'target': 'VCF LP/Notch/HP morph (Macro 4 wired)', 'wired': True},
        'cc1': {'name': 'Mod Wheel', 'target': 'VCF cutoff sweep (ModWheel wired)', 'wired': True},
    },
}

_ARCHIVE_HEADER = b'22 serialization::archive 10 0 7 0 7 '
_NUMBER = rb'[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?'
_AUTHOR = 'Valongo Audio'
_TOLERANCE = 0.0001


def adapter_for(instrument: str) -> Adapter:
    if instrument not in ADAPTERS:
        raise ArturiaPresetError(f'Unsupported Arturia authoring instrument {instrument!r}; choose {list(ADAPTERS)}')
    return ADAPTERS[instrument]


def list_arturia_parameters(instrument: str) -> dict[str, Any]:
    adapter = adapter_for(instrument)
    return {'ok': True, 'instrument': instrument, 'verified_version': AUTHORING_VERSIONS[instrument],
            'expression': EXPRESSION_PROFILES[instrument],
            'parameters': {name: {'range': [0, 1], **({'intervals': p.steps} if p.steps else {})}
                           for name, p in adapter.parameters.items()}}


def _read_string(raw: bytes, position: int) -> tuple[str, int]:
    separator = raw.find(b' ', position)
    if separator < 0 or not raw[position:separator].isdigit():
        raise ArturiaPresetError('Unexpected Arturia archive string length')
    end = separator + 1 + int(raw[position:separator])
    if end >= len(raw) or raw[end:end + 1] != b' ':
        raise ArturiaPresetError('Truncated Arturia archive string')
    return raw[separator + 1:end].decode('utf-8'), end + 1


def _metadata(raw: bytes, adapter: Adapter) -> tuple[dict[str, str], int]:
    if not raw.startswith(_ARCHIVE_HEADER):
        raise ArturiaPresetError('Unrecognized Arturia archive version')
    name, pos = _read_string(raw, len(_ARCHIVE_HEADER))
    pack, pos = _read_string(raw, pos)
    archive_id = f'{adapter.archive_id} '.encode()
    if not raw[pos:].startswith(archive_id):
        raise ArturiaPresetError('Archive belongs to a different Arturia instrument')
    author, pos = _read_string(raw, pos + len(archive_id))
    return {'name': name, 'pack': pack, 'author': author}, pos


def _encoded_string(value: str) -> bytes:
    data = value.encode('utf-8')
    return str(len(data)).encode() + b' ' + data + b' '


def _stamp_metadata(raw: bytes, adapter: Adapter, name: str) -> bytes:
    _, end = _metadata(raw, adapter)
    return (_ARCHIVE_HEADER + _encoded_string(name) + _encoded_string(_AUTHOR)
            + f'{adapter.archive_id} '.encode() + _encoded_string(_AUTHOR) + raw[end:])


def _parameter_match(raw: bytes, field: str) -> re.Match[bytes]:
    key = field.encode('ascii')
    pattern = rb'(?<!\S)' + str(len(key)).encode() + rb' ' + re.escape(key) + rb' (' + _NUMBER + rb')(?=\s|$)'
    matches = list(re.finditer(pattern, raw))
    if len(matches) != 1:
        raise ArturiaPresetError(f'Expected exactly one numeric archive field {field!r}; found {len(matches)}')
    return matches[0]


def _values(raw: bytes, adapter: Adapter, names) -> dict[str, float]:
    return {name: float(_parameter_match(raw, adapter.parameters[name].field).group(1)) for name in names}


def _normalize_parameters(adapter: Adapter, params: dict[str, Any]) -> dict[str, float]:
    if not isinstance(params, dict) or not params:
        raise ArturiaPresetError('Provide at least one normalized sound-design parameter')
    normalized = {}
    for name, value in params.items():
        if name not in adapter.parameters:
            raise ArturiaPresetError(f'Unknown parameter {name!r}; use list_arturia_parameters')
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or not 0 <= value <= 1:
            raise ArturiaPresetError(f'{name} must be a finite number in [0, 1]')
        steps = adapter.parameters[name].steps
        normalized[name] = round(value * steps) / steps if steps else float(value)
    return normalized


# Arturia archives store macro destinations as four-byte little-endian
# parameter IDs. A mapped macro can restore its cached value at load time.
# Keep primary performance macros (Macro 1 Brightness / Macro 2 Timbre, or a
# single-target Macro 3/4) alive and linearly synced to the edited value so
# CC 74 / CC 71 live expression keeps working on Mini V4 and KeyLab/MiniLab;
# clear only conflicting secondary slots or un-syncable multi-slot targets.
_MACRO_MAPPING = re.compile(rb'(?<!\S)\d+ Macro([1-4])_Mapped(\d+) 4 (.{4})(?= )', re.DOTALL)
_SEM_MAP_HEADER = re.compile(rb' 0 0 0 7 0 0 0 0 0 0 (\d+) 0 0 0 ')
_SEM_MOD_DST = re.compile(rb'(?<!\S)\d+ Modulations_Dst\d+_Src\d+_Amount [^\s]+')
_SEM_DEFAULT_MODS: dict[str, float] = {
    'Modulations_VCF Cutoff_Macro 1_Amount': 0.9,
    'Modulations_VCF Res_Macro 2_Amount': 0.9,
    'Modulations_VCF Filter_Macro 4_Amount': 0.85,
    'Modulations_VCF Cutoff_Modulation Wheel_Amount': 0.85,
}
_DEFAULT_EXPRESSION_FIELDS: dict[str, dict[str, float]] = {
    'OP-Xa V': {'Modulations_Filter Frequency_ModWheel_Amount': 0.85},
    'Prophet-5 V': {'FilterWheelModSwitch': 1.0},
}


def _try_set_field(raw: bytes, field: str, value: float) -> bytes:
    key = field.encode('ascii')
    pattern = rb'(?<!\S)' + str(len(key)).encode() + rb' ' + re.escape(key) + rb' (' + _NUMBER + rb')(?=\s|$)'
    matches = list(re.finditer(pattern, raw))
    if len(matches) != 1:
        return raw
    start, end = matches[0].span(1)
    return raw[:start] + format(value, '.9g').encode('ascii') + raw[end:]


def _has_field(raw: bytes, field: str) -> bool:
    key = field.encode('ascii')
    pattern = rb'(?<!\S)' + str(len(key)).encode() + rb' ' + re.escape(key) + rb' ' + _NUMBER + rb'(?=\s|$)'
    return len(list(re.finditer(pattern, raw))) == 1


def _apply_default_expression(raw: bytes, instrument: str) -> bytes:
    """Wire zero-at-rest Casal/MIDI CC expression on synths whose Default leaves it disconnected."""
    if instrument == 'SEM V3':
        header = _SEM_MAP_HEADER.search(raw)
        dst_matches = list(_SEM_MOD_DST.finditer(raw))
        if header is not None and dst_matches:
            added = 0
            chunk = b''
            for key, val in sorted(_SEM_DEFAULT_MODS.items()):
                kb = key.encode('ascii')
                pat = rb'(?<!\S)' + str(len(kb)).encode() + rb' ' + re.escape(kb) + rb' ' + _NUMBER + rb'(?=\s|$)'
                if re.search(pat, raw):
                    raw = re.sub(pat, f'{len(kb)} {key} {val:.9g}'.encode('ascii'), raw, count=1)
                else:
                    chunk += f' {len(kb)} {key} {val:.9g}'.encode('ascii')
                    added += 1
            if added:
                last_dst = list(_SEM_MOD_DST.finditer(raw))[-1]
                raw = raw[:last_dst.end()] + chunk + raw[last_dst.end():]
                header = _SEM_MAP_HEADER.search(raw)
                assert header is not None
                raw = raw[:header.start(1)] + str(int(header.group(1)) + added).encode('ascii') + raw[header.end(1):]
        return raw
    for field, val in _DEFAULT_EXPRESSION_FIELDS.get(instrument, {}).items():
        raw = _try_set_field(raw, field, val)
    return raw


def _apply(raw: bytes, adapter: Adapter, params: dict[str, float]) -> bytes:
    edited_by_addr = {adapter.parameters[name].address: value for name, value in params.items()}
    by_macro: dict[int, list[tuple[int, int, int, int]]] = {}
    for match in _MACRO_MAPPING.finditer(raw):
        addr = struct.unpack('<I', match.group(3))[0]
        if addr == 0xFFFFFFFF:
            continue
        by_macro.setdefault(int(match.group(1)), []).append(
            (int(match.group(2)), addr, match.start(3), match.end(3))
        )

    clear_spans: list[tuple[int, int]] = []
    sync_ops: list[tuple[int, int, float]] = []
    for mac, slots in by_macro.items():
        edited_slots = [(slot, addr, s, e) for (slot, addr, s, e) in slots if addr in edited_by_addr]
        if not edited_slots:
            continue
        can_sync = _has_field(raw, f'__Macro{mac}')
        keep: tuple[int, int, int, int] | None = None
        if can_sync and mac in (1, 2):
            slot1 = [x for x in edited_slots if x[0] == 1]
            if slot1:
                keep = slot1[0]
            elif len(slots) == 1:
                keep = edited_slots[0]
        elif can_sync and len(slots) == 1:
            keep = edited_slots[0]
        if keep is not None:
            k_slot, k_addr, _, _ = keep
            for slot, _addr, s, e in slots:
                if slot != k_slot:
                    clear_spans.append((s, e))
            sync_ops.append((mac, k_slot, edited_by_addr[k_addr]))
        else:
            for _slot, _addr, s, e in edited_slots:
                clear_spans.append((s, e))

    for start, end in clear_spans:
        raw = raw[:start] + b'\xff' * 4 + raw[end:]
    for mac, slot, val in sync_ops:
        for suffix, target_val in (
            (f'Macro{mac}_BaseValue{slot}', 0.0),
            (f'Macro{mac}_MinValue{slot}', 0.0),
            (f'Macro{mac}_MaxValue{slot}', 1.0),
            (f'Macro{mac}_Amount{slot}', 1.0),
            (f'Macro{mac}_Env{slot}_PointY1', 0.0),
            (f'Macro{mac}_Env{slot}_PointY2', 1.0),
            (f'Macro{mac}_TotalValue{slot}', val),
            (f'__Macro{mac}', val),
        ):
            raw = _try_set_field(raw, suffix, target_val)
    for name, value in params.items():
        match = _parameter_match(raw, adapter.parameters[name].field)
        start, end = match.span(1)
        raw = raw[:start] + format(value, '.9g').encode('ascii') + raw[end:]
    return raw


def _roundtrip(bundle: Path, comp: bytes, cont: bytes) -> tuple[str, bytes, bytes]:
    with tempfile.TemporaryDirectory(prefix='pazo-arturia-') as td:
        root = Path(td)
        (root / 'input-comp').write_bytes(comp)
        (root / 'input-cont').write_bytes(cont)
        try:
            proc = subprocess.run([sys.executable, str(Path(__file__).with_name('_arturia_vst3.py')),
                                   str(bundle), str(root / 'input-comp'), str(root / 'input-cont'), td],
                                  capture_output=True, text=True, timeout=60)
            if proc.returncode != 0:
                raise ArturiaPresetError(f'Arturia VST3 host failed (exit {proc.returncode}): {(proc.stderr or proc.stdout)[-500:]}')
            cid = json.loads((root / 'info.json').read_text())['class_id']
            return cid, (root / 'component').read_bytes(), (root / 'controller').read_bytes()
        except (OSError, subprocess.TimeoutExpired, KeyError) as exc:
            raise ArturiaPresetError(f'Arturia VST3 state host unavailable: {exc}') from exc


def _unpack_preset(data: bytes) -> tuple[str, bytes, bytes]:
    if len(data) < 56 or data[:8] != b'VST3\x01\x00\x00\x00':
        raise ArturiaPresetError('Invalid VST3 preset header')
    cid = data[8:40].decode('ascii', errors='replace')
    offset = struct.unpack_from('<Q', data, 40)[0]
    if not re.fullmatch('[0-9A-Fa-f]{32}', cid) or offset < 48 or offset + 8 > len(data) or data[offset:offset + 4] != b'List':
        raise ArturiaPresetError('Invalid VST3 chunk list')
    count = struct.unpack_from('<I', data, offset + 4)[0]
    if offset + 8 + 20 * count > len(data):
        raise ArturiaPresetError('Truncated VST3 chunk list')
    chunks = {}
    for i in range(count):
        key, start, size = struct.unpack_from('<4sQQ', data, offset + 8 + 20 * i)
        if key in (b'Comp', b'Cont'):
            if key in chunks or start < 48 or start + size > offset or not size:
                raise ArturiaPresetError('Invalid Arturia component/controller chunk')
            chunks[key] = data[start:start + size]
    if set(chunks) != {b'Comp', b'Cont'}:
        raise ArturiaPresetError('Arturia preset requires component and controller state')
    return cid.upper(), chunks[b'Comp'], chunks[b'Cont']


def _verify(raw: bytes, adapter: Adapter, name: str, params: dict[str, float]) -> dict[str, float]:
    meta, _ = _metadata(raw, adapter)
    if meta['name'] != name or meta['author'] != _AUTHOR:
        raise ArturiaPresetError(f'Arturia host did not preserve the preset name and author: {meta}')
    actual = _values(raw, adapter, params)
    for key, value in params.items():
        if abs(actual[key] - value) >= _TOLERANCE:
            raise ArturiaPresetError(f'Arturia host did not preserve {key}: wanted {value}, got {actual[key]}')
    return actual


def _validate_audio(instrument: str, adapter: Adapter, state: bytes, params: dict[str, float]) -> dict[str, Any]:
    import numpy as np

    try:
        (mono, side, sr), = run_au_render_batch('arturia', [{
            'state_bytes': state, 'events': [(0.05, 0x90, 60, 100), (1.05, 0x80, 60, 0)],
            'total_s': 1.6, 'expected_parameters': {str(adapter.parameters[k].address): v for k, v in params.items()},
        }], arturia_component=(instrument, adapter.au_subtype))
    except AuUnavailableError as exc:
        return {'status': 'unavailable', 'reason': str(exc)}
    except (AuRenderError, subprocess.TimeoutExpired) as exc:
        raise ArturiaPresetError(f'Arturia AU validation failed: {exc}') from exc
    rms = float(np.sqrt(np.mean(mono ** 2 + side ** 2)))
    peak = float(max(np.max(np.abs(mono + side)), np.max(np.abs(mono - side))))
    if not math.isfinite(rms) or not math.isfinite(peak) or rms < 1e-5:
        raise ArturiaPresetError('Arturia AU render was silent or non-finite')
    return {'status': 'ok', 'sample_rate': sr, 'rms': rms, 'peak': peak, 'parameters_verified': len(params)}


def _installed(instrument: str) -> tuple[Path, Path]:
    root = arturia_preset_root()
    if normalize_platform() != 'darwin' or root is None:
        raise ArturiaPresetError('Arturia authoring is currently verified on macOS only')
    bundle = arturia_vst3_bundles(default_vst3_dirs()).get(instrument)
    if bundle is None:
        raise ArturiaPresetError(f'{instrument} VST3 is not installed')
    if bundle['version'] != AUTHORING_VERSIONS[instrument]:
        raise ArturiaPresetError(f'{instrument} {bundle["version"]} is not verified for authoring; expected {AUTHORING_VERSIONS[instrument]}')
    return Path(bundle['path']), root


def _write_preset_bytes(target: Path, blob: bytes, overwrite: bool) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    if overwrite:
        with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as handle:
            temp = Path(handle.name)
            handle.write(blob)
        try:
            os.replace(temp, target)
        finally:
            temp.unlink(missing_ok=True)
    else:
        with target.open('xb') as handle:
            handle.write(blob)


def _unpack_aupreset(raw: bytes) -> bytes:
    try:
        parsed = plistlib.loads(raw)
    except Exception as exc:
        raise ArturiaPresetError(f'Not a valid .aupreset XML plist: {exc}') from exc
    if not isinstance(parsed, dict) or not isinstance(parsed.get('Controller State'), (bytes, bytearray)):
        raise ArturiaPresetError('Arturia .aupreset is missing Controller State')
    return bytes(parsed['Controller State'])


def create_arturia_preset(instrument: str, output_path: str | Path, preset_name: str,
                          params: dict[str, Any], *, source_path: str | Path | None = None,
                          overwrite: bool = False) -> dict[str, Any]:
    """Create from the vendor's neutral init template or edit a prior Pazo preset.

    Writes `.vstpreset` or macOS Audio Unit `.aupreset` (inferred from `output_path`).
    No output is published until a fresh plugin instance has reloaded the state and
    the optional AU host has verified the requested controls and audible output.
    """
    adapter = adapter_for(instrument)
    requested = _normalize_parameters(adapter, params)
    if not isinstance(preset_name, str) or not preset_name.strip() or len(preset_name.encode('utf-8')) > 128 or any(ord(c) < 32 for c in preset_name):
        raise ArturiaPresetError('Preset name must be nonempty UTF-8 (at most 128 bytes, no control characters)')
    target = Path(output_path).expanduser().resolve()
    suffix = target.suffix.lower()
    if suffix not in ('.vstpreset', '.aupreset'):
        raise ArturiaPresetError('Arturia output must be a .vstpreset or .aupreset file')
    if target.exists() and not overwrite:
        raise ArturiaPresetError(f'Output already exists: {target}')
    bundle, root = _installed(instrument)
    if target.is_relative_to(root.resolve()) or target.is_relative_to(root.parent.resolve()):
        raise ArturiaPresetError('Choose an output outside the installed Arturia library')
    source_cid = None
    if source_path is None:
        init = root / instrument / 'Factory/Factory/Default'
        if not init.is_file() or not init.resolve().is_relative_to(root.resolve()):
            raise ArturiaPresetError(f'Installed init template unavailable: {init}')
        initial = init.read_bytes()
        if _metadata(initial, adapter)[0]['name'] != 'Default':
            raise ArturiaPresetError('Installed init template is not the expected Default preset')
        cid, comp, cont = _roundtrip(bundle, initial, initial)
    else:
        src = Path(source_path).expanduser()
        if src.suffix.lower() == '.aupreset':
            state_blob = _unpack_aupreset(src.read_bytes())
            if _metadata(state_blob, adapter)[0]['author'] != _AUTHOR:
                raise ArturiaPresetError('Editing requires a prior Pazo Arturia preset; create from the init template instead')
            cid, comp, cont = _roundtrip(bundle, state_blob, state_blob)
        else:
            source_cid, comp, cont = _unpack_preset(src.read_bytes())
            if _metadata(comp, adapter)[0]['author'] != _AUTHOR or _metadata(cont, adapter)[0]['author'] != _AUTHOR:
                raise ArturiaPresetError('Editing requires a prior Pazo Arturia preset; create from the init template instead')
            cid, comp, cont = _roundtrip(bundle, comp, cont)
            if cid != source_cid:
                raise ArturiaPresetError('Preset class ID does not match the installed plugin')
    comp = _stamp_metadata(comp, adapter, preset_name)
    cont = _stamp_metadata(cont, adapter, preset_name)
    if source_path is None:
        comp = _apply_default_expression(comp, instrument)
        cont = _apply_default_expression(cont, instrument)
    comp = _apply(comp, adapter, requested)
    cont = _apply(cont, adapter, requested)
    new_cid, comp, cont = _roundtrip(bundle, comp, cont)
    if new_cid != cid:
        raise ArturiaPresetError('Plugin class ID changed during authoring')
    _verify(comp, adapter, preset_name, requested)
    _verify(cont, adapter, preset_name, requested)
    blob = pack_vst3_preset(cid, comp, tail=b'', controller_payload=cont)
    saved_cid, saved_comp, saved_cont = _unpack_preset(blob)
    reload_cid, reloaded_comp, reloaded_cont = _roundtrip(bundle, saved_comp, saved_cont)
    if reload_cid != saved_cid:
        raise ArturiaPresetError('Preset class ID failed to reload')
    actual = _verify(reloaded_comp, adapter, preset_name, requested)
    _verify(reloaded_cont, adapter, preset_name, requested)
    audio = _validate_audio(instrument, adapter, saved_comp, actual)
    extra: dict[str, Any] = {'format': 'vstpreset'}
    if suffix == '.aupreset':
        expected_au = {str(adapter.parameters[name].address): value for name, value in actual.items()}
        try:
            au_info = export_aupreset(
                'arturia',
                saved_comp,
                target,
                preset_name=preset_name,
                arturia_component=(instrument, adapter.au_subtype),
                expected_parameters=expected_au,
                overwrite=overwrite,
                verify_reload=True,
            )
        except (AuUnavailableError, AuRenderError) as exc:
            raise ArturiaPresetError(str(exc)) from exc
        extra = {
            'format': 'aupreset',
            'reload_verified': au_info['reload_verified'],
            'preset_folder_hint': au_info['preset_folder_hint'],
        }
    else:
        _write_preset_bytes(target, blob, overwrite)
    return {'ok': True, 'instrument': instrument, 'version': AUTHORING_VERSIONS[instrument],
            'path': str(target), 'name': preset_name, 'author': _AUTHOR, 'class_id': cid,
            'parameters': actual, 'expression': EXPRESSION_PROFILES[instrument],
            'state_verified': True, 'audio': audio, **extra,
            'manifest_instrument': {'plugin': instrument, 'state': str(target)}}


def export_arturia_preset(
    instrument: str,
    output_path: str | Path,
    *,
    preset_id: int | None = None,
    preset_name: str | None = None,
    preset_path: str | Path | None = None,
    overwrite: bool = False,
) -> dict[str, Any]:
    """Export one indexed preset from the local Arturia catalog into a verified `.vstpreset` or `.aupreset`.

    Preserves the source preset's metadata untouched (never stamps Valongo Audio) and
    reloads state in a fresh plugin subprocess before writing.
    """
    if preset_id is None and not (preset_name and preset_name.strip()) and preset_path is None:
        raise ArturiaPresetError('Provide preset_id, preset_name, or preset_path from the Arturia catalog')
    root = arturia_preset_root()
    if normalize_platform() != 'darwin' or root is None:
        raise ArturiaPresetError('Arturia catalog export is currently verified on macOS only')
    target = Path(output_path).expanduser().resolve()
    suffix = target.suffix.lower()
    if suffix not in ('.vstpreset', '.aupreset'):
        raise ArturiaPresetError('Arturia output must be a .vstpreset or .aupreset file')
    if target.exists() and not overwrite:
        raise ArturiaPresetError(f'Output already exists: {target}')
    if target.is_relative_to(root.resolve()) or target.is_relative_to(root.parent.resolve()):
        raise ArturiaPresetError('Choose an output outside the installed Arturia library')
    catalog = read_arturia_catalog(preset_root=root, vst3_dirs=default_vst3_dirs())
    if catalog.warning:
        raise ArturiaPresetError(catalog.warning)
    by_name = {item['name']: item for item in catalog.instruments}
    bundle_info = by_name.get(instrument)
    if bundle_info is None:
        raise ArturiaPresetError(f'{instrument} is not an installed Arturia instrument in the local catalog')
    candidates = [item for item in catalog.presets if item['instrument'] == instrument]
    if preset_id is not None:
        if isinstance(preset_id, bool) or not isinstance(preset_id, int):
            raise ArturiaPresetError('preset_id must be an integer')
        matches = [item for item in candidates if item['id'] == preset_id]
    elif preset_path is not None:
        wanted = Path(preset_path).expanduser().resolve()
        matches = [item for item in candidates if Path(item['path']).resolve() == wanted]
    else:
        wanted_name = str(preset_name).strip().casefold()
        matches = [item for item in candidates if item['name'].casefold() == wanted_name]
    if not matches:
        raise ArturiaPresetError(f'No visible catalog preset matched for {instrument!r}')
    if len(matches) > 1:
        choices = ', '.join(f"id={m['id']} ({m['pack'] or m['origin']})" for m in matches[:8])
        raise ArturiaPresetError(f'Multiple catalog presets named {preset_name!r} in {instrument}: {choices}; pass preset_id')
    entry = matches[0]
    source_file = Path(entry['path']).resolve()
    if not source_file.is_file() or not source_file.is_relative_to(root.resolve()):
        raise ArturiaPresetError(f'Catalog preset file is unavailable: {source_file}')
    raw = source_file.read_bytes()
    bundle = Path(bundle_info['path'])
    cid, comp, cont = _roundtrip(bundle, raw, raw)
    blob = pack_vst3_preset(cid, comp, tail=b'', controller_payload=cont)
    saved_cid, saved_comp, saved_cont = _unpack_preset(blob)
    reload_cid, reloaded_comp, reloaded_cont = _roundtrip(bundle, saved_comp, saved_cont)
    if reload_cid != saved_cid or not reloaded_comp or not reloaded_cont:
        raise ArturiaPresetError('Exported preset failed VST3 reload verification')
    extra: dict[str, Any] = {'format': 'vstpreset'}
    if suffix == '.aupreset':
        try:
            au_info = export_aupreset(
                'arturia',
                saved_comp,
                target,
                preset_name=entry['name'],
                instrument=entry['instrument'],
                overwrite=overwrite,
                verify_reload=True,
            )
        except (AuUnavailableError, AuRenderError) as exc:
            raise ArturiaPresetError(str(exc)) from exc
        extra = {
            'format': 'aupreset',
            'reload_verified': au_info['reload_verified'],
            'preset_folder_hint': au_info['preset_folder_hint'],
        }
    else:
        _write_preset_bytes(target, blob, overwrite)
    return {
        'ok': True,
        'instrument': entry['instrument'],
        'version': bundle_info['version'],
        'path': str(target),
        'source_preset_id': entry['id'],
        'name': entry['name'],
        'pack': entry['pack'],
        'origin': entry['origin'],
        'class_id': cid,
        'state_verified': True,
        'license_status': 'unchecked',
        **extra,
        'manifest_instrument': {'plugin': entry['instrument'], 'state': str(target)},
    }


def describe_arturia_preset(instrument: str, path: str | Path) -> dict[str, Any]:
    adapter = adapter_for(instrument)
    src = Path(path).expanduser()
    raw = src.read_bytes()
    if src.suffix.lower() == '.aupreset':
        comp = _unpack_aupreset(raw)
        metadata, _ = _metadata(comp, adapter)
        return {'ok': True, 'instrument': instrument, 'format': 'aupreset', **metadata,
                'parameters': _values(comp, adapter, adapter.parameters)}
    cid, comp, cont = _unpack_preset(raw)
    metadata, _ = _metadata(comp, adapter)
    _metadata(cont, adapter)
    return {'ok': True, 'instrument': instrument, 'format': 'vstpreset', 'class_id': cid, **metadata,
            'parameters': _values(comp, adapter, adapter.parameters)}
