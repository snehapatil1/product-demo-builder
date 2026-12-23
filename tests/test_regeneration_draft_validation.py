"""Regenerated drafts must match the verified replay and shared script schema."""
import copy
import pytest
from core import history


def valid():
    steps = [{'step_id': 1, 'instruction': 'Open', 'expected_screen': 'Home', 'action': 'click', 'target': '#open', 'value': None}]
    log = [{'step_id': 1, 'status': 'ok', 'start_s': 0.0, 'end_s': 2.0}]
    draft = {'status': 'draft', 'audience': 'new_user', 'preset': 'website_3min', 'segments': [
        {'segment_id': 1, 'step_id': 1, 'start_s': 0.0, 'end_s': 2.0, 'narration': 'Open the page.',
         'sources': [], 'supported': False, 'support_reason': '', 'approved': False}]}
    brief = {'audience': 'new_user', 'preset': 'website_3min'}
    return steps, log, draft, brief


def test_complete_draft_accepted():
    steps, log, draft, brief = valid()
    history._validate_staged_draft(steps, steps, log, draft, brief)


@pytest.mark.parametrize('case', ['changed_action', 'changed_instruction', 'bad_time', 'missing_narration', 'approved', 'audience', 'preset', 'duplicate_id', 'sources'])
def test_invalid_draft_rejected(case):
    original, log, draft, brief = valid()
    staged = copy.deepcopy(original)
    segment = draft['segments'][0]
    if case == 'changed_action': staged[0]['action'] = 'type'
    if case == 'changed_instruction': staged[0]['instruction'] = 'Delete'
    if case == 'bad_time': segment['end_s'] = -1
    if case == 'missing_narration': segment['narration'] = ''
    if case == 'approved': segment['approved'] = True
    if case == 'audience': draft['audience'] = 'executive'
    if case == 'preset': draft['preset'] = 'social_60s'
    if case == 'duplicate_id':
        original.append(copy.deepcopy(original[0])); staged.append(copy.deepcopy(staged[0]))
        log.append(copy.deepcopy(log[0])); draft['segments'].append(copy.deepcopy(segment))
    if case == 'sources': segment['sources'] = 'not a list'
    with pytest.raises(ValueError):
        history._validate_staged_draft(original, staged, log, draft, brief)
