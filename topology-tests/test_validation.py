"""Negative validation matrix (plan §3.4): every rule class must catch its
mutation. One focused mutation per rule class, plus a positive control that the
tracked fixture validates clean.
"""

import pytest

from conftest import FIXTURE, classes_of
from canonical import load_topology, validate_topology


def test_positive_control_fixture_is_valid():
    errors = validate_topology(load_topology(FIXTURE))
    assert errors == [], f"tracked fixture must validate clean, got: {errors}"


def test_duplicate_ids(mutated):
    mutated["nodes"].append(dict(mutated["nodes"][0]))  # second node id R1
    errors = validate_topology(mutated)
    assert "duplicate_id" in classes_of(errors)
    assert any("duplicate node id 'R1'" in e for e in errors)


def test_duplicate_link_ids(mutated):
    mutated["links"].append(dict(mutated["links"][0]))
    errors = validate_topology(mutated)
    assert "duplicate_id" in classes_of(errors)


def test_dangling_endpoint_undeclared_node(mutated):
    mutated["links"][0]["endpoints"][1]["node"] = "R9"  # never declared
    errors = validate_topology(mutated)
    assert "dangling_endpoint" in classes_of(errors)
    assert any("'R9'" in e for e in errors)


def test_dangling_endpoint_unknown_link_in_degree_map(mutated):
    mutated["nodes"][0]["ports"]["degrees"].append({"link": "L-NOPE", "port": 7})
    errors = validate_topology(mutated)
    assert "dangling_endpoint" in classes_of(errors)


def test_invalid_port_map_non_positive(mutated):
    mutated["nodes"][0]["ports"]["degrees"][0]["port"] = 0
    errors = validate_topology(mutated)
    assert "invalid_port_map" in classes_of(errors)


def test_invalid_port_map_duplicate_on_node(mutated):
    # R1 already has degree ports 1 and 2; add_drop port 3 -> collide with a new degree at 3
    mutated["nodes"][0]["ports"]["degrees"].append({"link": "L-R1-R3", "port": 3})
    errors = validate_topology(mutated)
    assert "invalid_port_map" in classes_of(errors)
    assert any("declared twice" in e for e in errors)


def test_invalid_port_map_link_disagrees_with_node_map(mutated):
    # Link endpoint says port 9; R1's degree map says port 1 for this link.
    mutated["links"][0]["endpoints"][0]["port"] = 9
    errors = validate_topology(mutated)
    assert "invalid_port_map" in classes_of(errors)


def test_asymmetric_directional_link(mutated):
    mutated["links"][0]["directionality"] = "unidirectional"
    errors = validate_topology(mutated)
    assert "asymmetric_directional_link" in classes_of(errors)


def test_unsupported_spectrum_slot_outside_band(mutated):
    mutated["spectrum"]["start_frequency_hz"] = 200_000_000_000_000  # > C-band f_max
    errors = validate_topology(mutated)
    assert "unsupported_spectrum" in classes_of(errors)
    assert any("outside declared band" in e for e in errors)


def test_unsupported_spectrum_width_ne_spacing(mutated):
    mutated["spectrum"]["slot_width_hz"] = 75_000_000_000
    errors = validate_topology(mutated)
    assert "unsupported_spectrum" in classes_of(errors)
    assert any("!= channel_spacing_hz" in e for e in errors)


def test_unsupported_spectrum_multi_slot(mutated):
    mutated["spectrum"]["slots_per_lightpath"] = 2
    errors = validate_topology(mutated)
    assert "unsupported_spectrum" in classes_of(errors)


def test_unsupported_spectrum_roll_off_out_of_range(mutated):
    mutated["spectrum"]["roll_off"] = 1.2
    errors = validate_topology(mutated)
    assert "unsupported_spectrum" in classes_of(errors)


def test_amplifier_placement_missing(mutated):
    del mutated["links"][0]["amplifier"]
    errors = validate_topology(mutated)
    assert "amplifier_placement" in classes_of(errors)


def test_amplifier_placement_gain_outside_variety_range(mutated):
    mutated["links"][0]["amplifier"]["gain_db"] = 30.0  # std_medium_gain max is 26
    errors = validate_topology(mutated)
    assert "amplifier_placement" in classes_of(errors)
    assert any("outside std_medium_gain range" in e for e in errors)


def test_amplifier_placement_design_rule_violation(mutated):
    # gain 17 != 80 km * 0.2 dB/km = 16 (declared design rule)
    mutated["links"][0]["amplifier"]["gain_db"] = 17.0
    mutated["links"][0]["amplifier"]["gain_range_db"] = [15.0, 26.0]
    errors = validate_topology(mutated)
    assert "amplifier_placement" in classes_of(errors)
    assert any("design rule" in e for e in errors)


def test_amplifier_placement_unknown_variety(mutated):
    mutated["links"][0]["amplifier"]["edfa_variety"] = "magic_amp"
    errors = validate_topology(mutated)
    assert "amplifier_placement" in classes_of(errors)


def test_invalid_units_ranges_length(mutated):
    mutated["links"][0]["fiber"]["length_km"] = "eighty"
    errors = validate_topology(mutated)
    assert "invalid_units_ranges" in classes_of(errors)


def test_invalid_units_ranges_negative_length(mutated):
    mutated["links"][0]["fiber"]["length_km"] = -80.0
    errors = validate_topology(mutated)
    assert "invalid_units_ranges" in classes_of(errors)


def test_invalid_units_ranges_unknown_fiber_type(mutated):
    mutated["links"][0]["fiber"]["fiber_type"] = "G652D-custom"
    errors = validate_topology(mutated)
    assert "invalid_units_ranges" in classes_of(errors)


def test_missing_provenance_record_removed(mutated):
    recs = mutated["provenance"]["records"]
    mutated["provenance"]["records"] = [
        r for r in recs if r["parameter"] != "fiber.loss_db_per_km"
    ]
    errors = validate_topology(mutated)
    assert "missing_provenance" in classes_of(errors)
    assert any("fiber.loss_db_per_km" in e for e in errors)


def test_missing_provenance_field(mutated):
    del mutated["provenance"]["records"][0]["uncertainty"]
    errors = validate_topology(mutated)
    assert "missing_provenance" in classes_of(errors)


def test_missing_provenance_bad_source_type(mutated):
    mutated["provenance"]["records"][0]["source_type"] = "vibes"
    errors = validate_topology(mutated)
    assert "missing_provenance" in classes_of(errors)


def test_missing_roadm_insertion_loss_provenance(mutated):
    # TASK-A2-003: roadm_model.insertion_loss_db is an explicit field with a
    # REQUIRED provenance record — deleting the record must fail validation.
    mutated["provenance"]["records"] = [
        r
        for r in mutated["provenance"]["records"]
        if r["parameter"] != "roadm_model.insertion_loss_db"
    ]
    errors = validate_topology(mutated)
    assert "missing_provenance" in classes_of(errors)
    assert any("roadm_model.insertion_loss_db" in e for e in errors)


def test_unrepresentable_target_name(mutated):
    mutated["nodes"][0]["id"] = "R1 site!"  # space + punctuation: not mn/GNPy/ONOS-safe
    errors = validate_topology(mutated)
    assert "unrepresentable_target_name" in classes_of(errors)


def test_unrepresentable_terminal_name(mutated):
    mutated["terminals"][0]["id"] = "T R1"
    errors = validate_topology(mutated)
    assert "unrepresentable_target_name" in classes_of(errors)
