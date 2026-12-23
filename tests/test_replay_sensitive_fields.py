"""Replay refuses obvious credential entry without emitting the supplied text."""
import pytest
from core import capture


@pytest.mark.parametrize('target', ['#password', 'label=Password', 'input[name="passwd"]', 'label=Username', 'input[type="email"]'])
def test_sensitive_field_refused(target):
    with pytest.raises(ValueError, match='credential'):
        capture.validate_replay_steps([{'action': 'type', 'target': target, 'value': 'synthetic-value'}], 'https://example.test')
