"""Vision verification must not treat string or numeric values as true."""
import pytest
from core.verifier import _parse_reply


@pytest.mark.parametrize('reply', ['{"matches":"false"}', '{"matches":"true"}', '{"matches":1}', '{"matches":null}'])
def test_non_boolean_verdict_fails_closed(reply):
    assert _parse_reply(reply)['matches'] is False


def test_boolean_verdicts_remain_valid():
    assert _parse_reply('{"matches":true}')['matches'] is True
    assert _parse_reply('{"matches":false}')['matches'] is False
