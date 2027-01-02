"""Built-in effects of the Arturia synths: which effects a slot can load and where each setting lives.

Names are `fx<slot>_type`, `fx<slot>_on`, `fx<slot>_mix` and `fx<slot>_<effect>_<setting>`. Fields and
parameter ids were read from the installed, verified versions; nothing here is Arturia content.
The effect a slot loads and a few switches live only in the preset state: the plug-in does not publish them
as parameters, so they have no id and their position names are written here.
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

_SYNC = ('Free', 'Sync', 'Sync Triplets', 'Sync Dotted')
# The racks call `Bypass` a switch whose 1 is the effect ON, except in CZ V and DX7 V, where it does bypass.
_SWITCHES = {'on': ('effect off', 'effect on'), 'bypass': ('effect on', 'effect off')}
# State-only switches, by field.
_POSITIONS = {
    'RateType': _SYNC, 'DelayTimeType': _SYNC, 'MidiSync': _SYNC,
    'MultiModeFilter_Mode': ('Low Pass', 'High Pass', 'Band Pass', 'Comb FB', 'Comb FF'),
    'MultiModeFilter_Slope': ('12 dB', '24 dB', '36 dB'),
    'OctaverDelay_Mode': ('Normal', 'Octave Up', 'Octave Down'),
    'EmphasisDist_Distortion_Type': (
        'Smooth Clip', 'Tape', 'Soft Clip', 'Hard Clip', 'Asymmetrical', 'Core', 'Climb', 'Wiggles', 'Stairs',
        'Wavefolder Sine', 'Wavefolder Tri', 'Softbounce', 'Hardbounce', 'Dual Fold'),
    'Distortion_Type': (
        'Overdrive', 'Exponential', 'Soft Clip', 'Distortion', 'Hard Clip', 'Tape', 'Germanium', 'Asymmetrical',
        'Wiggle', 'Wavefolder', 'Dual Fold', 'Stairs', 'Howl', 'Core', 'Push', 'Climb'),
}

# Setting -> (field after the slot prefix, intervals of a switch).
_FIELDS: dict[str, dict[str, tuple[str, int | None]]] = {
    '': {
        'on': ('Bypass', 1), 'mix': ('Dry_Wet', None),
        'send': ('RoutingMode', 1), 'send_level': ('SendLevel', None),
    },
    'reverb': {
        'predelay': ('Reverb_Predelay', None), 'size': ('Reverb_E_Size', None), 'decay': ('Reverb_Decay', None),
        'damping': ('Reverb_Damping', None), 'low_cut': ('Reverb_HPBandWith', None),
        'high_cut': ('Reverb_LPBandWith', None), 'width': ('Reverb_MSMix', None),
    },
    'delay': {
        'sync': ('Delay_RateType', 3), 'time': ('Delay_DelayTimeMs', None),
        'time_synced': ('Delay_DelayTimeSynced', 8), 'fine': ('Delay_DelayFineMs', None),
        'feedback': ('Delay_Feedback', None), 'low_cut': ('Delay_HPFreq', None), 'high_cut': ('Delay_LPFreq', None),
        'stereo_mode': ('Delay_StereoMode', 1), 'width': ('Delay_StereoWidth', None),
        'ping_pong': ('Delay_StereoWidthPP', None), 'sync_type': ('Delay_RateSyncedType', 2),
    },
    'tape_echo': {
        'sync': ('TapeEcho_DelayTimeType', 3), 'time': ('TapeEcho_DelayTime', None),
        'time_synced': ('TapeEcho_DelayTimeSynced', 8), 'fine': ('TapeEcho_DelayTimeFine', None),
        'feedback': ('TapeEcho_Intensity', None), 'input': ('TapeEcho_InputVolume', None),
        'stereo_mode': ('TapeEcho_DelayType', 1), 'spread': ('TapeEcho_StereoWidth', None),
        'width': ('TapeEcho_StereoWidthPP', None),
    },
    'pitch_delay': {
        'mode': ('OctaverDelay_Mode', 2), 'sync': ('OctaverDelay_RateType', 3),
        'time': ('OctaverDelay_DelayTimeMs', None), 'time_synced': ('OctaverDelay_DelayTimeSynced', 8),
        'offset': ('OctaverDelay_DelayOffset', None), 'pitch': ('OctaverDelay_PitchShift', None),
        'detune': ('OctaverDelay_Detune', None), 'spray': ('OctaverDelay_Spray', None),
        'feedback': ('OctaverDelay_Feedback', None), 'low_cut': ('OctaverDelay_HPFreq', None),
        'high_cut': ('OctaverDelay_LPFreq', None),
    },
    'chorus': {
        'rate': ('Chorus_Freq', None), 'depth': ('Chorus_Depth', None), 'delay': ('Chorus_Delay', None),
        'feedback': ('Chorus_Feedback', None), 'voices': ('Chorus_Voices', 2), 'lfo_shape': ('Chorus_LFOShape', 1),
        'stereo': ('Chorus_StereoMode', 1),
    },
    'jun6_chorus': {
        'sync': ('Juno6Chorus_RateType', 3), 'rate': ('Juno6Chorus_RateHz', None),
        'rate_synced': ('Juno6Chorus_RateSync', 7), 'depth': ('Juno6Chorus_DepthMs', None),
        'phase': ('Juno6Chorus_ManLFOPhase', None),
    },
    'flanger': {
        'sync': ('Flanger_RateType', 3), 'rate': ('Flanger_Chorus_Freq', None),
        'rate_synced': ('Flanger_Chorus_RateSynced', 8), 'depth': ('Flanger_DepthFlanger', None),
        'min_delay': ('Flanger_MinDelay', None), 'feedback': ('Flanger_Chorus_Feedback', None),
        'polarity': ('Flanger_Chorus_FBPolarity', 1), 'low_cut': ('Flanger_Chorus_HPFfc', None),
        'high_cut': ('Flanger_Chorus_LPFfc', None), 'lfo_shape': ('Flanger_Chorus_LFOShape', 1),
        'stereo': ('Flanger_Chorus_StereoMode', 1),
    },
    'phaser': {
        'sync': ('Phaser_RateType', 3), 'rate': ('Phaser_LFO_RateUnSynced', None),
        'rate_synced': ('Phaser_LFO_RateSynced', 7), 'lfo_amount': ('Phaser_LFOAmount', None),
        'lfo_wave': ('Phaser_LFOWaveform', 5), 'frequency': ('Phaser_Freq', None), 'poles': ('Phaser_NPoles', 5),
        'feedback': ('Phaser_Feedback', None), 'stereo': ('Phaser_Stereo', None),
        'sync_type': ('Phaser_LFO_RateSyncedType', 2),
    },
    'compressor': {
        'threshold': ('Compressor_Threshold', None), 'ratio': ('Compressor_Ratio', None),
        'attack': ('Compressor_Attack', None), 'release': ('Compressor_Release', None),
        'output': ('Compressor_OutputGain', None), 'auto_makeup': ('Compressor_Makeup', 1),
    },
    'multiband': {
        'input': ('MultibandCompressor_Input', None), 'output': ('MultibandCompressor_Output', None),
        'attack': ('MultibandCompressor_Attack', None), 'release': ('MultibandCompressor_Release', None),
        'low_crossover': ('MultibandCompressor_MultibandSplitter_LowMidCrossover', None),
        'high_crossover': ('MultibandCompressor_MultibandSplitter_MidHighCrossover', None),
        'low_gain': ('MultibandCompressor_CompressorLow_OutputGain', None),
        'mid_gain': ('MultibandCompressor_CompressorMid_OutputGain', None),
        'high_gain': ('MultibandCompressor_CompressorHigh_OutputGain', None),
    },
    'bitcrusher': {
        'bit_depth': ('BitCrusher_Bitdepth', None), 'downsample': ('BitCrusher_Downsample', None),
        'jitter': ('BitCrusher_Jitter', None),
    },
    'filter': {
        'mode': ('MultiModeFilter_Mode', 4), 'slope': ('MultiModeFilter_Slope', 2),
        'frequency': ('MultiModeFilter_Freq', None), 'resonance': ('MultiModeFilter_Q', None),
        'comb_frequency': ('MultiModeFilter_CombFreq', None),
        'type': ('MultiModeFilterFX_MultiModeFilterFX_FilterVariant_AllTypes', 40),
        'cutoff': ('MultiModeFilterFX_MultiModeFilterFX_FilterVariant_Cutoff', None),
        'drive': ('MultiModeFilterFX_MultiModeFilterFX_Drive', None),
    },
    'eq': {
        'low_freq': ('ParamEq_LFShelvCutoff', None), 'low_gain': ('ParamEq_LFShelvGain', None),
        'low_q': ('ParamEq_LFShelvQ', None), 'peak1_freq': ('ParamEq_PeakCutoff1', None),
        'peak1_gain': ('ParamEq_PeakGain1', None), 'peak1_q': ('ParamEq_PeakBandwidth1', None),
        'peak2_freq': ('ParamEq_PeakCutoff2', None), 'peak2_gain': ('ParamEq_PeakGain2', None),
        'peak2_q': ('ParamEq_PeakBandwidth2', None), 'peak3_freq': ('ParamEq_PeakCutoffLast', None),
        'peak3_gain': ('ParamEq_PeakGainLast', None), 'peak3_q': ('ParamEq_PeakBandwidthLast', None),
        'high_freq': ('ParamEq_HFShelvCutoff', None), 'high_gain': ('ParamEq_HFShelvGain', None),
        'high_q': ('ParamEq_HFShelvQ', None),
    },
    'pan': {
        'sync': ('StereoPan_LFOSimple_RateType', 3), 'rate': ('StereoPan_LFOSimple_RateUnSynced', None),
        'rate_synced': ('StereoPan_LFOSimple_RateSynced', 8), 'amount': ('StereoPan_Amount', None),
    },
    'distortion': {
        'type': ('Distortion_Type', 15), 'drive': ('Distortion_Drive', None),
        'output': ('Distortion_OutputGain', None), 'auto_gain': ('Distortion_AutoGain', 1),
        'overdrive_tone': ('Distortion_TS808_Tone', None), 'filter_on': ('Distortion_Filter_OnOff', 1),
        'filter_mode': ('Distortion_Filter_Mode', 2), 'filter_cutoff': ('Distortion_Filter_Cutoff', None),
        'filter_resonance': ('Distortion_Filter_Resonance', None), 'bias': ('EmphasisDist_Bias', None),
        'low_gain': ('EmphasisDist_LFShelvGain', None), 'peak_freq': ('EmphasisDist_PeakCutoff1', None),
        'peak_gain': ('EmphasisDist_PeakGain1', None), 'peak_width': ('EmphasisDist_PeakBandwidth1', None),
    },
    'bl20_flanger': {
        'sync': ('FlangerBelLite_RateType', 3), 'rate': ('FlangerBelLite_AutoRateUnSync', None),
        'rate_synced': ('FlangerBelLite_AutoRateSync', 8), 'depth': ('FlangerBelLite_AutoDepth', None),
        'delay': ('FlangerBelLite_ManualRange', None), 'feedback': ('FlangerBelLite_Regen', None),
        'wide': ('FlangerBelLite_ReverseMod', 1),
    },
    'super_unison': {
        'voices': ('SuperUnison_Voices', 7), 'detune': ('SuperUnison_Detune', None),
        'rate': ('SuperUnison_Rate', None), 'low_cut': ('SuperUnison_HPFCutoff', None),
        'high_cut': ('SuperUnison_LPFCutoff', None), 'width': ('SuperUnison_MidSideMixer_MidSideMix', None),
    },
    'trance_gate': {
        'rate': ('TranceGate_TranceGatePhaseGenerator_AllRateSynced', 17), 'length': ('TranceGate_Length', 30),
        'shape': ('TranceGate_EnvelopeMode', 4), 'morph': ('TranceGate_EnvelopeShape', None),
        'ratchet': ('TranceGate_Ratchet', 3), 'retrig': ('TranceGate_ResetOnFirstKeyPressed', 1),
    },
    'overdrive': {
        'drive': ('TS808_Drive', None), 'tone': ('TS808_Tone', None), 'level': ('TS808_Level', None),
    },
}

# Offsets of each setting from the first id of its group, per family of racks.
_COMMON = {
    '': {'mix': 0, 'on': 1},
    'reverb': {'decay': 2, 'predelay': 3, 'damping': 4, 'high_cut': 5, 'low_cut': 6, 'size': 7, 'width': 8},
    'delay': {
        'time': 9, 'fine': 10, 'time_synced': 11, 'feedback': 12, 'low_cut': 13, 'high_cut': 14, 'width': 15,
        'ping_pong': 16, 'stereo_mode': 17,
    },
    'chorus': {'feedback': 18, 'delay': 19, 'depth': 20, 'rate': 21, 'stereo': 22, 'voices': 23, 'lfo_shape': 24},
    'flanger': {
        'min_delay': 25, 'depth': 26, 'rate': 27, 'rate_synced': 28, 'feedback': 29, 'polarity': 30, 'stereo': 31,
        'high_cut': 32, 'low_cut': 33, 'lfo_shape': 34,
    },
    'phaser': {
        'frequency': 35, 'poles': 36, 'rate': 37, 'rate_synced': 38, 'feedback': 39, 'lfo_wave': 40,
        'lfo_amount': 41, 'stereo': 42,
    },
    'distortion': {
        'overdrive_tone': 43, 'drive': 45, 'auto_gain': 46, 'output': 47, 'filter_cutoff': 48,
        'filter_resonance': 49, 'filter_mode': 50, 'filter_on': 52,
    },
    'compressor': {'threshold': 54, 'ratio': 55, 'attack': 56, 'release': 57, 'auto_makeup': 58, 'output': 59},
    'bitcrusher': {'bit_depth': 60, 'downsample': 61},
    'filter': {'frequency': 62, 'resonance': 63, 'comb_frequency': 64},
    'eq': {
        'low_freq': 65, 'low_gain': 66, 'low_q': 67, 'peak1_freq': 68, 'peak1_gain': 69, 'peak1_q': 70,
        'peak2_freq': 71, 'peak2_gain': 72, 'peak2_q': 73, 'peak3_freq': 74, 'peak3_gain': 75, 'peak3_q': 76,
        'high_freq': 77, 'high_gain': 78, 'high_q': 79,
    },
    'pan': {'rate': 80, 'rate_synced': 81},
    'jun6_chorus': {'rate': 82, 'rate_synced': 83, 'depth': 84, 'phase': 85},
    'tape_echo': {
        'time': 86, 'time_synced': 87, 'fine': 88, 'feedback': 89, 'spread': 90, 'width': 91, 'stereo_mode': 92,
        'input': 93,
    },
    'pitch_delay': {
        'time': 94, 'time_synced': 95, 'feedback': 96, 'pitch': 97, 'spray': 98, 'low_cut': 99, 'high_cut': 100,
        'offset': 101, 'detune': 102,
    },
    'multiband': {
        'low_crossover': 105, 'high_crossover': 106, 'output': 107, 'input': 108, 'attack': 109, 'release': 110,
        'low_gain': 111, 'mid_gain': 116, 'high_gain': 121,
    },
    'bl20_flanger': {'feedback': 126, 'rate': 127, 'rate_synced': 128, 'depth': 129, 'wide': 130, 'delay': 132},
}
_UNISON = {
    'super_unison': {'voices': 0, 'width': 1, 'detune': 2, 'rate': 3, 'low_cut': 4, 'high_cut': 5},
}
_COMMON_UNISON = {
    '': {'mix': 0, 'on': 1},
    'reverb': {'decay': 2, 'predelay': 3, 'damping': 4, 'high_cut': 5, 'low_cut': 6, 'size': 7, 'width': 8},
    'delay': {
        'time': 9, 'fine': 10, 'time_synced': 11, 'feedback': 12, 'low_cut': 13, 'high_cut': 14, 'width': 15,
        'ping_pong': 16, 'stereo_mode': 17,
    },
    'chorus': {'feedback': 18, 'delay': 19, 'depth': 20, 'rate': 21, 'stereo': 22, 'voices': 23, 'lfo_shape': 24},
    'flanger': {
        'min_delay': 25, 'depth': 26, 'rate': 27, 'rate_synced': 28, 'feedback': 29, 'polarity': 30, 'stereo': 31,
        'high_cut': 32, 'low_cut': 33, 'lfo_shape': 34,
    },
    'phaser': {
        'frequency': 35, 'poles': 36, 'rate': 37, 'rate_synced': 38, 'feedback': 39, 'lfo_wave': 40,
        'lfo_amount': 41, 'stereo': 42,
    },
    'distortion': {
        'overdrive_tone': 43, 'drive': 45, 'auto_gain': 46, 'output': 47, 'filter_cutoff': 48,
        'filter_resonance': 49, 'filter_mode': 50, 'filter_on': 52,
    },
    'compressor': {'threshold': 54, 'ratio': 55, 'attack': 56, 'release': 57, 'auto_makeup': 58, 'output': 59},
    'bitcrusher': {'bit_depth': 60, 'downsample': 61},
    'filter': {'frequency': 62, 'resonance': 63, 'comb_frequency': 64},
    'eq': {
        'low_freq': 65, 'low_gain': 66, 'low_q': 67, 'peak1_freq': 68, 'peak1_gain': 69, 'peak1_q': 70,
        'peak2_freq': 71, 'peak2_gain': 72, 'peak2_q': 73, 'peak3_freq': 74, 'peak3_gain': 75, 'peak3_q': 76,
        'high_freq': 77, 'high_gain': 78, 'high_q': 79,
    },
    'pan': {'rate': 80, 'rate_synced': 81},
    'jun6_chorus': {'rate': 82, 'rate_synced': 83, 'depth': 84, 'phase': 85},
    'tape_echo': {
        'time': 86, 'time_synced': 87, 'fine': 88, 'feedback': 89, 'spread': 90, 'width': 91, 'stereo_mode': 92,
        'input': 93,
    },
    'pitch_delay': {
        'time': 94, 'time_synced': 95, 'feedback': 96, 'pitch': 97, 'spray': 98, 'low_cut': 99, 'high_cut': 100,
        'offset': 101, 'detune': 102,
    },
    'multiband': {
        'low_crossover': 105, 'high_crossover': 106, 'output': 107, 'input': 108, 'attack': 109, 'release': 110,
        'low_gain': 111, 'mid_gain': 116, 'high_gain': 121,
    },
    'bl20_flanger': {'feedback': 126, 'rate': 127, 'rate_synced': 128, 'depth': 129, 'wide': 130, 'delay': 132},
    'super_unison': {'voices': 133, 'width': 134, 'detune': 135, 'rate': 136, 'low_cut': 137, 'high_cut': 138},
}
_SEND_GATE = {
    '': {'send': 0, 'send_level': 1},
    'trance_gate': {'shape': 2, 'morph': 3, 'rate': 6, 'length': 7, 'ratchet': 8, 'retrig': 9},
}
_MEMORY = {
    '': {'mix': 0, 'on': 1},
    'reverb': {'decay': 2, 'predelay': 3, 'damping': 4, 'high_cut': 5, 'low_cut': 6, 'size': 7, 'width': 8},
    'delay': {
        'time': 9, 'fine': 10, 'time_synced': 11, 'feedback': 12, 'low_cut': 13, 'high_cut': 14, 'width': 15,
        'ping_pong': 16, 'stereo_mode': 17,
    },
    'chorus': {'feedback': 18, 'delay': 19, 'depth': 20, 'rate': 21, 'stereo': 22, 'voices': 23, 'lfo_shape': 24},
    'flanger': {
        'min_delay': 25, 'depth': 26, 'rate': 27, 'rate_synced': 28, 'feedback': 29, 'polarity': 30, 'stereo': 31,
        'high_cut': 32, 'low_cut': 33, 'lfo_shape': 34,
    },
    'phaser': {
        'frequency': 35, 'poles': 36, 'rate': 37, 'rate_synced': 38, 'feedback': 39, 'lfo_wave': 40,
        'lfo_amount': 41, 'stereo': 42,
    },
    'compressor': {'threshold': 43, 'ratio': 44, 'attack': 45, 'release': 46, 'auto_makeup': 47, 'output': 48},
    'bitcrusher': {'bit_depth': 49, 'downsample': 50},
    'eq': {
        'low_freq': 51, 'low_gain': 52, 'low_q': 53, 'peak1_freq': 54, 'peak1_gain': 55, 'peak1_q': 56,
        'peak2_freq': 57, 'peak2_gain': 58, 'peak2_q': 59, 'peak3_freq': 60, 'peak3_gain': 61, 'peak3_q': 62,
        'high_freq': 63, 'high_gain': 64, 'high_q': 65,
    },
    'pan': {'rate': 66, 'rate_synced': 67},
    'jun6_chorus': {'rate': 68, 'rate_synced': 69, 'depth': 70, 'phase': 71},
    'tape_echo': {
        'time': 72, 'time_synced': 73, 'fine': 74, 'feedback': 75, 'spread': 76, 'width': 77, 'stereo_mode': 78,
        'input': 79,
    },
    'pitch_delay': {
        'time': 80, 'time_synced': 81, 'feedback': 82, 'pitch': 83, 'spray': 84, 'low_cut': 85, 'high_cut': 86,
        'offset': 87, 'detune': 88,
    },
    'multiband': {
        'low_crossover': 91, 'high_crossover': 92, 'output': 93, 'input': 94, 'attack': 95, 'release': 96,
        'low_gain': 97, 'mid_gain': 102, 'high_gain': 107,
    },
    'bl20_flanger': {'feedback': 112, 'rate': 113, 'rate_synced': 114, 'depth': 115, 'wide': 116, 'delay': 118},
    'super_unison': {'voices': 119, 'width': 120, 'detune': 121, 'rate': 122, 'low_cut': 123, 'high_cut': 124},
}
_MEMORY_CRUSHER = {
    'bitcrusher': {'jitter': 0},
}
_MEMORY_DRIVE = {
    'distortion': {
        'output': 0, 'bias': 1, 'auto_gain': 2, 'drive': 3, 'low_gain': 4, 'peak_freq': 5, 'peak_gain': 6,
        'peak_width': 7,
    },
    'filter': {'drive': 8, 'type': 9, 'cutoff': 10, 'resonance': 11},
}
_JUP8 = {
    '': {'on': 0},
    'reverb': {'predelay': 1, 'damping': 2, 'high_cut': 3, 'low_cut': 4, 'size': 5, 'width': 6},
    'delay': {
        'sync': 7, 'sync_type': 8, 'feedback': 9, 'low_cut': 10, 'high_cut': 11, 'width': 12, 'ping_pong': 13,
        'stereo_mode': 14,
    },
    'chorus': {'delay': 15, 'depth': 16, 'rate': 17, 'stereo': 18, 'voices': 19, 'lfo_shape': 20},
    'flanger': {
        'min_delay': 21, 'depth': 22, 'feedback': 23, 'polarity': 24, 'stereo': 25, 'high_cut': 26, 'low_cut': 27,
        'lfo_shape': 28,
    },
    'phaser': {
        'frequency': 29, 'poles': 30, 'feedback': 31, 'lfo_wave': 32, 'lfo_amount': 33, 'sync_type': 34, 'sync': 35,
        'stereo': 36,
    },
    'overdrive': {'tone': 37, 'level': 38},
    'compressor': {'threshold': 39, 'ratio': 40, 'attack': 41, 'auto_makeup': 42, 'output': 43},
    'bitcrusher': {'downsample': 44},
    'filter': {'resonance': 45, 'comb_frequency': 46},
    'eq': {
        'low_freq': 47, 'low_gain': 48, 'low_q': 49, 'peak1_freq': 50, 'peak1_gain': 51, 'peak1_q': 52,
        'peak2_freq': 53, 'peak2_gain': 54, 'peak2_q': 55, 'peak3_freq': 56, 'peak3_gain': 57, 'peak3_q': 58,
        'high_freq': 59, 'high_gain': 60, 'high_q': 61,
    },
    'pan': {'amount': 63, 'rate': 64, 'rate_synced': 65},
}
_MIX = {
    '': {'mix': 0},
}
_OLD_MODULATION = {
    'reverb': {'decay': 0},
    'delay': {'time': 1, 'time_synced': 2},
    'chorus': {'feedback': 3},
    'flanger': {'rate': 4},
    'phaser': {'rate': 5, 'rate_synced': 6},
    'overdrive': {'drive': 7},
    'compressor': {'release': 8},
    'bitcrusher': {'bit_depth': 9},
    'filter': {'frequency': 10},
}
_OPXA = {
    '': {'on': 0},
    'reverb': {'predelay': 1, 'damping': 2, 'high_cut': 3, 'low_cut': 4, 'size': 5, 'width': 6},
    'delay': {
        'sync': 7, 'sync_type': 8, 'feedback': 9, 'low_cut': 10, 'high_cut': 11, 'width': 12, 'ping_pong': 13,
        'stereo_mode': 14,
    },
    'chorus': {'delay': 15, 'depth': 16, 'rate': 17, 'stereo': 18, 'voices': 19, 'lfo_shape': 20},
    'flanger': {
        'min_delay': 21, 'depth': 22, 'feedback': 23, 'polarity': 24, 'stereo': 25, 'high_cut': 26, 'low_cut': 27,
        'lfo_shape': 28,
    },
    'phaser': {
        'frequency': 29, 'poles': 30, 'feedback': 31, 'lfo_wave': 32, 'lfo_amount': 33, 'sync_type': 34, 'sync': 35,
        'stereo': 36,
    },
    'overdrive': {'tone': 37, 'level': 38},
    'compressor': {'threshold': 39, 'ratio': 40, 'attack': 41, 'auto_makeup': 42, 'output': 43},
    'bitcrusher': {'downsample': 45},
    'filter': {'resonance': 46, 'comb_frequency': 47},
}
_CZ_SLOT = {
    '': {'mix': 0, 'bypass': 24},
}
_CZ = {
    'reverb': {'predelay': 0, 'decay': 1, 'damping': 2, 'high_cut': 3, 'low_cut': 4, 'size': 5, 'width': 6},
    'delay': {
        'time': 7, 'time_synced': 8, 'feedback': 9, 'low_cut': 10, 'high_cut': 11, 'width': 12, 'ping_pong': 13,
        'stereo_mode': 14,
    },
    'chorus': {'delay': 15, 'depth': 16, 'rate': 17, 'feedback': 18, 'stereo': 19, 'lfo_shape': 20},
    'phaser': {
        'frequency': 21, 'poles': 22, 'feedback': 23, 'lfo_amount': 24, 'rate': 25, 'rate_synced': 26, 'stereo': 27,
    },
    'flanger': {
        'min_delay': 28, 'depth': 29, 'rate': 30, 'rate_synced': 31, 'feedback': 32, 'polarity': 33, 'stereo': 34,
        'high_cut': 35, 'low_cut': 36, 'lfo_shape': 37,
    },
    'filter': {'frequency': 38, 'resonance': 39, 'comb_frequency': 40},
    'overdrive': {'drive': 41, 'tone': 42, 'level': 43},
    'compressor': {'threshold': 44, 'ratio': 45, 'attack': 46, 'release': 47, 'auto_makeup': 48, 'output': 49},
    'bitcrusher': {'bit_depth': 50, 'downsample': 51},
}
_SQ80 = {
    '': {'on': 0},
    'reverb': {'predelay': 1, 'damping': 2, 'high_cut': 3, 'low_cut': 4, 'size': 5, 'width': 6},
    'delay': {'feedback': 7, 'low_cut': 8, 'high_cut': 9, 'width': 10, 'ping_pong': 11, 'stereo_mode': 12},
    'chorus': {'delay': 13, 'depth': 14, 'rate': 15, 'stereo': 16, 'voices': 17, 'lfo_shape': 18},
    'jun6_chorus': {'rate': 19, 'rate_synced': 20, 'depth': 21, 'phase': 22},
    'flanger': {
        'min_delay': 23, 'depth': 24, 'feedback': 25, 'polarity': 26, 'stereo': 27, 'high_cut': 28, 'low_cut': 29,
        'lfo_shape': 30,
    },
    'phaser': {
        'frequency': 31, 'poles': 32, 'feedback': 33, 'lfo_wave': 34, 'lfo_amount': 35, 'sync_type': 36, 'sync': 37,
        'stereo': 38,
    },
    'distortion': {'overdrive_tone': 39},
    'compressor': {'threshold': 41, 'ratio': 42, 'attack': 43, 'auto_makeup': 44, 'output': 45},
    'bitcrusher': {'downsample': 46},
    'filter': {'resonance': 47, 'comb_frequency': 48},
    'eq': {
        'low_freq': 49, 'low_gain': 50, 'low_q': 51, 'peak1_freq': 52, 'peak1_gain': 53, 'peak1_q': 54,
        'peak2_freq': 55, 'peak2_gain': 56, 'peak2_q': 57, 'peak3_freq': 58, 'peak3_gain': 59, 'peak3_q': 60,
        'high_freq': 61, 'high_gain': 62, 'high_q': 63,
    },
    'pan': {'amount': 65, 'rate': 66, 'rate_synced': 67},
    'pitch_delay': {
        'time': 72, 'time_synced': 73, 'feedback': 74, 'pitch': 75, 'spray': 76, 'low_cut': 77, 'high_cut': 78,
        'offset': 79, 'detune': 80,
    },
    'tape_echo': {
        'time': 81, 'time_synced': 82, 'fine': 83, 'feedback': 84, 'input': 85, 'spread': 86, 'width': 87,
        'stereo_mode': 88,
    },
    'multiband': {
        'low_crossover': 91, 'high_crossover': 92, 'output': 93, 'input': 94, 'attack': 95, 'release': 96,
        'low_gain': 97, 'mid_gain': 102, 'high_gain': 107,
    },
}
_SQ80_DRIVE = {
    'distortion': {
        'drive': 1, 'auto_gain': 2, 'output': 3, 'filter_cutoff': 4, 'filter_resonance': 5, 'filter_mode': 6,
        'filter_on': 8,
    },
}

_TYPES = (
    'none', 'reverb', 'delay', 'tape_echo', 'pitch_delay', 'chorus', 'jun6_chorus', 'flanger', 'phaser',
    'compressor', 'multiband', 'bitcrusher', 'filter', 'eq', 'pan', 'distortion', 'bl20_flanger', 'super_unison',
    'trance_gate',
)
_REVERB_V1 = {s: (f.replace('Reverb_', 'Dattorro_'), n) for s, (f, n) in _FIELDS['reverb'].items()}

# instrument -> (slots, effects by position, ((first id in slot 1, ids between slots, offsets), ...), field exceptions)
_RACKS = {
    'Prophet-5 V': (3, _TYPES[:17], ((108, 133, _COMMON),), {}),
    'CS-80 V4': (3, _TYPES[:17], ((224, 133, _COMMON),), {}),
    'KORG MS-20 V': (4, _TYPES[:17], ((149, 133, _COMMON),), {}),
    'Prophet-VS V': (3, _TYPES[:17], ((107, 133, _COMMON),), {}),
    'Mini V4': (3, _TYPES[:18], ((71, 133, _COMMON), (470, 6, _UNISON)), {}),
    'Acid V': (4, _TYPES[:18], ((175, 133, _COMMON), (707, 6, _UNISON)), {}),
    'MiniBrute V': (4, _TYPES[:18], ((75, 133, _COMMON), (607, 6, _UNISON)), {}),
    'Synthx V': (4, _TYPES, ((340, 139, _COMMON_UNISON), (897, 13, _SEND_GATE)), {}),
    'SEM V3': (4, _TYPES, ((253, 139, _COMMON_UNISON), (810, 13, _SEND_GATE)), {}),
    'Jup-8000 V': (4, _TYPES, ((276, 139, _COMMON_UNISON), (833, 13, _SEND_GATE)), {}),
    'Memory V': (
        4, _TYPES,
        ((294, 125, _MEMORY), (846, 5, _MEMORY_CRUSHER), (866, 32, _MEMORY_DRIVE), (795, 13, _SEND_GATE)), {
            'filter': {
                'resonance': ('MultiModeFilterFX_MultiModeFilterFX_FilterVariant_Resonance', None), 'mode': None,
                'slope': None,
            },
            'distortion': {
                'type': ('EmphasisDist_Distortion_Type', 13), 'drive': ('EmphasisDist_Disto_Drive', None),
                'output': ('EmphasisDist_OutputGain', None), 'auto_gain': ('EmphasisDist_Disto_AutoGain', 1),
            },
    }),
    'Jup-8 V4': (
        3, (
            'none', 'reverb', 'delay', 'chorus', 'flanger', 'phaser', 'overdrive', 'compressor', 'bitcrusher', 'filter',
            'eq', 'pan',
        ),
        ((136, 66, _JUP8), (98, 1, _MIX), (101, 11, _OLD_MODULATION)), {
            'reverb': _REVERB_V1,
            'delay': {'sync': ('Delay_MidiSync', 1)},
            'phaser': {'sync': ('Phaser_LFO_MidiSync', 1)},
            'flanger': {'sync': None},
    }),
    'OP-Xa V': (
        3, (
            'none', 'reverb', 'delay', 'chorus', 'flanger', 'phaser', 'overdrive', 'compressor', 'bitcrusher', 'filter',
        ),
        ((129, 48, _OPXA), (30, 1, _MIX), (33, 11, _OLD_MODULATION)), {
            'reverb': _REVERB_V1,
            'delay': {'sync': ('Delay_MidiSync', 1)},
            'phaser': {'sync': ('Phaser_LFO_MidiSync', 1), 'rate_synced': ('Phaser_LFO_RateSynced', 11)},
            'flanger': {'sync': None},
    }),
    'CZ V': (
        4, (
            'none', 'reverb', 'delay', 'chorus', 'phaser', 'flanger', 'filter', 'overdrive', 'compressor', 'bitcrusher',
        ),
        ((67, 1, _CZ_SLOT), (143, 52, _CZ)), {
            '': {'on': None, 'bypass': ('Bypass', 1)},
            'reverb': _REVERB_V1,
            'delay': {'sync': ('Delay_MidiSync', 3)},
            'phaser': {'sync': ('Phaser_MidiSync', 3), 'rate_synced': ('Phaser_LFO_RateSynced', 8)},
            'flanger': {
                'sync': ('Flanger_MidiSync', 3), 'feedback': ('Flanger_FeedBackMag', None),
                'polarity': ('Flanger_FBPolarity', 1),
            },
    }),
    'SQ80 V': (
        4, (
            'none', 'reverb', 'delay', 'tape_echo', 'pitch_delay', 'chorus', 'jun6_chorus', 'flanger', 'phaser',
            'unused', 'compressor', 'multiband', 'bitcrusher', 'filter', 'eq', 'pan', 'distortion',
        ),
        ((241, 112, _SQ80), (191, 1, _MIX), (195, 11, _OLD_MODULATION), (832, 10, _SQ80_DRIVE)), {
            'reverb': _REVERB_V1,
            'jun6_chorus': {'rate_synced': ('Juno6Chorus_RateSync', 8)},
            'phaser': {'sync': ('Phaser_LFO_MidiSync', 1)},
            'flanger': {'sync': None},
            'distortion': {'overdrive_tone': ('TS808_Tone', None)},
    }),
}

# Synths with their own effect design: field pattern, first id, ids between slots, and for each setting its offset
# from the first id and its intervals when it is a switch.
_DX7 = {
    '': {'type': ('Type', 0, 11), 'bypass': ('Bypass', 1, 1), 'mix': ('Dry/Wet', 2, None)},
    'analog_delay': {
        'time': ('Analog Delay Time', 3, None), 'feedback': ('Analog Delay Amount', 4, None),
        'tone': ('Analog Delay Tone', 5, None), 'lfo_rate': ('Analog Delay Rate', 6, None),
        'lfo_depth': ('Analog Delay Depth', 7, None),
    },
    'chorus': {
        'type': ('Chorus Type', 8, 2), 'rate': ('Chorus Rate', 9, None), 'amount': ('Chorus Amount', 10, None),
        'delay': ('Chorus Delay', 11, None), 'width': ('Chorus Stereo Width', 12, None),
    },
    'delay': {
        'time': ('Delay Time', 13, None), 'time_synced': ('Delay Time Sync', 14, 16),
        'feedback': ('Delay Feedback', 15, None), 'sync': ('Delay Sync', 16, 1),
        'ping_pong': ('Delay Pingpong', 17, 1),
    },
    'phaser': {
        'rate1': ('Phaser Stage 1 Rate', 18, None), 'rate1_synced': ('Phaser Stage 1 Rate Sync', 19, 15),
        'depth1': ('Phaser Stage 1 Depth', 20, None), 'rate2': ('Phaser Stage 2 Rate', 21, None),
        'rate2_synced': ('Phaser Stage 2 Rate Sync', 22, 15), 'depth2': ('Phaser Stage 2 Depth', 23, None),
        'feedback': ('Phaser Feedback', 24, None), 'sync': ('Phaser Sync', 25, 1), 'dual': ('Phaser Dual Mode', 26, 1),
    },
    'reverb': {
        'predelay': ('Reverb Delay', 27, None), 'size': ('Reverb Size', 28, None), 'width': ('Reverb Width', 29, None),
        'tone': ('Reverb Tone', 30, None), 'tame': ('Reverb Tame', 31, 1), 'gain': ('Reverb Gain', 32, None),
    },
    'filter': {
        'mode': ('Filter Mode', 33, 2), 'cutoff': ('Filter Cutoff', 34, None),
        'resonance': ('Filter Resonance', 35, None),
    },
    'overdrive': {
        'drive': ('Distortion Drive', 36, None), 'tone': ('Distortion Tone', 37, None),
        'output': ('Distortion Output', 38, None),
    },
    'flanger': {
        'rate': ('Flanger Rate', 39, None), 'depth': ('Flanger Depth', 40, None),
        'delay': ('Flanger Delay Time', 41, None), 'feedback': ('Flanger Feedback', 42, None),
    },
    'destroy': {
        'resample': ('Destroy Resamp', 43, None), 'bit_depth': ('Destroy Bit Res', 44, 12),
        'harmonic': ('Destroy Harm Dist', 45, None), 'clipping': ('Destroy Clipping', 46, None),
        'tone': ('Destroy Tone', 47, None), 'gain': ('Destroy Gain', 48, None),
    },
    'eq': {
        'low_freq': ('Param EQ Lo Freq', 49, None), 'low_gain': ('Param EQ Lo Gain', 50, None),
        'mid_freq': ('Param EQ Mid Freq', 51, None), 'mid_width': ('Param EQ Mid Width', 52, None),
        'mid_gain': ('Param EQ Mid Gain', 53, None), 'high_freq': ('Param EQ Hi Freq', 54, None),
        'high_gain': ('Param EQ Hi Gain', 55, None),
    },
    'compressor': {
        'input': ('Compressor Input', 57, None), 'threshold': ('Compressor Thresh', 58, None),
        'ratio': ('Compressor Ratio', 59, None), 'attack': ('Compressor Attack', 60, None),
        'release': ('Compressor Release', 61, None), 'output': ('Compressor Make Up', 62, None),
    },
}
_MATRIX = {
    '': {'type': ('Selector', 0, 6), 'on': ('Active', 1, 1)},
    'delay': {
        'sync': ('Delay_Midi_Sync', 2, 1), 'link': ('Delay_lock_ctrl_delay_time', 3, 1),
        'ping_pong': ('Delay_Ping_Pong_on', 4, 1), 'time1': ('Delay_time_ch1', 5, None),
        'time2': ('Delay_time_ch2', 6, None), 'feedback1': ('Delay_feedback_ch1', 7, None),
        'feedback2': ('Delay_feedback_ch2', 8, None), 'damping': ('Delay_filter_cutoff', 9, None),
        'mix': ('Delay_dry_wet', 10, None),
    },
    'phaser': {
        'rate1': ('AnalogDualPhaser_lfo_rate_1', 11, None), 'feedback1': ('AnalogDualPhaser_feedback_1', 12, None),
        'depth1': ('AnalogDualPhaser_lfo_amount_1', 13, None), 'rate2': ('AnalogDualPhaser_lfo_rate_2', 14, None),
        'feedback2': ('AnalogDualPhaser_feedback_2', 15, None), 'depth2': ('AnalogDualPhaser_lfo_amount_2', 16, None),
        'shape1': ('AnalogDualPhaser_lfo_shape_1', 17, 1), 'shape2': ('AnalogDualPhaser_lfo_shape_2', 18, 1),
        'sync': ('AnalogDualPhaser_midi_sync', 19, 1), 'dual': ('AnalogDualPhaser_invert_lfo', 20, 1),
        'mix': ('AnalogDualPhaser_dry_wet', 21, None),
    },
    'analog_delay': {
        'time': ('MDADubDelay_delay_time', 22, None), 'feedback': ('MDADubDelay_feedback', 23, None),
        'lfo_depth': ('MDADubDelay_LFO_depth', 24, None), 'lfo_rate': ('MDADubDelay_LFO_rate', 25, None),
        'tone': ('MDADubDelay_feedback_tone', 26, None), 'mix': ('MDADubDelay_dry_wet', 27, None),
    },
    'flanger': {
        'delay': ('MDAFlanger_delay', 28, None), 'depth': ('MDAFlanger_depth', 29, None),
        'rate': ('MDAFlanger_rate', 30, None), 'feedback': ('MDAFlanger_feedback', 31, None),
        'mix': ('MDAFlanger_dry_wet', 32, None),
    },
    'chorus': {
        'type': ('MoogModularChorus_TypeEffet', 33, 2), 'width': ('MoogModularChorus_StereoProfondeur', 34, None),
        'stereo_rate': ('MoogModularChorus_StereoRate', 35, None), 'rate': ('MoogModularChorus_LfoRate', 36, None),
        'delay': ('MoogModularChorus_DelaiNominal', 37, None),
        'amount': ('MoogModularChorus_LfoProfondeur', 38, None), 'mix': ('MoogModularChorus_dry_wet', 39, None),
    },
    'reverb': {
        'gain': ('Reverb_gain', 40, None), 'damping': ('Reverb_damping', 41, None),
        'bandwidth': ('Reverb_bandwidth', 42, None), 'decay': ('Reverb_decay', 44, None),
        'predelay': ('Reverb_predelay_time', 46, None), 'mix': ('Reverb_dry_wet', 47, None),
    },
}
_MINIFREAK = {
    '': {
        'type': ('Type', None, 12), 'on': ('Enable', None, 1), 'time': ('Param1', 0, None),
        'intensity': ('Param2', 1, None), 'amount': ('Param3', 2, None),
    },
}
_SOLINA = (
    {
        '': {'type': ('FX 1 Type', 49, 1), 'mix': ('FX 1 Mix', 50, None)},
        'phaser': {
            'rate1': ('Phaser Rate 1', 51, None), 'rate1_synced': ('Phaser Ratio 1', 52, 15),
            'feedback1': ('Phaser Feedback 1', 53, None), 'depth1': ('Phaser Depth 1', 54, None),
            'dual': ('Phaser Dual Mode', 55, 1), 'rate2': ('Phaser Rate 2', 56, None),
            'rate2_synced': ('Phaser Ratio 2', 57, 15), 'feedback2': ('Phaser Feedback 2', 58, None),
            'depth2': ('Phaser Depth 2', 59, None), 'sync': ('Phaser Sync', 60, 1),
        },
        'chorus': {
            'type': ('Chorus Type', 61, 2), 'rate': ('Chorus Rate', 62, None), 'amount': ('Chorus Amount', 63, None),
            'stereo_rate': ('Chorus Stereo Rate', 64, None), 'width': ('Chorus Stereo Width', 65, None),
            'delay': ('Chorus Delay', 66, None),
        },
    },
    {
        '': {'type': ('FX 2 Type', 67, 1), 'mix': ('FX 2 Mix', 68, None)},
        'analog_delay': {
            'time': ('Analog Delay Time', 69, None), 'feedback': ('Analog Delay Feedback', 70, None),
            'tone': ('Analog Delay FB Tone', 71, None), 'lfo_depth': ('Analog Delay LFO Depth', 72, None),
            'lfo_rate': ('Analog Delay LFO Rate', 73, None),
        },
        'digital_delay': {
            'time1': ('Digital Delay Time 1', 74, None), 'time1_synced': ('Digital Delay Ratio 1', 75, 16),
            'feedback1': ('Digital Delay Feedback 1', 76, None), 'link': ('Digital Delay Link', 77, 1),
            'time2': ('Digital Delay Time 2', 78, None), 'time2_synced': ('Digital Delay Ratio 2', 79, 16),
            'feedback2': ('Digital Delay Feedback 2', 80, None), 'ping_pong': ('Digital Delay Ping-Pong', 81, 1),
            'damping': ('Digital Delay Damping', 82, None), 'sync': ('Digital Delay Sync', 83, 1),
        },
    },
)
# instrument -> (field pattern, (first id in slot 1, ids between slots), effects by position, one table per slot)
_OWN = {
    'DX7 V': ('FX Slot {slot} {field}', (676, 64), (
        'none', 'phaser', 'flanger', 'analog_delay', 'delay', 'chorus', 'reverb', 'eq', 'filter', 'overdrive',
        'destroy', 'compressor'), (_DX7,) * 4),
    'Matrix-12 V2': ('Effect{slot}_{field}', (4300, 48), (
        'none', 'delay', 'phaser', 'analog_delay', 'flanger', 'chorus', 'reverb'), (_MATRIX,) * 2),
    'MiniFreak V': ('FX{slot}_{field}', (131, 3), (
        'chorus', 'phaser', 'flanger', 'reverb', 'delay', 'distortion', 'bitcrusher', 'eq3', 'peak_eq', 'multiband',
        'super_unison', 'vocoder_self', 'vocoder_ext'), (_MINIFREAK,) * 3),
    'Solina V2': ('{field}', (0, 0), (('phaser', 'chorus'), ('analog_delay', 'digital_delay')), _SOLINA),
}


@dataclass(frozen=True)
class EffectControl:
    """One setting of one slot. `effect` is '' for the slot's own type, on and mix."""
    slot: int
    effect: str
    setting: str
    field: str
    address: int | None
    steps: int | None
    positions: tuple[str, ...] | None = None


@dataclass(frozen=True)
class EffectRack:
    types: tuple[tuple[str, ...], ...]  # effects by position, for every slot
    controls: dict[str, EffectControl]


def _positions(field: str) -> tuple[str, ...] | None:
    return next((names for ending, names in _POSITIONS.items() if field.endswith(ending)), None)


def _rack_controls(slots: int, types: tuple[str, ...], groups, exceptions):
    offsets = {(effect, setting): (first, stride, offset) for first, stride, group in groups
               for effect, settings in group.items() for setting, offset in settings.items()}
    for slot in range(1, slots + 1):
        yield EffectControl(slot, '', 'type', f'FX{slot}_ModuleType', None, len(types) - 1, types)
        for effect in ('', *types[1:]):
            settings = {**_FIELDS.get(effect, {}), **exceptions.get(effect, {})}
            for setting, entry in settings.items():
                if entry is None:
                    continue
                field, steps = entry
                place = offsets.get((effect, setting))
                names = None if effect else _SWITCHES.get(setting)
                if place is None:
                    names = _positions(field)
                if place is None and names is None:
                    continue
                address = place[0] + (slot - 1) * place[1] + place[2] if place else None
                yield EffectControl(slot, effect, setting, f'FX{slot}_{field}', address, steps, names)


def _own_controls(pattern: str, place: tuple[int, int], types, tables):
    for slot, table in enumerate(tables, 1):
        for effect, settings in table.items():
            for setting, (field, offset, steps) in settings.items():
                names = None if effect else types[slot - 1] if setting == 'type' else _SWITCHES.get(setting)
                address = None if offset is None else place[0] + (slot - 1) * place[1] + offset
                yield EffectControl(slot, effect, setting, pattern.format(slot=slot, field=field), address, steps, names)


@lru_cache(maxsize=None)
def effect_rack(instrument: str) -> EffectRack | None:
    if instrument in _RACKS:
        slots, types, groups, exceptions = _RACKS[instrument]
        per_slot = (types,) * slots
        controls = _rack_controls(slots, types, groups, exceptions)
    elif instrument in _OWN:
        pattern, place, types, tables = _OWN[instrument]
        per_slot = types if isinstance(types[0], tuple) else (types,) * len(tables)
        controls = _own_controls(pattern, place, per_slot, tables)
    else:
        return None
    return EffectRack(per_slot, {'_'.join(filter(None, (f'fx{c.slot}', c.effect, c.setting))): c for c in controls})
