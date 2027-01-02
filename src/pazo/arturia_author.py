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
from dataclasses import dataclass, replace
from functools import lru_cache
from pathlib import Path
from typing import Any

from .arturia_catalog import AUTHORING_VERSIONS, arturia_preset_root, arturia_vst3_bundles, read_arturia_catalog
from .arturia_effects import EffectControl, EffectRack, effect_rack
from .au_render import AuRenderError, AuUnavailableError, export_aupreset, run_au_render_batch
from .external_plugins import default_vst3_dirs
from .paths import normalize_platform
from .state_packers import pack_vst3_preset


class ArturiaPresetError(ValueError):
    """The requested preset cannot be authored or verified safely."""


@dataclass(frozen=True)
class Parameter:
    field: str
    address: int | None  # None: kept in the preset state only, not published as a plug-in parameter
    steps: int | None = None  # number of normalized intervals for enumerated controls
    positions: tuple[str, ...] | None = None  # names the plug-in does not give


@dataclass(frozen=True)
class Adapter:
    archive_id: int
    au_subtype: str
    parameters: dict[str, Parameter]
    sparse: bool = False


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
        'hpf_cutoff': P('HPF_Cutoff', 20), 'delay_on': P('DelayOn', 22, 1),
        'delay_sync': P('Delay_MidiSync', 23, 1), 'delay_time_synced': P('Delay_DelayTimeSynced', 24, 15),
        'delay_time': P('Delay_DelayTimeMs', 25), 'delay_feedback': P('Delay_Feedback', 26),
        'delay_width': P('Delay_StereoWidth', 27), 'delay_mix': P('Delay_Wet', 28),
        'reverb_on': P('ReverbOn', 29, 1), 'reverb_size': P('Dattorro_E_Size', 30),
        'reverb_decay': P('Dattorro_Decay', 31), 'reverb_damping': P('Dattorro_Damping', 32),
        'reverb_predelay': P('Dattorro_Predelay', 33),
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
        'osc_stereo': P('Osc_Spread_Global_Amount', 26),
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
        'filter1_initial_level': P('VcfEnv1_InitialLevel', 36), 'filter1_attack_level': P('VcfEnv1_AttackLevel', 37),
        'filter1_attack': P('VcfEnv1_Attack', 38), 'filter1_decay': P('VcfEnv1_Decay', 39),
        'filter1_release': P('VcfEnv1_Release', 40),
        'filter2_initial_level': P('VcfEnv2_InitialLevel', 41), 'filter2_attack_level': P('VcfEnv2_AttackLevel', 42),
        'filter2_attack': P('VcfEnv2_Attack', 43), 'filter2_decay': P('VcfEnv2_Decay', 44),
        'filter2_release': P('VcfEnv2_Release', 45), 'vca1_sine': P('VCA1_SineLevel', 47),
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
    'Solina V2': Adapter(12, 'Sol2', {
        'poly_mode': P('Poly Mode', 0, 1),
        'velocity_level': P('Velocity Level', 1), 'velocity_brightness': P('Velocity Brightness', 2),
        'aftertouch_level': P('Aftertouch Level', 3), 'aftertouch_brightness': P('Aftertouch Brightness', 4),
        'lfo_delay': P('LFO Delay', 5), 'lfo_fade': P('LFO Fade', 6),
        'lfo_waveform': P('LFO Waveform', 7, 4), 'lfo_rate': P('LFO Rate', 8),
        'vibrato': P('Vibrato', 12), 'tremolo': P('Tremolo', 13),
        'cutoff': P('VCF Cutoff', 14), 'resonance': P('VCF Resonance', 15),
        'filter_mod_amount': P('VCF Modulation', 16), 'filter_env_amount': P('VCF Envelope', 17),
        'filter_attack': P('VCF Attack', 18), 'filter_release': P('VCF Release', 19),
        'contrabass': P('Contrabass', 25, 1), 'cello': P('Cello', 26, 1),
        'bass_sustain': P('Bass Sustain', 27), 'bass_volume': P('Bass Volume', 28),
        'viola': P('Viola', 29, 1), 'violin': P('Violin', 30, 1),
        'trumpet': P('Trumpet', 31, 1), 'horn': P('Horn', 32, 1), 'humana': P('Humana', 33, 1),
        'sustain': P('Upper Sustain', 34), 'upper_volume': P('Upper Volume', 35),
        'resonator_mode': P('Resonator Mode', 36, 3), 'crescendo': P('Crescendo', 46),
        'ensemble': P('Ensemble On/Off', 47, 1), 'ensemble_stereo': P('Ensemble Stereo', 48, 1),
        'reverb_mix': P('Reverb Mix', 84), 'reverb_model': P('Reverb Model', 85, 23),
        'volume': P('Master Volume', 86), 'mod_amount': P('Mod Amount', 87),
    }),
    'MiniBrute V': Adapter(91, 'MBRT', {
        'sub_waveform': P('MiniBruteVCO_SubOscWave', 0, 1), 'sub_range': P('MiniBruteVCO_SubOscOctave', 1, 1),
        'ultrasaw': P('MiniBruteVCO_UltrasawAmount', 2), 'ultrasaw_rate': P('MiniBruteVCO_UltrasawRate', 3),
        'pulse_width': P('MiniBruteVCO_PulseWidth', 4), 'pw_env_amount': P('MiniBruteVCO_AmtEnvPW', 5),
        'metalizer': P('MiniBruteVCO_Metalizer', 6), 'metalizer_env_amount': P('MiniBruteVCO_AmtEnvMet', 7),
        'sub_level': P('MiniBruteVCO_VolumeSubOsc', 8), 'saw_level': P('MiniBruteVCO_VolumeSaw', 9),
        'square_level': P('MiniBruteVCO_VolumeSquare', 10), 'triangle_level': P('MiniBruteVCO_VolumeTriangle', 11),
        'noise_level': P('MiniBruteVCO_VolumeNoise', 12), 'cutoff': P('Cutoff', 13),
        'resonance': P('MiniBruteVCF_Resonance', 14), 'brute_factor': P('MiniBruteVCF_BruteFactor', 15),
        'filter_env_amount': P('MiniBruteVCF_AmtEnvCutoff', 16), 'filter_keytrack': P('MiniBruteVCF_AmtKbd', 17),
        'filter_mode': P('MiniBruteVCF_Mode', 18, 3), 'filter_velocity_amount': P('FilterEnvs_VelocityAmount', 19),
        'filter_attack': P('FilterEnvs_Attack', 20), 'filter_decay': P('FilterEnvs_Decay', 21),
        'filter_sustain': P('FilterEnvs_Sustain', 22), 'filter_release': P('FilterEnvs_Release', 23),
        'velocity_amount': P('AmpEnvs_VelocityAmount', 24), 'attack': P('AmpEnvs_Attack', 25),
        'decay': P('AmpEnvs_Decay', 26), 'sustain': P('AmpEnvs_Sustain', 27), 'release': P('AmpEnvs_Release', 28),
        'lfo_rate_type': P('LFORateType', 29, 2), 'lfo_rate': P('MiniBruteLFO_RateUnSynced', 30),
        'lfo_waveform': P('MiniBruteLFO_Waveform', 32, 5), 'lfo_pw_metalizer': P('AmtLfoPWMet', 33),
        'lfo_pitch': P('AmtLfoPitch', 34), 'lfo_cutoff': P('AmtLfoCutoff', 35), 'lfo_amp': P('AmtLfoAmp', 36),
        'unison': P('UnisonOn', 37, 1), 'unison_detune': P('Detune', 38), 'vintage': P('VintageAmount', 39),
        'fine': P('FineTune', 40), 'volume': P('Synth_Master_Volume', 41), 'glide': P('Glider_Time', 60),
        'mod_wheel_amount': P('ModAmount', 61),
    }),
    'Memory V': Adapter(109, 'MemV', {
        'volume': P('Synth_Master_Volume', 4), 'lfo_amount': P('LFOAmount', 6),
        'vintage': P('Vintage', 8), 'osc1_octave': P('Osc1Octave', 9, 3),
        'osc1_square': P('Osc1Square', 10, 1), 'osc1_saw': P('Osc1Saw', 11, 1),
        'osc1_triangle': P('Osc1Triangle', 12, 1), 'osc1_pw': P('Osc1PW', 13), 'osc1_level': P('Osc1Level', 14),
        'osc2_octave': P('Osc2Octave', 15, 3), 'osc2_square': P('Osc2Square', 16, 1),
        'osc2_saw': P('Osc2Saw', 17, 1), 'osc2_triangle': P('Osc2Triangle', 18, 1),
        'osc2_pw': P('Osc2PW', 19), 'osc2_level': P('Osc2Level', 20),
        'osc3_octave': P('Osc3Octave', 21, 3), 'osc3_square': P('Osc3Square', 22, 1),
        'osc3_saw': P('Osc3Saw', 23, 1), 'osc3_triangle': P('Osc3Triangle', 24, 1),
        'osc3_pw': P('Osc3PW', 25), 'osc3_level': P('Osc3Level', 26),
        'osc2_freq': P('Osc2Frequency', 27), 'osc3_freq': P('Osc3Frequency', 28),
        'osc_sync_1_3': P('Sync1To3', 29, 1), 'osc_sync_2_1': P('Sync2To1', 30, 1),
        'noise_level': P('Noise', 33), 'cutoff': P('VCF_Cutoff', 46),
        'resonance': P('VCF_Emphasis', 47), 'filter_env_amount': P('VCF_EnvAmount', 48),
        'drive': P('VCF_Drive', 49), 'filter_lfo_amount': P('VCF_LFOModFilterOn', 50, 1),
        'filter_keytrack': P('VCF_KbTrack', 51), 'filter_12db': P('VCF_12dBOn', 53, 1),
        'lfo_waveform': P('Waveform', 57, 4), 'lfo_rate': P('LFORate', 58),
        'modwheel_lfo_amount': P('ModWheelAmount', 63),
        'attack': P('VCAAttack', 64), 'decay': P('VCADecay', 65),
        'sustain': P('VCASustain', 66), 'release': P('VCARelease', 67),
        'filter_attack': P('FiltEnvAttack', 68), 'filter_decay': P('FiltEnvDecay', 69),
        'filter_sustain': P('FiltEnvSustain', 70), 'filter_release': P('FiltEnvRelease', 71),
        'glide': P('Portamento_Time', 72), 'glide_legato': P('Portamento_Legato', 73, 1),
        'unison': P('UnisonOn', 74, 1), 'unison_detune': P('UnisonDetune', 75),
        'stereo_spread': P('UnisonSpread', 76), 'unison_voices': P('UnisonVoices', 77, 4),
        'pan': P('Pan', 80),
    }),
    'Synthx V': Adapter(97, 'STHX', {
        'osc1_octave': P('LayerA_DCO_OctaveOsc1', 4, 4), 'osc2_octave': P('LayerA_DCO_OctaveOsc2', 5, 4),
        'osc1_transpose': P('LayerA_DCO_TransposeOsc1', 6), 'osc2_transpose': P('LayerA_DCO_TransposeOsc2', 7),
        'osc1_waveform': P('LayerA_DCO_WaveformOsc1', 8, 4), 'osc2_waveform': P('LayerA_DCO_WaveformOsc2', 9, 4),
        'osc1_ring_mod': P('LayerA_DCO_RingModOsc1', 10, 1), 'osc2_ring_mod': P('LayerA_DCO_RingModOsc2', 11, 1),
        'osc_sync': P('LayerA_DCO_SyncOsc2', 12, 1),
        'osc1_pulse_width': P('LayerA_DCO_PWOsc1', 13), 'osc2_pulse_width': P('LayerA_DCO_PWOsc2', 14),
        'osc1_level': P('LayerA_DCO_VolumeOsc1', 15), 'osc2_level': P('LayerA_DCO_VolumeOsc2', 16),
        'unison': P('LayerA_UnisonOn', 17, 1), 'unison_detune': P('LayerA_Detune', 18),
        'noise_type': P('LayerA_NoiseGen_NoiseColor', 19, 1), 'noise_level': P('LayerA_NoiseGen_VolumeNoise', 20),
        'cutoff': P('LayerA_Filter_Frequency', 21), 'resonance': P('LayerA_Filter_Resonance', 22),
        'filter_env_amount': P('LayerA_Filter_EnvelopeAmount', 23), 'filter_keytrack': P('LayerA_Filter_KeyboardTracking', 24),
        'filter_mode': P('LayerA_Filter_Mode', 25, 4),
        'filter_attack': P('LayerA_FilterEnvs_Attack', 26), 'filter_decay': P('LayerA_FilterEnvs_Decay', 27),
        'filter_sustain': P('LayerA_FilterEnvs_Sustain', 28), 'filter_release': P('LayerA_FilterEnvs_Release', 29),
        'filter_velocity': P('LayerA_FilterEnvs_VelocityAmount', 30),
        'attack': P('LayerA_AmpEnvs_Attack', 31), 'decay': P('LayerA_AmpEnvs_Decay', 32),
        'sustain': P('LayerA_AmpEnvs_Sustain', 33), 'release': P('LayerA_AmpEnvs_Release', 34),
        'velocity_amount': P('LayerA_AmpEnvs_VelocityAmount', 35),
        'glide': P('LayerA_GlidePortamento_Time', 36), 'chorus_mode': P('LayerA_Chorus_Mode', 41, 3),
        'pan_spread': P('LayerA_Pan_Spread', 42), 'layer_volume': P('LayerA_LayerVolume', 44),
        'lfo_rate': P('LayerA_LFO1_LFO_RateUnSynced', 45), 'lfo_waveform': P('LayerA_LFO1Waveform', 52, 4),
        'master_lfo_rate': P('LFO2_RateUnSynced', 118), 'volume': P('Synth_Master_Volume', 130),
        'vintage': P('Vintage', 132),
    }),
    'Jup-8000 V': Adapter(98, 'JUP8', {
        'volume': P('Synth_Master_Volume', 4), 'osc1_octave': P('OscPair_1_Octave', 6, 4),
        'osc1_coarse': P('OscPair_1_Range', 7, 48), 'osc1_waveform': P('OscPair_1_Waveform', 8, 6),
        'osc1_supersaw_detune': P('OscPair_1_Detune', 9), 'osc1_supersaw_mix': P('OscPair_1_Mix', 10),
        'osc1_noise_cutoff': P('OscPair_1_CutoffFrequency', 13), 'osc1_noise_resonance': P('OscPair_1_Resonance', 14),
        'osc1_feedback_harmonics': P('OscPair_1_Harmonics', 15), 'osc1_feedback_amount': P('OscPair_1_FeedbackAmount', 16),
        'osc1_pulse_width': P('OscPair_1_PW', 17), 'osc1_pwm_depth': P('OscPair_1_PWMDepth', 18),
        'osc1_saw_shape': P('OscPair_1_ShapeSawtooth', 19), 'osc1_tri_shape': P('OscPair_1_ShapeTriangle', 21),
        'osc2_coarse': P('OscPair_2_Range', 23, 96), 'osc2_fine': P('OscPair_2_Fine', 24),
        'osc2_waveform': P('OscPair_2_Waveform', 25, 2), 'osc2_pulse_width': P('OscPair_2_PulseWidth', 26),
        'osc2_pwm_depth': P('OscPair_2_PWMDepth', 27), 'osc_mix': P('OscillatorBalance', 28),
        'osc_sync': P('OscPair_2_SyncOn', 29, 1), 'ring_mod': P('OscPair_Common_RingModulatorOn', 30, 1),
        'cross_mod': P('OscPair_Common_CrossModulationDepth', 31),
        'mod_dest': P('OscPair_Common_LFO1_EnvelopeDestination', 32, 2),
        'mod_lfo_depth': P('OscPair_Common_LFO1_Depth', 33), 'mod_env_depth': P('OscPair_Common_EnvelopeDepth', 34),
        'mod_env_attack': P('OscPair_Common_Attack', 35), 'mod_env_decay': P('OscPair_Common_Decay', 36),
        'glide': P('Glider_Time', 37), 'filter_type': P('Filter_TypeSelector', 38, 2),
        'filter_slope': P('Filter_Slope', 39, 1), 'cutoff': P('Filter_CutoffFrequency', 40),
        'resonance': P('Filter_Resonance', 41), 'filter_keytrack': P('Filter_KeyFollow', 42),
        'filter_env_amount': P('Filter_EnvelopeDepth', 43), 'filter_lfo_amount': P('Filter_LFO1_Depth', 44),
        'filter_velocity': P('Filter_Vel', 45), 'filter_attack': P('FilterEnv_Attack', 46),
        'filter_decay': P('FilterEnv_Decay', 47), 'filter_sustain': P('FilterEnv_Sustain', 48),
        'filter_release': P('FilterEnv_Release', 49), 'pan': P('Amp_Pan', 50),
        'amp_level': P('Amp_Level', 52), 'amp_lfo_amount': P('Amp_LFO1_Depth', 53),
        'amp_velocity': P('Amp_Vel', 54), 'attack': P('AmpEnv_Attack', 55),
        'decay': P('AmpEnv_Decay', 56), 'sustain': P('AmpEnv_Sustain', 57), 'release': P('AmpEnv_Release', 58),
        'lfo_waveform': P('LFO1_Waveform', 59, 3), 'lfo_rate': P('LFO1_RateUnSynced', 60),
        'lfo2_rate': P('LFO2_Rate', 66), 'lfo2_depth': P('LFO2_Depth', 67),
        'lfo2_dest': P('LFO2_DepthSelectDestination', 68, 2), 'bass': P('ToneControl_Bass', 73),
        'treble': P('ToneControl_Treble', 74),
    }),
    'SQ80 V': Adapter(65, 'SQ80', {
        'volume': P('Master_Volume', 0),
        'dco1_octave': P('DCO1_Octave', 1, 6), 'dco1_semi': P('DCO1_Coarse', 2, 24),
        'dco1_fine': P('DCO1_Finetune', 3), 'dco1_wave': P('DCO1_Wave', 4, 74),
        'dco1_transwave_pos': P('DCO1_TranswavePosition', 5),
        'dco2_octave': P('DCO2_Octave', 9, 6), 'dco2_semi': P('DCO2_Coarse', 10, 24),
        'dco2_fine': P('DCO2_Finetune', 11), 'dco2_wave': P('DCO2_Wave', 12, 74),
        'dco2_transwave_pos': P('DCO2_TranswavePosition', 13),
        'dco3_octave': P('DCO3_Octave', 17, 6), 'dco3_semi': P('DCO3_Coarse', 18, 24),
        'dco3_fine': P('DCO3_Finetune', 19), 'dco3_wave': P('DCO3_Wave', 20, 74),
        'dco3_transwave_pos': P('DCO3_TranswavePosition', 21),
        'dco_sync': P('DCO_Sync', 25, 1), 'dco2_am': P('DCO2_Amp_Mod', 26),
        'dco1_on': P('DCA1_Enabled', 28, 1), 'dco1_level': P('DCA1_Volume', 29),
        'dco2_on': P('DCA2_Enabled', 30, 1), 'dco2_level': P('DCA2_Volume', 31),
        'dco3_on': P('DCA3_Enabled', 32, 1), 'dco3_level': P('DCA3_Volume', 33),
        'cutoff': P('CEM_Cutoff', 34), 'resonance': P('CEM_Resonance', 35),
        'filter_keytrack': P('CEM_KeyboardTracking', 36), 'dca4_level': P('CEM_Volume', 37),
        'pan': P('CEM_Pan', 38),
        'env1_attack': P('Env1_SQ80Env_Time1', 43, 63), 'env1_decay': P('Env1_SQ80Env_Time2', 44, 63),
        'env1_sustain': P('Env1_SQ80Env_Level3', 42), 'env1_release': P('Env1_SQ80Env_ReleaseTime', 46, 63),
        'attack': P('Env4_SQ80Env_Time1', 124, 63), 'decay': P('Env4_SQ80Env_Time2', 125, 63),
        'sustain': P('Env4_SQ80Env_Level3', 123), 'release': P('Env4_SQ80Env_ReleaseTime', 127, 63),
        'lfo1_wave': P('LFO1_Wave', 149, 5), 'lfo1_rate': P('LFO1_RateUnSynced', 150),
        'lfo1_amp': P('LFO1_Amp', 154),
        'lfo2_wave': P('LFO2_Wave', 159, 5), 'lfo2_rate': P('LFO2_RateUnSynced', 160),
        'lfo2_amp': P('LFO2_Amp', 164),
        'glide': P('Glider_Time', 179), 'unison_detune': P('Unison_Detune', 190),
        'bus1_level': P('FX_Bus1_Volume', 689), 'bus2_level': P('FX_Bus2_Volume', 690),
        'filter_mod_amount': P('VCF_CutoffAmount1', 743),
        'mono': P('Mono', 829, 1), 'unison': P('Unison_On', 831, 1),
    }),
    'Prophet-VS V': Adapter(75, 'PRVS', {
        'osc_a_coarse': P('WaveOscContainer_OscA_Coarse', 0, 48),
        'osc_a_fine': P('WaveOscContainer_OscA_Fine', 1),
        'osc_a_wave': P('WaveOscContainer_OscA_WaveIndex', 2, 95),
        'osc_b_coarse': P('WaveOscContainer_OscB_Coarse', 3, 48),
        'osc_b_fine': P('WaveOscContainer_OscB_Fine', 4),
        'osc_b_wave': P('WaveOscContainer_OscB_WaveIndex', 5, 95),
        'osc_c_coarse': P('WaveOscContainer_OscC_Coarse', 6, 48),
        'osc_c_fine': P('WaveOscContainer_OscC_Fine', 7),
        'osc_c_wave': P('WaveOscContainer_OscC_WaveIndex', 8, 95),
        'osc_d_coarse': P('WaveOscContainer_OscD_Coarse', 9, 48),
        'osc_d_fine': P('WaveOscContainer_OscD_Fine', 10),
        'osc_d_wave': P('WaveOscContainer_OscD_WaveIndex', 11, 95),
        'joystick_x': P('JoystickAC', 12), 'joystick_y': P('JoystickBD', 13),
        'volume': P('MasterVolume', 14), 'cutoff': P('Cutoff', 15),
        'resonance': P('Resonance', 16), 'filter_env_amount': P('FilterEnvAmount', 17),
        'attack': P('AmpEnv_DADSR_Attack', 25), 'decay': P('AmpEnv_DADSR_Decay', 26),
        'sustain': P('AmpEnv_DADSR_Sustain', 27), 'release': P('AmpEnv_DADSR_Release', 28),
        'filter_attack': P('FilterEnv_DADSR_Attack', 36), 'filter_decay': P('FilterEnv_DADSR_Decay', 37),
        'filter_sustain': P('FilterEnv_DADSR_Sustain', 38), 'filter_release': P('FilterEnv_DADSR_Release', 39),
        'lfo1_wave': P('LFO1_Wave', 45, 5), 'lfo1_rate': P('LFO1_RateUnSynced', 46), 'lfo1_amp': P('LFO1_Amp', 49),
        'lfo2_wave': P('LFO2_Wave', 50, 5), 'lfo2_rate': P('LFO2_RateUnSynced', 51), 'lfo2_amp': P('LFO2_Amp', 54),
        'pan_spread': P('PanSpreadAmount', 66), 'glide': P('HardwareGlideTime', 67),
        'legato': P('LegatoSwitch', 69, 1), 'unison': P('UnisonSwitch', 70, 1),
        'unison_detune': P('WaveOscContainer_UnisonDetune', 71, 6),
        'chorus': P('ChorusOnOff', 72, 1), 'chorus_depth': P('ChorusDepth', 73), 'chorus_rate': P('ChorusRate', 74),
    }),
    'CZ V': Adapter(37, 'CsCz', {
        'volume': P('MasterVolume', 0), 'master_tune': P('MasterTuneCents', 5, 200),
        'octave': P('OctaveShift', 6, 4), 'line_select': P('LineMode', 71, 3),
        'mod_mode': P('ModMode', 72, 2), 'mod_amount': P('ModAmount', 7),
        'polyphony': P('PolyMode', 73, 1), 'unison_detune': P('UnisonDetuneAmount', 19, 100),
        'glide': P('Portamento', 20, 99),
        'osc1_wave_a': P('Osc1_WaveA', 80, 8), 'osc1_wave_b': P('Osc1_WaveB', 81, 8),
        'osc1_dcw': P('Osc1_DCWBase', 8), 'osc1_level': P('Osc1_AMPEGLevel', 9), 'osc1_pan': P('Osc1_Pan', 10),
        'osc2_wave_a': P('Osc2_WaveA', 82, 8), 'osc2_wave_b': P('Osc2_WaveB', 83, 8),
        'osc2_dcw': P('Osc2_DCWBase', 11), 'osc2_level': P('Osc2_AMPEGLevel', 12), 'osc2_pan': P('Osc2_Pan', 13),
        'osc2_octave': P('Line2DetuneOctave', 14, 6), 'osc2_semi': P('Line2DetuneSemi', 15, 22),
        'osc2_fine': P('Line2DetuneFine', 16, 120),
        'noise_level': P('NoiseGenerator_NoiseLevel', 17), 'noise_color': P('NoiseGenerator_NoiseColor', 18),
        'dcw_env_depth': P('Osc1_DCWEGDepth', 46, 200),
        'dcw_attack': P('Osc1_DCWEGADSRAttack', 102), 'dcw_decay': P('Osc1_DCWEGADSRDecay', 104),
        'dcw_sustain': P('Osc1_DCWEGADSRSustain', 105), 'dcw_release': P('Osc1_DCWEGADSRRelease', 106),
        'pitch_env_depth': P('Osc1_PitchEGDepth', 45, 200),
        'pitch_attack': P('Osc1_PitchEGADSRAttack', 96), 'pitch_decay': P('Osc1_PitchEGADSRDecay', 98),
        'pitch_sustain': P('Osc1_PitchEGADSRSustain', 99), 'pitch_release': P('Osc1_PitchEGADSRRelease', 100),
        'attack': P('Osc1_AMPEGADSRAttack', 108), 'decay': P('Osc1_AMPEGADSRDecay', 110),
        'sustain': P('Osc1_AMPEGADSRSustain', 111), 'release': P('Osc1_AMPEGADSRRelease', 112),
        'lfo1_waveform': P('LFO1_Waveform', 89, 5), 'lfo1_rate': P('LFO1_RateUnSynced', 61),
        'lfo2_waveform': P('LFO2_Waveform', 90, 5), 'lfo2_rate': P('LFO2_RateUnSynced', 63),
        'vibrato_waveform': P('VibratoWave', 78, 6), 'vibrato_rate': P('VibratoRate', 25, 99),
        'vibrato_depth': P('VibratoDepth', 27, 99), 'vibrato_delay': P('VibratoDelay', 28, 99),
    }),
    'DX7 V': Adapter(25, 'Dx71', {
        'volume': P('Volume', 936), 'algorithm': P('Algorithm', 2, 31),
        'feedback': P('Feedback', 3), 'dac_resolution': P('DAC Resolution', 481, 1),
        'poly_mode': P('Poly Mode', 472, 1), 'unison_detune': P('Unison Detune', 473),
        'glide_on': P('Porta On/Off', 467, 1), 'glide': P('Porta Time', 471, 99),
        'lfo_waveform': P('LFO 1 Wave', 450, 5), 'lfo_rate': P('LFO 1 Rate', 451, 99),
        'lfo_pmd': P('LFO 1 PMD', 454, 99), 'lfo_amd': P('LFO 1 AMD', 455, 99),
        'op1_waveform': P('Op 1 Osc Wave', 7, 24), 'op1_coarse': P('Op 1 Freq Coarse', 11, 65),
        'op1_fine': P('Op 1 Freq Fine', 12), 'op1_detune': P('Op 1 Detune', 14, 30),
        'op1_level': P('Op 1 Output Level', 22, 99), 'op1_feedback': P('Op 1 Feedback', 21),
        'op1_cutoff': P('Op 1 Filter Cutoff', 18), 'op1_resonance': P('Op 1 Filter Res', 19),
        'op1_eg_mode': P('Op 1 EG Mode', 131, 2), 'op1_attack': P('Op 1 DADSR Attack', 133),
        'op1_decay': P('Op 1 DADSR Decay', 134), 'op1_sustain': P('Op 1 DADSR Sustain', 137),
        'op1_release': P('Op 1 DADSR Release', 135),
        'op2_waveform': P('Op 2 Osc Wave', 28, 24), 'op2_coarse': P('Op 2 Freq Coarse', 32, 65),
        'op2_fine': P('Op 2 Freq Fine', 33), 'op2_detune': P('Op 2 Detune', 35, 30),
        'op2_level': P('Op 2 Output Level', 43, 99), 'op2_feedback': P('Op 2 Feedback', 42),
        'op2_cutoff': P('Op 2 Filter Cutoff', 39), 'op2_resonance': P('Op 2 Filter Res', 40),
        'op2_eg_mode': P('Op 2 EG Mode', 155, 2), 'op2_attack': P('Op 2 DADSR Attack', 157),
        'op2_decay': P('Op 2 DADSR Decay', 158), 'op2_sustain': P('Op 2 DADSR Sustain', 161),
        'op2_release': P('Op 2 DADSR Release', 159),
        'fx_bus1_mix': P('FX Mix 1', 674), 'fx_bus2_mix': P('FX Mix 2', 675),
        'macro1': P('Macro 1', 932), 'macro2': P('Macro 2', 933),
        'macro3': P('Macro 3', 934), 'macro4': P('Macro 4', 935),
    }),
    'Matrix-12 V2': Adapter(13, 'Mat2', {
        'volume': P('master_volume', 0), 'fine': P('master_fine_tune', 1),
        'vibrato_speed': P('Vibrato_Speed', 2), 'vibrato_amp': P('Vibrato_Amp', 7),
        'osc1_freq': P('Voice1_Osc1_Freq', 112, 63), 'osc1_detune': P('Voice1_Osc1_Detune', 113),
        'osc1_pulse_width': P('Voice1_Osc1_PW', 114), 'osc1_level': P('Voice1_Osc1_Volume', 115),
        'osc1_pulse': P('Voice1_Osc1_Pulse', 116, 1), 'osc1_saw': P('Voice1_Osc1_Saw', 117, 1),
        'osc1_tri': P('Voice1_Osc1_Tri', 118, 1), 'osc1_noise': P('Voice1_Osc1_Noise', 119, 1),
        'osc2_freq': P('Voice1_Osc2_Freq', 124, 63), 'osc2_detune': P('Voice1_Osc2_Detune', 125),
        'osc2_pulse_width': P('Voice1_Osc2_PW', 126), 'osc2_level': P('Voice1_Osc2_Volume', 127),
        'osc2_pulse': P('Voice1_Osc2_Pulse', 128, 1), 'osc2_saw': P('Voice1_Osc2_Saw', 129, 1),
        'osc2_tri': P('Voice1_Osc2_Tri', 130, 1), 'osc2_noise': P('Voice1_Osc2_Noise', 131, 1),
        'osc2_sync': P('Voice1_Osc2_Sync', 136, 1), 'fm_amount': P('Voice1_FM_Amt', 137),
        'glide': P('Voice1_Lag_Rate', 140), 'cutoff': P('Voice1_Filter_Freq', 144),
        'resonance': P('Voice1_Filter_Res', 145), 'filter_mode': P('Voice1_Filter_Mode', 146, 14),
        'filter_keytrack': P('Voice1_Filter_Keyboard', 151, 1),
        'env1_attack': P('Voice1_Env1_Attack', 154), 'env1_decay': P('Voice1_Env1_Decay', 155),
        'env1_sustain': P('Voice1_Env1_Sustain', 156), 'env1_release': P('Voice1_Env1_Release', 157),
        'attack': P('Voice1_Env2_Attack', 167), 'decay': P('Voice1_Env2_Decay', 168),
        'sustain': P('Voice1_Env2_Sustain', 169), 'release': P('Voice1_Env2_Release', 170),
        'lfo1_rate': P('Voice1_LFO1_Speed', 236), 'lfo1_waveform': P('Voice1_LFO1_Wave', 237, 6),
        'lfo2_rate': P('Voice1_LFO2_Speed', 245), 'lfo2_waveform': P('Voice1_LFO2_Wave', 246, 6),
    }, sparse=True),
}
for _instrument, _adapter in ADAPTERS.items():
    if (_rack := effect_rack(_instrument)) is not None:
        _adapter.parameters.update({name: P(c.field, c.address, c.steps, c.positions)
                                    for name, c in _rack.controls.items()})

# `wired`: audible in a preset made from Default. `only`: the condition it needs.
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
        'cc77': {'name': 'Movement', 'target': 'Rise (direct)', 'wired': False},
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
        'cc77': {'name': 'Movement', 'target': 'LFO rate (audible when the LFO modulates something)', 'wired': False},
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
        'cc77': {'name': 'Movement', 'target': 'Function 1 rate (audible when Function 1 modulates something)', 'wired': False},
        'cc1': {'name': 'Mod Wheel', 'target': 'vibrato (default)', 'wired': True},
    },
    'SEM V3': {
        'casal_profile': 'arturia',
        'cc74': {'name': 'Brightness', 'target': 'VCF cutoff (Macro 1 wired)', 'wired': True},
        'cc71': {'name': 'Timbre', 'target': 'VCF resonance (Macro 2 wired)', 'wired': True},
        'cc77': {'name': 'Movement', 'target': 'VCF LP/Notch/HP morph (Macro 4 wired)', 'wired': True},
        'cc1': {'name': 'Mod Wheel', 'target': 'VCF cutoff sweep (ModWheel wired)', 'wired': True},
    },
    'Solina V2': {
        'casal_profile': 'arturia',
        'cc74': {'name': 'Brightness', 'target': 'VCF cutoff (direct & Macro 1 synced)', 'wired': True, 'only': 'on low notes: the filter shapes the bass section'},
        'cc71': {'name': 'Timbre', 'target': 'VCF resonance (direct & Macro 2 synced)', 'wired': True, 'only': 'on low notes: the filter shapes the bass section'},
        'cc77': {'name': 'Movement', 'target': 'vibrato control (direct)', 'wired': False},
        'cc1': {'name': 'Mod Wheel', 'target': 'vibrato / filter modulation (default)', 'wired': True},
    },
    'MiniBrute V': {
        'casal_profile': 'arturia',
        'cc74': {'name': 'Brightness', 'target': 'cutoff (direct & Macro 1 synced)', 'wired': True},
        'cc71': {'name': 'Timbre', 'target': 'resonance (direct & Macro 2 synced)', 'wired': True},
        'cc77': {'name': 'Movement', 'target': 'filter envelope amount (Macro 4)', 'wired': True},
        'cc1': {'name': 'Mod Wheel', 'target': 'LFO / pitch / filter modulation (default)', 'wired': True},
    },
    'Memory V': {
        'casal_profile': 'arturia',
        'cc74': {'name': 'Brightness', 'target': 'VCF cutoff (direct & Macro 1 synced)', 'wired': True},
        'cc71': {'name': 'Timbre', 'target': 'VCF emphasis / resonance (direct & Macro 2 synced)', 'wired': True},
        'cc77': {'name': 'Movement', 'target': 'LFO modulation amount (Macro 4)', 'wired': True},
        'cc1': {'name': 'Mod Wheel', 'target': 'LFO modulation amount (default)', 'wired': True},
    },
    'Synthx V': {
        'casal_profile': 'arturia',
        'cc74': {'name': 'Brightness', 'target': 'Layer A filter frequency (direct & Macro 1 synced)', 'wired': True},
        'cc71': {'name': 'Timbre', 'target': 'Layer A filter resonance (direct & Macro 2 synced)', 'wired': True},
        'cc77': {'name': 'Movement', 'target': 'pitch and tone modulation (Macro 4)', 'wired': True},
        'cc1': {'name': 'Mod Wheel', 'target': 'LFO modulation (default)', 'wired': True},
    },
    'Jup-8000 V': {
        'casal_profile': 'arturia',
        'cc74': {'name': 'Brightness', 'target': 'filter cutoff (Macro 1 wired)', 'wired': True},
        'cc71': {'name': 'Timbre', 'target': 'filter resonance (Macro 2 wired)', 'wired': True},
        'cc77': {'name': 'Movement', 'target': 'Macro 4 (no destination)', 'wired': False},
        'cc1': {'name': 'Mod Wheel', 'target': 'LFO1 / modulation (default)', 'wired': True},
    },
    'SQ80 V': {
        'casal_profile': 'arturia',
        'cc74': {'name': 'Brightness', 'target': 'CEM filter cutoff (direct & Macro 1 synced)', 'wired': True},
        'cc71': {'name': 'Timbre', 'target': 'CEM filter resonance (direct & Macro 2 synced)', 'wired': True},
        'cc77': {'name': 'Movement', 'target': 'LFO 1 synced rate (audible when LFO 1 modulates something)', 'wired': False},
        'cc1': {'name': 'Mod Wheel', 'target': 'LFO / vibrato modulation (default)', 'wired': True},
    },
    'Prophet-VS V': {
        'casal_profile': 'arturia',
        'cc74': {'name': 'Brightness', 'target': 'filter cutoff (direct & Macro 1 synced)', 'wired': True},
        'cc71': {'name': 'Timbre', 'target': 'filter resonance (direct & Macro 2 synced)', 'wired': True},
        'cc77': {'name': 'Movement', 'target': 'LFO 1 amount / vibrato (direct)', 'wired': True},
        'cc1': {'name': 'Mod Wheel', 'target': 'LFO / vector modulation (default)', 'wired': True},
    },
    'CZ V': {
        'casal_profile': 'arturia',
        'cc74': {'name': 'Brightness', 'target': 'Line 1 DCW (direct)', 'wired': True, 'only': 'when line_select plays line 1 (0, 2/3 or 1)'},
        'cc71': {'name': 'Timbre', 'target': 'Line 2 DCW (direct)', 'wired': True, 'only': 'when line_select plays line 2 (1/3 or 2/3); Default plays line 1'},
        'cc77': {'name': 'Movement', 'target': 'LFO 2 rate (audible when LFO 2 modulates something)', 'wired': False},
        'cc1': {'name': 'Mod Wheel', 'target': 'vibrato / LFO modulation (default)', 'wired': True},
    },
    'DX7 V': {
        'casal_profile': 'arturia',
        'cc74': {'name': 'Brightness', 'target': 'not assigned in the plug-in Default MIDI map', 'wired': False},
        'cc71': {'name': 'Timbre', 'target': 'not assigned in the plug-in Default MIDI map', 'wired': False},
        'cc77': {'name': 'Movement', 'target': 'LFO 1 pitch modulation depth / vibrato (direct)', 'wired': True},
        'cc1': {'name': 'Mod Wheel', 'target': 'LFO pitch/amp modulation (default)', 'wired': True},
    },
    'Matrix-12 V2': {
        'casal_profile': 'arturia',
        'cc74': {'name': 'Brightness', 'target': 'Voice 1 filter frequency (direct & Macro 1 synced)', 'wired': True},
        'cc71': {'name': 'Timbre', 'target': 'Voice 1 filter resonance (direct & Macro 2 synced)', 'wired': True},
        'cc77': {'name': 'Movement', 'target': 'LFO 1 amount (audible when LFO 1 modulates something)', 'wired': False},
        'cc1': {'name': 'Mod Wheel', 'target': 'vibrato / modulation matrix (default)', 'wired': True},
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


_LINEAR_DISPLAY = [0.0, 0.25, 0.5, 0.75, 1.0]


def _number(text: str) -> float | None:
    try:
        return float(text)
    except ValueError:
        return None


def _compact_positions(names: list[str]) -> list[str] | str:
    """A long run of evenly spaced whole numbers as one phrase; any other list as it is."""
    numbers = [_number(name) for name in names]
    if len(names) > 8 and all(n is not None and n == int(n) for n in numbers):
        gaps = {b - a for a, b in zip(numbers, numbers[1:])}
        if len(gaps) == 1:
            return f'{names[0]} to {names[-1]} in steps of {abs(int(gaps.pop()))}'
    return names


def _parameter_details(parameter: Parameter, facts: dict[str, Any]) -> dict[str, Any]:
    row: dict[str, Any] = {'label': facts['label'], 'default': round(facts['value'], 4)}
    if facts['unit']:
        row['unit'] = facts['unit']
    if parameter.positions:
        row['positions'] = list(parameter.positions)
    elif parameter.steps:
        row['positions'] = _compact_positions(facts['text'])
    elif facts['unit'] or [_number(text) for text in facts['text']] != _LINEAR_DISPLAY:
        row['display'] = facts['text']
    return row


def _parameter_facts(bundle: str, state: bytes, adapter: Adapter) -> tuple[dict[str, Any], bytes]:
    """What the plug-in says of every mapped control with `state` loaded, by parameter id, and the state it saves."""
    with tempfile.TemporaryDirectory(prefix='pazo-arturia-') as td:
        request, preset, output = Path(td) / 'request.json', Path(td) / 'state', Path(td) / 'parameters.json'
        request.write_text(json.dumps({str(p.address): p.steps for p in adapter.parameters.values() if p.address is not None}),
                           encoding='utf-8')
        preset.write_bytes(state)
        _run_vst3_host('--parameters', bundle, preset, request, output)
        return json.loads(output.read_text(encoding='utf-8')), output.with_suffix('.state').read_bytes()


@lru_cache(maxsize=None)
def _installed_parameter_facts(instrument: str, bundle: str, init: str, version: str) -> dict[str, Any]:
    """Ask the installed plug-in, once per process and version, for the facts of every mapped control."""
    return _parameter_facts(bundle, Path(init).read_bytes(), _installed_adapter(instrument, bundle, init, version))[0]


_LINK_TOLERANCE = 0.001
_MIN_COMPATIBLE = 0.75
# Effect modules the plug-ins save without offering them, next to the ones Pazo maps.
_IDLE_MODULES = {'Dry', 'MultiDisto'}
_EFFECT_MODULE = re.compile(rb'(?<!\S)\d+ FX\d_([A-Za-z0-9]+)_')


@lru_cache(maxsize=None)
def _installed_adapter(instrument: str, bundle: str, init: str, version: str) -> Adapter:
    """The adapter for the installed version, asked once per process.

    The verified version uses it as it is. In any other, only the controls that answer stay: each gets its own value in
    the preset, and the plug-in must show it at the expected parameter. Switches take the positions the plug-in reports.
    """
    known = adapter_for(instrument)
    if version == AUTHORING_VERSIONS[instrument]:
        return known
    if not Path(init).is_file():
        raise ArturiaPresetError(f'Installed init template unavailable: {init}')
    initial = Path(init).read_bytes()
    _metadata(initial, known)
    facts, state = _parameter_facts(bundle, initial, known)
    usable: dict[str, Parameter] = {}
    for name, parameter in known.parameters.items():
        found = len(_find_parameter_matches(state, parameter.field))
        if found != 1 and not (known.sparse and not found):
            continue
        if parameter.address is not None:
            reported = facts.get(str(parameter.address))
            if reported is None:
                continue
            if reported['steps'] and reported['steps'] != parameter.steps:
                parameter = replace(parameter, steps=reported['steps'], positions=None)
        usable[name] = parameter
    for turn in range(2):
        adapter = replace(known, parameters=usable)
        wanted = {name: (index + turn) % (p.steps + 1) / p.steps if p.steps else ((index * 37 + turn * 53) % 997 + 1) / 999
                  for index, (name, p) in enumerate(usable.items())}
        facts, saved = _parameter_facts(bundle, _apply(state, adapter, wanted), adapter)
        kept = _values(saved, adapter, [name for name, p in usable.items() if p.address is None])
        shown = {name: kept.get(name) if p.address is None else facts.get(str(p.address), {}).get('value')
                 for name, p in usable.items()}
        usable = {name: p for name, p in usable.items()
                  if shown[name] is not None and abs(shown[name] - wanted[name]) < _LINK_TOLERANCE}
    rack = effect_rack(instrument)
    effects = rack.controls if rack else {}
    own = [name for name in known.parameters if name not in effects]
    if sum(name in usable for name in own) < _MIN_COMPATIBLE * len(own):
        raise ArturiaPresetError(f'{instrument} {version} is too different from the versions Pazo knows to create presets for it')
    if rack and not _same_effects(rack, state, usable):
        # The plug-in does not name the loaded effect: with another set, a position could load a different one.
        usable = {name: p for name, p in usable.items() if p.address is not None or not _picks_effect(effects.get(name))}
    return replace(known, parameters=usable)


def _picks_effect(control: EffectControl | None) -> bool:
    return control is not None and not control.effect and control.setting == 'type'


def _same_effects(rack: EffectRack, state: bytes, usable: dict[str, Parameter]) -> bool:
    mapped = {name for model in ADAPTERS.values() for p in model.parameters.values()
              for name in _EFFECT_MODULE.findall(b'0 ' + p.field.encode('ascii'))}
    if {name.decode('ascii') for name in set(_EFFECT_MODULE.findall(state)) - mapped} - _IDLE_MODULES:
        return False
    expected = {(c.slot, c.effect) for c in rack.controls.values() if c.effect}
    return expected == {(c.slot, c.effect) for name, c in rack.controls.items() if c.effect and name in usable}


def _rack_in_use(instrument: str, adapter: Adapter) -> EffectRack | None:
    """The effects of a synth, when the installed version loads them by the positions Pazo knows."""
    rack = effect_rack(instrument)
    known = adapter_for(instrument).parameters
    if rack and all(adapter.parameters.get(name) == known[name] for name, c in rack.controls.items() if _picks_effect(c)):
        return rack
    return None


def _effects_overview(rack: EffectRack | None, initial: dict[str, float]) -> dict[str, Any] | None:
    """Slots, what each can load and the settings of every effect, without a row for each of them."""
    if rack is None:
        return None
    settings: dict[str, list[str]] = {}
    for control in rack.controls.values():
        if control.effect and control.setting not in settings.setdefault(control.effect, []):
            settings[control.effect].append(control.setting)
    first = next(iter(settings), None)
    reading = ('fx<slot>_type picks the effect, by its position in the list; slots after the first take the same names '
               'and are not repeated under parameters.')
    if 'fx1_on' in rack.controls:
        reading += ' fx<slot>_on must be 1.'
    if 'fx1_bypass' in rack.controls:
        reading += ' fx<slot>_bypass must be 0.'
    if 'fx1_send' in rack.controls:
        reading += ' With fx<slot>_send at 1 (send instead of insert), fx<slot>_send_level feeds the effect.'
    if 'fx1_mix' in rack.controls or 'mix' in settings.get(first or '', []):
        name = 'fx<slot>_mix' if 'fx1_mix' in rack.controls else 'fx<slot>_<effect>_mix'
        reading += f' Raise {name}: it is the dry/wet, and at 0 the effect is not heard.'
    if first:
        reading += (f' Settings are fx<slot>_<effect>_<setting>: search="fx1_{first}" shows their units and positions. '
                    'A setting does nothing unless its effect is loaded.')
    overview: dict[str, Any] = {'slots': len(rack.types), 'reading': reading, 'settings': settings}
    if len(set(rack.types)) > 1:
        overview['types'] = {f'fx{slot}': list(types) for slot, types in enumerate(rack.types, 1)}
    loaded = {}
    for slot, types in enumerate(rack.types, 1):
        if (value := initial.get(f'fx{slot}_type')) is not None:
            loaded[f'fx{slot}'] = types[round(value * (len(types) - 1))]
    if loaded:
        overview['loaded_in_default'] = loaded
    return overview


def _effect_warnings(rack: EffectRack | None, requested: dict[str, float], state: dict[str, float]) -> list[str]:
    """Effect settings that were written but cannot be heard: wrong effect loaded, slot off or fully dry."""
    if rack is None:
        return []
    warnings = []
    for slot, types in enumerate(rack.types, 1):
        touched = [rack.controls[name] for name in requested if name in rack.controls and rack.controls[name].slot == slot]
        if not touched:
            continue
        loaded = types[round(state.get(f'fx{slot}_type', 0.0) * (len(types) - 1))]
        for effect in dict.fromkeys(c.effect for c in touched if c.effect and c.effect != loaded):
            warnings.append(f'fx{slot}_{effect}_* does nothing: fx{slot}_type loads {loaded}')
        if loaded == 'none' or not any(value for name, value in requested.items() if name.startswith(f'fx{slot}_')):
            continue
        for switch, heard in ((f'fx{slot}_on', 1), (f'fx{slot}_bypass', 0)):
            if switch in rack.controls and state.get(switch, heard) != heard:
                warnings.append(f'fx{slot} ({loaded}) is off: set {switch} to {heard}')
        if state.get(f'fx{slot}_send') and not state.get(f'fx{slot}_send_level', 1.0):
            warnings.append(f'fx{slot} ({loaded}) is not heard: it is a send and fx{slot}_send_level is 0')
        mix = next((m for m in (f'fx{slot}_mix', f'fx{slot}_{loaded}_mix') if m in rack.controls), None)
        if mix and not state.get(mix, 1.0):
            warnings.append(f'fx{slot} ({loaded}) is not heard: {mix} is 0')
    return warnings


def _hidden_effect(instrument: str, name: str, search: str) -> bool:
    """Effect rows that `effects` already describes: all but slot 1's own, and the other slots of a general search."""
    rack = effect_rack(instrument)
    control = rack.controls.get(name) if rack else None
    if control is None:
        return False
    return control.slot > 1 and 'fx' not in search.casefold() or bool(control.effect) and not search


def list_arturia_parameters(instrument: str, *, search: str = '') -> dict[str, Any]:
    """Controls Pazo can set. With the synth installed, the plug-in adds their real meaning."""
    adapter = adapter_for(instrument)
    facts: dict[str, Any] = {}
    initial: dict[str, float] = {}
    installed = None
    try:
        bundle, root, installed = _installed(instrument)
        init = root / instrument / 'Factory/Factory/Default'
        if not init.is_file():
            raise ArturiaPresetError(f'Installed init template unavailable: {init}')
        adapter = _installed_adapter(instrument, str(bundle), str(init), installed)
        facts = _installed_parameter_facts(instrument, str(bundle), str(init), installed)
        raw = init.read_bytes()
        initial = {name: float(found[0][1]) for name, parameter in adapter.parameters.items() if parameter.address is None
                   and len(found := _find_parameter_matches(raw, parameter.field)) == 1}
        details = {'status': 'ok', 'source': 'installed plug-in',
                   'reading': "default: value in the Default preset. positions: names of a switch's positions in order; "
                              'position k is the value k / intervals. display: what the plug-in shows at 0, 0.25, 0.5, '
                              '0.75 and 1, in unit; without display the scale is 0 to 1.'}
    except ArturiaPresetError as exc:
        details = {'status': 'unavailable', 'reason': str(exc)}
    parameters = {}
    for name, parameter in adapter.parameters.items():
        row = {'range': [0, 1], **({'intervals': parameter.steps} if parameter.steps else {})}
        found = facts.get(str(parameter.address))
        if found:
            row |= _parameter_details(parameter, found)
        elif parameter.positions:
            row |= {'label': name.replace('_', ' '), 'positions': list(parameter.positions)}
            if name in initial:
                row['default'] = round(initial[name], 4)
        if _hidden_effect(instrument, name, search):
            continue
        if search.casefold() in f"{name} {row.get('label', '')}".casefold():
            parameters[name] = row
    effects = None if search else _effects_overview(_rack_in_use(instrument, adapter), initial)
    return {'ok': True, 'instrument': instrument, **({'version': installed} if installed else {}),
            'expression': EXPRESSION_PROFILES[instrument], 'details': details,
            **({'effects': effects} if effects else {}), 'parameters': parameters}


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


def _find_parameter_matches(raw: bytes, field: str) -> list[re.Match[bytes]]:
    key = field.encode('ascii')
    literal = str(len(key)).encode() + b' ' + key + b' '
    pattern = re.compile(rb'(?<!\S)' + re.escape(literal) + rb'(' + _NUMBER + rb')(?=\s|$)')
    found, position = [], raw.find(literal)
    while position >= 0:  # a literal search first: archives reach megabytes and a synth has hundreds of fields
        if match := pattern.match(raw, position):
            found.append(match)
        position = raw.find(literal, position + 1)
    return found


def _parameter_match(raw: bytes, field: str) -> re.Match[bytes]:
    matches = _find_parameter_matches(raw, field)
    if len(matches) != 1:
        raise ArturiaPresetError(f'Expected exactly one numeric archive field {field!r}; found {len(matches)}')
    return matches[0]


def _values(raw: bytes, adapter: Adapter, names) -> dict[str, float]:
    values: dict[str, float] = {}
    for name in names:
        field = adapter.parameters[name].field
        matches = _find_parameter_matches(raw, field)
        if len(matches) == 1:
            values[name] = float(matches[0].group(1))
        elif len(matches) == 0 and adapter.sparse:
            continue
        else:
            raise ArturiaPresetError(f'Expected exactly one numeric archive field {field!r}; found {len(matches)}')
    return values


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
# Macros without a destination in Default: a route from rest (0) that only adds, so the sound at rest stays.
_MATRIX_EXPRESSION: dict[str, dict[str, float]] = {
    'SEM V3': {
        'Modulations_VCF Cutoff_Macro 1_Amount': 0.9,
        'Modulations_VCF Res_Macro 2_Amount': 0.9,
        'Modulations_VCF Filter_Macro 4_Amount': 0.85,
        'Modulations_VCF Cutoff_Modulation Wheel_Amount': 0.85,
    },
    'Jup-8000 V': {
        'Modulations_Filter_Cutoff_Macro 1_Amount': 0.9,
        'Modulations_Filter_Resonance_Macro 2_Amount': 0.9,
    },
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
    if instrument in _MATRIX_EXPRESSION:
        header = _SEM_MAP_HEADER.search(raw)
        dst_matches = list(_SEM_MOD_DST.finditer(raw))
        if header is not None and dst_matches:
            added = 0
            chunk = b''
            for key, val in sorted(_MATRIX_EXPRESSION[instrument].items()):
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
    edited_by_addr = {adapter.parameters[name].address: value for name, value in params.items()
                      if adapter.parameters[name].address is not None}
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
        if name.endswith('_type') and (names := adapter.parameters[name].positions) \
                and names[round(value * (len(names) - 1))] == 'trance_gate':
            # SEM V3 and Jup-8000 V start with every step off, which mutes the synth; the other racks start with all on.
            steps = f'FX{name[2]}_TranceGate_GateSequencer_Steps 32 '.encode('ascii')
            raw = raw.replace(steps + bytes(32), steps + b'\x01' * 32)
    inserted = 0
    insert_chunks: list[bytes] = []
    for name, value in params.items():
        field = adapter.parameters[name].field
        matches = _find_parameter_matches(raw, field)
        if len(matches) == 1:
            start, end = matches[0].span(1)
            raw = raw[:start] + format(value, '.9g').encode('ascii') + raw[end:]
        elif len(matches) == 0 and adapter.sparse:
            key = field.encode('ascii')
            insert_chunks.append(f' {len(key)} {field} {format(value, ".9g")}'.encode('ascii'))
            inserted += 1
        else:
            raise ArturiaPresetError(f'Expected exactly one numeric archive field {field!r}; found {len(matches)}')
    if inserted:
        marker_match = re.search(rb' \d+ 0 (?:18 MidiControllerName|14 __HW_Mapped__0)', raw)
        header = _SEM_MAP_HEADER.search(raw)
        if marker_match is None or header is None:
            raise ArturiaPresetError('Sparse Arturia archive is missing map header or __HW_Mapped__0 marker')
        marker_pos = marker_match.start()
        raw = raw[:marker_pos] + b''.join(insert_chunks) + raw[marker_pos:]
        header = _SEM_MAP_HEADER.search(raw)
        assert header is not None
        raw = raw[:header.start(1)] + str(int(header.group(1)) + inserted).encode('ascii') + raw[header.end(1):]
    return raw


def _run_vst3_host(*arguments: str | Path) -> None:
    try:
        proc = subprocess.run([sys.executable, str(Path(__file__).with_name('_arturia_vst3.py')), *map(str, arguments)],
                              capture_output=True, text=True, errors='replace', timeout=60,
                              creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ArturiaPresetError(f'Arturia VST3 state host unavailable: {exc}') from exc
    if proc.returncode != 0:
        raise ArturiaPresetError(f'Arturia VST3 host failed (exit {proc.returncode}): {(proc.stderr or proc.stdout)[-500:]}')


def _roundtrip(bundle: Path, comp: bytes, cont: bytes) -> tuple[str, bytes, bytes]:
    with tempfile.TemporaryDirectory(prefix='pazo-arturia-') as td:
        root = Path(td)
        (root / 'input-comp').write_bytes(comp)
        (root / 'input-cont').write_bytes(cont)
        _run_vst3_host(bundle, root / 'input-comp', root / 'input-cont', root)
        try:
            cid = json.loads((root / 'info.json').read_text())['class_id']
            return cid, (root / 'component').read_bytes(), (root / 'controller').read_bytes()
        except (OSError, KeyError) as exc:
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
        if key not in actual:
            if adapter.sparse:
                continue
            raise ArturiaPresetError(f'Arturia host omitted {key}')
        if abs(actual[key] - value) >= _TOLERANCE:
            raise ArturiaPresetError(f'Arturia host did not preserve {key}: wanted {value}, got {actual[key]}')
    return actual


def _published(adapter: Adapter, params: dict[str, float]) -> dict[str, float]:
    """Requested values by plug-in parameter id; settings that live only in the state are checked there."""
    return {str(adapter.parameters[name].address): value for name, value in params.items()
            if adapter.parameters[name].address is not None}


def _validate_audio(instrument: str, adapter: Adapter, state: bytes, params: dict[str, float]) -> dict[str, Any]:
    if normalize_platform() != 'darwin':
        return {'status': 'unavailable', 'reason': 'Offline AU audio validation is macOS-only'}
    import numpy as np

    expected = _published(adapter, params)
    try:
        (mono, side, sr), = run_au_render_batch('arturia', [{
            'state_bytes': state, 'events': [(0.05, 0x90, 60, 100), (1.05, 0x80, 60, 0)],
            'total_s': 1.6, 'expected_parameters': expected,
        }], arturia_component=(instrument, adapter.au_subtype))
    except AuUnavailableError as exc:
        return {'status': 'unavailable', 'reason': str(exc)}
    except (AuRenderError, subprocess.TimeoutExpired) as exc:
        raise ArturiaPresetError(f'Arturia AU validation failed: {exc}') from exc
    rms = float(np.sqrt(np.mean(mono ** 2 + side ** 2)))
    peak = float(max(np.max(np.abs(mono + side)), np.max(np.abs(mono - side))))
    if not math.isfinite(rms) or not math.isfinite(peak) or rms < 1e-5:
        raise ArturiaPresetError('Arturia AU render was silent or non-finite')
    return {'status': 'ok', 'sample_rate': sr, 'rms': rms, 'peak': peak, 'parameters_verified': len(expected)}


_AUPRESET_ELSEWHERE = '.aupreset is a macOS Audio Unit format; use a .vstpreset output on this system'


def _installed(instrument: str) -> tuple[Path, Path, str]:
    plat = normalize_platform()
    root = arturia_preset_root(platform_name=plat)
    if plat not in ('darwin', 'win32') or root is None:
        raise ArturiaPresetError('Arturia authoring is supported on macOS and Windows only')
    bundle = arturia_vst3_bundles(default_vst3_dirs(platform_name=plat), platform_name=plat).get(instrument)
    if bundle is None:
        raise ArturiaPresetError(f'{instrument} VST3 is not installed')
    return Path(bundle['path']), root, str(bundle['version'])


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

    Writes `.vstpreset` (macOS and Windows) or Audio Unit `.aupreset` (macOS), inferred from `output_path`.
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
    if suffix == '.aupreset' and normalize_platform() != 'darwin':
        raise ArturiaPresetError(_AUPRESET_ELSEWHERE)
    if target.exists() and not overwrite:
        raise ArturiaPresetError(f'Output already exists: {target}')
    bundle, root, version = _installed(instrument)
    if target.is_relative_to(root.resolve()) or target.is_relative_to(root.parent.resolve()):
        raise ArturiaPresetError('Choose an output outside the installed Arturia library')
    init = root / instrument / 'Factory/Factory/Default'
    adapter = _installed_adapter(instrument, str(bundle), str(init), version)
    if absent := [name for name in requested if name not in adapter.parameters]:
        raise ArturiaPresetError(f'{instrument} {version} does not have {", ".join(absent)}; use list_arturia_parameters')
    requested = _normalize_parameters(adapter, params)
    source_cid = None
    if source_path is None:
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
    audio = _validate_audio(instrument, adapter, saved_comp, requested)
    extra: dict[str, Any] = {'format': 'vstpreset'}
    if suffix == '.aupreset':
        expected_au = _published(adapter, requested)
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
    rack = _rack_in_use(instrument, adapter)
    slots = [n for n, c in rack.controls.items() if not c.effect or c.setting == 'mix'] if rack else []
    warnings = _effect_warnings(rack, requested, _values(reloaded_comp, adapter, [n for n in slots if n in adapter.parameters]))
    if warnings:
        extra['warnings'] = warnings
    return {'ok': True, 'instrument': instrument, 'version': version,
            'path': str(target), 'name': preset_name, 'author': _AUTHOR, 'class_id': cid,
            'parameters': actual, 'expression': EXPRESSION_PROFILES[instrument],
            'state_verified': True, 'audio': audio, **extra}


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
    plat = normalize_platform()
    root = arturia_preset_root(platform_name=plat)
    if plat not in ('darwin', 'win32') or root is None:
        raise ArturiaPresetError('Arturia catalog export is supported on macOS and Windows only')
    target = Path(output_path).expanduser().resolve()
    suffix = target.suffix.lower()
    if suffix not in ('.vstpreset', '.aupreset'):
        raise ArturiaPresetError('Arturia output must be a .vstpreset or .aupreset file')
    if suffix == '.aupreset' and plat != 'darwin':
        raise ArturiaPresetError(_AUPRESET_ELSEWHERE)
    if target.exists() and not overwrite:
        raise ArturiaPresetError(f'Output already exists: {target}')
    if target.is_relative_to(root.resolve()) or target.is_relative_to(root.parent.resolve()):
        raise ArturiaPresetError('Choose an output outside the installed Arturia library')
    catalog = read_arturia_catalog(preset_root=root, vst3_dirs=default_vst3_dirs(platform_name=plat),
                                   platform_name=plat)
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
    }


def _described_values(instrument: str, raw: bytes, adapter: Adapter) -> dict[str, float]:
    """Every mapped control except the settings of effects that no slot has loaded."""
    rack = effect_rack(instrument)
    controls = rack.controls if rack else {}
    values = _values(raw, adapter, [n for n in adapter.parameters if n not in controls or not controls[n].effect])
    loaded = {(slot, types[round(values.get(f'fx{slot}_type', 0.0) * (len(types) - 1))])
              for slot, types in enumerate(rack.types if rack else (), 1)}
    return values | _values(raw, adapter, [n for n, c in controls.items() if (c.slot, c.effect) in loaded])


def describe_arturia_preset(instrument: str, path: str | Path) -> dict[str, Any]:
    adapter = adapter_for(instrument)
    src = Path(path).expanduser()
    raw = src.read_bytes()
    if src.suffix.lower() == '.aupreset':
        comp = _unpack_aupreset(raw)
        metadata, _ = _metadata(comp, adapter)
        return {'ok': True, 'instrument': instrument, 'format': 'aupreset', **metadata,
                'parameters': _described_values(instrument, comp, adapter)}
    cid, comp, cont = _unpack_preset(raw)
    metadata, _ = _metadata(comp, adapter)
    _metadata(cont, adapter)
    return {'ok': True, 'instrument': instrument, 'format': 'vstpreset', 'class_id': cid, **metadata,
            'parameters': _described_values(instrument, comp, adapter)}
