from quality_gates.config_files import _flatten_rows, _named_rows


def test_each_row_is_flattened_under_its_name_with_a_presence_marker():
    flat: dict[str, object] = {}

    _flatten_rows([{"id": "a", "value": 1}], "tool.x", flat)

    assert flat == {"tool.x.a.@": True, "tool.x.a.id": "a", "tool.x.a.value": 1}


def test_rows_without_an_identity_are_named_by_position():
    assert [name for name, _ in _named_rows([{"value": 1}, {"id": "a"}])] == ["0", "a"]


def test_repeated_identities_are_numbered_from_the_second_occurrence():
    assert [name for name, _ in _named_rows([{"id": "a"}, {"id": "a"}, {"id": "b"}])] == ["a", "a#2", "b"]


def test_named_rows_pair_each_name_with_its_own_row():
    rows = [{"repo": "a"}, {"repo": "a"}, {}]

    assert _named_rows(rows) == [("a", rows[0]), ("a#2", rows[1]), ("2", rows[2])]
