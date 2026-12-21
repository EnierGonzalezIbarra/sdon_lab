"""Real catalogue loads; schema-version / duplicate-id / hash rules hold."""

from __future__ import annotations

import pytest
import yaml

from optical_engineering.catalog import load_catalog
from optical_engineering.errors import ProfileNotFoundError, ProfileSchemaError
from optical_engineering.profile import load_fiber_profile, parse_fiber_profile


def test_real_catalogue_is_complete(catalog):
    assert len(catalog.fibers) == 7
    assert len(catalog.components) == 5
    for fiber_id in catalog.fibers:
        assert load_fiber_profile(fiber_id).profile_id == fiber_id
    for component_id, component in catalog.components.items():
        assert component.component_id == component_id


def test_unknown_profile_id_raises_typed_error():
    with pytest.raises(ProfileNotFoundError) as excinfo:
        load_fiber_profile("no-such-fiber")
    assert "profile_not_found" in str(excinfo.value)


def test_schema_version_rejected(fixture_text):
    doc = yaml.safe_load(fixture_text("unsupported-schema-version-fiber.yaml"))
    with pytest.raises(ProfileSchemaError) as excinfo:
        parse_fiber_profile(doc)
    assert "unsupported_schema_version" in str(excinfo.value)


def test_duplicate_id_rejected_across_files(tmp_catalog, fixture_text):
    same = fixture_text("valid-fiber.yaml")  # profile_id: fixture-valid-fiber
    with pytest.raises(ProfileSchemaError) as excinfo:
        tmp_catalog({"fibers/a.yaml": same, "fibers/b.yaml": same})
    assert "duplicate_id" in str(excinfo.value)


def test_same_profile_loaded_twice_is_identical():
    first = load_catalog()
    second = load_catalog()
    # same bytes -> same sha256 (gate G2 criterion 3)
    assert first.fiber_sha256 == second.fiber_sha256
    assert first.component_sha256 == second.component_sha256
    # frozen dataclass equality -> identical values
    assert first.fibers["course-g652"] == second.fibers["course-g652"]


def test_hash_changes_when_a_value_changes(tmp_catalog, fixture_text):
    base = fixture_text("valid-fiber.yaml")
    before = tmp_catalog({"fibers/f.yaml": base}).fiber_sha256["fixture-valid-fiber"]
    changed = base.replace("value: 0.5", "value: 0.6")
    after = tmp_catalog({"fibers/f.yaml": changed}).fiber_sha256["fixture-valid-fiber"]
    assert before != after


def test_impossible_coverage_min_greater_than_max(fixture_text):
    doc = yaml.safe_load(fixture_text("impossible-range-coverage-fiber.yaml"))
    with pytest.raises(ProfileSchemaError) as excinfo:
        parse_fiber_profile(doc)
    assert "impossible_range" in str(excinfo.value)
