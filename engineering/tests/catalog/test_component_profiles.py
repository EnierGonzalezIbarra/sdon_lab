"""Component profiles load; splitter loss is used AS-IS, never merged with the ideal."""

from __future__ import annotations


def test_all_five_components_load(catalog):
    assert set(catalog.components) == {
        "connector-course",
        "splice-course",
        "splitter-1x8-course",
        "edfa-course-example",
        "regenerator-3r-idealized",
    }


def test_connector_and_splice_losses(catalog):
    assert catalog.components["connector-course"].insertion_loss_db == 0.7
    assert catalog.components["splice-course"].insertion_loss_db == 0.1


def test_splitter_uses_explicit_loss_as_is(catalog):
    splitter = catalog.components["splitter-1x8-course"]
    assert splitter.kind == "splitter"
    assert splitter.split_ratio == 8
    # The exam states 9.0 dB per output port; that explicit value is exposed
    # verbatim. The ideal theoretical 10*log10(8) = 9.0315... dB is NOT a field
    # and is NOT added/merged by the loader (budget-side rule is A2's).
    assert splitter.insertion_loss_db_per_output == 9.0
    assert splitter.insertion_loss_db is None  # splitter uses per-output, not generic
    # no merged/ideal split-loss field exists on the profile
    assert not hasattr(splitter, "ideal_split_loss_db")
    assert not hasattr(splitter, "total_split_loss_db")


def test_edfa_fields(catalog):
    edfa = catalog.components["edfa-course-example"]
    assert edfa.kind == "edfa"
    assert edfa.operating_band == "C"
    assert edfa.gain_range_db == (5.0, 30.0)
    assert edfa.target_gain_db == 25.0
    # noise figure / max output power not given by any source -> stay None so the
    # constraint checks report not_evaluated; never invented.
    assert edfa.noise_figure_db is None
    assert edfa.max_output_power_dbm is None


def test_regenerator_3r_fields(catalog):
    regen = catalog.components["regenerator-3r-idealized"]
    assert regen.kind == "regenerator-3r"
    assert regen.idealized is True  # mandatory planning label (plan §6.4)
    assert regen.resets_impairments == ("chromatic_dispersion",)
    assert regen.supported_rates_gbps == (2.5, 10.0)
    assert regen.supported_bands == ("C",)
