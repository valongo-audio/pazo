"""Every numeric setting of a Vital 1.6.4 preset, read from the state the installed plug-in reports."""

from __future__ import annotations

# (family, instances, settings of each instance)
_FAMILIES: tuple[tuple[str, tuple[str, ...], str], ...] = (
    (
        "env",
        ("1", "2", "3", "4", "5", "6",),
        """
        attack attack_power decay decay_power delay hold release release_power sustain
        """,
    ),
    (
        "filter",
        ("1", "2", "fx",),
        """
        blend blend_transpose cutoff drive formant_resonance formant_spread formant_transpose
        formant_x formant_y keytrack mix model on resonance style
        """,
    ),
    (
        "filter",
        ("1", "2",),
        """
        filter_input
        """,
    ),
    (
        "lfo",
        ("1", "2", "3", "4", "5", "6", "7", "8",),
        """
        delay_time fade_time frequency keytrack_transpose keytrack_tune phase smooth_mode
        smooth_time stereo sync sync_type tempo
        """,
    ),
    ("macro_control", ("1", "2", "3", "4",), ""),
    (
        "modulation",
        tuple(str(i) for i in range(1, 65)),
        """
        amount bipolar bypass power ramp_down ramp_up stereo
        """,
    ),
    (
        "osc",
        ("1", "2", "3",),
        """
        destination detune_power detune_range distortion_amount distortion_phase distortion_spread
        distortion_type frame_spread level midi_track on pan phase random_phase smooth_interpolation
        spectral_morph_amount spectral_morph_phase spectral_morph_spread spectral_morph_type
        spectral_unison stack_style stereo_spread transpose transpose_quantize tune unison_blend
        unison_detune unison_voices view_2d wave_frame
        """,
    ),
    (
        "random",
        ("1", "2", "3", "4",),
        """
        frequency keytrack_transpose keytrack_tune stereo style sync sync_type tempo
        """,
    ),
)

_SINGLE = """
    beats_per_minute bypass chorus_cutoff chorus_delay_1 chorus_delay_2 chorus_dry_wet
    chorus_feedback chorus_frequency chorus_mod_depth chorus_on chorus_spread chorus_sync
    chorus_tempo chorus_voices compressor_attack compressor_band_gain compressor_band_lower_ratio
    compressor_band_lower_threshold compressor_band_upper_ratio compressor_band_upper_threshold
    compressor_enabled_bands compressor_high_gain compressor_high_lower_ratio
    compressor_high_lower_threshold compressor_high_upper_ratio compressor_high_upper_threshold
    compressor_low_gain compressor_low_lower_ratio compressor_low_lower_threshold
    compressor_low_upper_ratio compressor_low_upper_threshold compressor_mix compressor_on
    compressor_release delay_aux_frequency delay_aux_sync delay_aux_tempo delay_dry_wet
    delay_feedback delay_filter_cutoff delay_filter_spread delay_frequency delay_on delay_style
    delay_sync delay_tempo distortion_drive distortion_filter_blend distortion_filter_cutoff
    distortion_filter_order distortion_filter_resonance distortion_mix distortion_on distortion_type
    effect_chain_order eq_band_cutoff eq_band_gain eq_band_mode eq_band_resonance eq_high_cutoff
    eq_high_gain eq_high_mode eq_high_resonance eq_low_cutoff eq_low_gain eq_low_mode
    eq_low_resonance eq_on flanger_center flanger_dry_wet flanger_feedback flanger_frequency
    flanger_mod_depth flanger_on flanger_phase_offset flanger_sync flanger_tempo legato mod_wheel
    mpe_enabled oversampling phaser_blend phaser_center phaser_dry_wet phaser_feedback
    phaser_frequency phaser_mod_depth phaser_on phaser_phase_offset phaser_sync phaser_tempo
    pitch_bend_range pitch_wheel polyphony portamento_force portamento_scale portamento_slope
    portamento_time reverb_chorus_amount reverb_chorus_frequency reverb_decay_time reverb_delay
    reverb_dry_wet reverb_high_shelf_cutoff reverb_high_shelf_gain reverb_low_shelf_cutoff
    reverb_low_shelf_gain reverb_on reverb_pre_high_cutoff reverb_pre_low_cutoff reverb_size
    sample_bounce sample_destination sample_keytrack sample_level sample_loop sample_on sample_pan
    sample_random_phase sample_transpose sample_transpose_quantize sample_tune stereo_mode
    stereo_routing velocity_track view_spectrogram voice_amplitude voice_override voice_priority
    voice_transpose voice_tune volume
"""

VITAL_PARAM_NAMES: frozenset[str] = frozenset(_SINGLE.split()) | {
    f"{family}_{instance}_{setting}" if setting else f"{family}_{instance}"
    for family, instances, settings in _FAMILIES
    for instance in instances
    for setting in (settings.split() or [""])
}
