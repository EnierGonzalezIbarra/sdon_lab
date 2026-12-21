"""Provenance-record validation: the frozen record shape and citation rules."""

from __future__ import annotations

import pytest
import yaml

from optical_engineering.errors import ProfileSchemaError, ProvenanceError
from optical_engineering.profile import parse_fiber_profile


def _parse(fixture_text, name):
    return parse_fiber_profile(yaml.safe_load(fixture_text(name)))


def test_missing_provenance(fixture_text):
    with pytest.raises(ProvenanceError) as excinfo:
        _parse(fixture_text, "missing-provenance-fiber.yaml")
    assert "missing_source" in str(excinfo.value)


def test_invalid_source_category(fixture_text):
    with pytest.raises(ProvenanceError) as excinfo:
        _parse(fixture_text, "invalid-source-category-fiber.yaml")
    assert "invalid_source_category" in str(excinfo.value)


def test_standard_source_without_revision_and_url(fixture_text):
    with pytest.raises(ProvenanceError) as excinfo:
        _parse(fixture_text, "missing-citation-standard-fiber.yaml")
    message = str(excinfo.value)
    assert "missing_revision" in message
    assert "missing_url" in message


def test_synthetic_without_extraction_note(fixture_text):
    with pytest.raises(ProvenanceError) as excinfo:
        _parse(fixture_text, "synthetic-without-note-fiber.yaml")
    assert "synthetic_without_note" in str(excinfo.value)


def test_unresolvable_spectral_point_source(fixture_text):
    # a spectral point whose `source` id does not resolve -> ProfileSchemaError
    # (NOT ProvenanceError): the record itself is fine, the reference is not.
    with pytest.raises(ProfileSchemaError) as excinfo:
        _parse(fixture_text, "unresolvable-source-fiber.yaml")
    assert "unresolvable_source" in str(excinfo.value)
