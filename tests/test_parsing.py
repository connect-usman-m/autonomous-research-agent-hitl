import pytest

from research_agent.services.parsing import parse_json_response


def test_bare_json():
    assert parse_json_response('{"a": 1}') == {"a": 1}


def test_fenced_json():
    assert parse_json_response('```json\n{"a": 1}\n```') == {"a": 1}


def test_json_with_surrounding_text():
    assert parse_json_response('Here you go: {"a": 1} hope it helps') == {"a": 1}


def test_garbage_raises():
    with pytest.raises(ValueError):
        parse_json_response("no json here")
