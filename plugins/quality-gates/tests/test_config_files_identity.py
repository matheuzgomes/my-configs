import pytest

from quality_gates.config_files import _identity


@pytest.mark.parametrize(
    ("row", "expected"),
    [
        ({"id": "a"}, "a"),
        ({"name": "web"}, "web"),
        ({"id": ["a", "b"]}, "a,b"),
        ({"x": 1}, ""),
    ],
    ids=["id-text", "name-text", "id-list-joined", "no-identity-field-empty"],
)
def test_identity_is_first_identity_field_as_text(row: dict[str, object], expected: str) -> None:
    assert _identity(row) == expected
