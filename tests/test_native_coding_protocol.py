"""Native formatting cannot authorize shell/file tools or hide failed-call usage."""
import json
from dataclasses import replace

import pytest

from ai4swe import coding_protocol, engine, subscriptions
from ai4swe.demo import ScriptedProvider, demo_batch
from ai4swe.providers import ProviderError, Reply
from ai4swe.schema import Limits, canonical, plan


def stream(enforce=False):
    action = {'action': 'report', 'path': '', 'text': 'ready'}
    final = {'type': 'result', 'subtype': 'success', 'num_turns': 2 + int(enforce),
             'structured_output': action, 'permission_denials': [],
             'modelUsage': {'claude-haiku-5-5': {'inputTokens': 2, 'cacheCreationInputTokens': 30,
                 'cacheReadInputTokens': 40, 'outputTokens': 50}},
             'usage': {'input_tokens': 2, 'cache_creation_input_tokens': 30,
                       'cache_read_input_tokens': 40, 'output_tokens': 50}}
    events = [{'type': 'system', 'subtype': 'init', 'tools': ['StructuredOutput'], 'mcp_servers': []}]
    if enforce:
        events.append({'type': 'user', 'message': {'content': [{'type': 'text', 'text':
            '[structured-output-enforce] You MUST call the StructuredOutput tool to complete this request. Call this tool now.'}]}})
    events += [{'type': 'assistant', 'message': {'content': [{'type': 'tool_use', 'id': 'format-1',
                'name': 'StructuredOutput', 'input': action}]}},
               {'type': 'user', 'message': {'content': [{'type': 'tool_result', 'tool_use_id': 'format-1',
                'content': 'Structured output provided successfully'}]}}, final]
    return events


def parse(events):
    return subscriptions.parse_reply('claude-subscription', '\n'.join(map(json.dumps, events)),
        'claude-haiku-5-5', 'medium', strict=True, response_schema=coding_protocol.schema('worker'))


@pytest.mark.parametrize('enforce', [False, True])
def test_only_attested_formatter_can_finish_a_claude_action(enforce):
    reply = parse(stream(enforce))
    assert json.loads(reply.text)['action'] == 'report'
    assert reply.native_turns == 2 + int(enforce)
    assert reply.input_tokens == 72 and reply.output_tokens == 50
    assert reply.actual_usd is None


@pytest.mark.parametrize('violation', ['bash', 'mcp', 'tool_result', 'changed_output', 'extra_turn', 'extra_message'])
def test_formatting_exception_does_not_admit_native_execution_or_unattested_turns(violation):
    events = stream()
    if violation == 'bash':
        events[1]['message']['content'][0]['name'] = 'Bash'
    elif violation == 'mcp':
        events[0]['mcp_servers'] = [{'name': 'unexpected'}]
    elif violation == 'tool_result':
        events[2]['message']['content'][0]['tool_use_id'] = 'different-call'
    elif violation == 'changed_output':
        events[-1]['structured_output'] = {'action': 'done', 'path': '', 'text': 'changed'}
    elif violation == 'extra_turn':
        events[-1]['num_turns'] = 3
    else:
        events.insert(1, {'type': 'user', 'message': {'content': [{'type': 'text', 'text': 'run a shell'}]}})
    with pytest.raises(ProviderError):
        parse(events)
    # Rejection remains rejection; independently recovered counters only account for delivery.
    assert subscriptions.terminal_usage('claude-subscription', '\n'.join(map(json.dumps, events)),
                                       'claude-haiku-5-5', 'medium') == (72, 50)


def test_missing_or_inconsistent_terminal_usage_stays_unknown():
    for change in ['missing_result', 'mismatch', 'boolean']:
        events = stream()
        if change == 'missing_result':
            events.pop()
        elif change == 'mismatch':
            events[-1]['usage']['output_tokens'] = 51
        else:
            events[-1]['usage']['output_tokens'] = True
        assert subscriptions.terminal_usage('claude-subscription', '\n'.join(map(json.dumps, events)),
                                           'claude-haiku-5-5', 'medium') is None


def google_stream(turns=2):
    schema = coding_protocol.schema('leader', initial=True)
    events = [{'event': 'init', 'conversation_id': 'fresh',
               'init': {'model': 'gemini-4-hydrogen-medium'}}]
    for _i in range(turns):
        for kind in ['user_input', 'agent_response']:
            events.append({'event': 'step_update', 'step_update': {'conversation_id': 'fresh',
                'state': 'DONE', 'step_type': kind, 'step_index': len(events)}})
    events += [{'event': 'step_update', 'step_update': {'conversation_id': 'fresh',
        'state': 'DONE', 'step_type': 'finish'}},
        {'event': 'result', 'result': {'num_turns': turns, 'status': 'SUCCESS', 'json_schema': schema,
            'structured_output': {'action': 'delegate', 'path': '', 'text': 'ready'},
            'usage': {'input_tokens': 12313, 'output_tokens': 179, 'cache_read_tokens': 8047}}}]
    return events, schema


@pytest.mark.parametrize('turns', [1, 2])
def test_google_schema_turns_keep_all_cached_context_and_reject_other_steps(turns):
    events, schema = google_stream(turns)
    def wire():
        return '\n'.join(map(json.dumps, events))
    reply = subscriptions.parse_reply('google-subscription', wire(), 'gemini-4-hydrogen', 'medium',
                                       strict=True, response_schema=schema)
    assert reply.input_tokens == 20360 and reply.native_input_tokens == 12313
    assert reply.native_turns == turns and reply.cache_tokens == 8047
    assert subscriptions.terminal_usage('google-subscription', wire(), 'gemini-4-hydrogen', 'medium') == (20360, 179)
    events[1]['step_update']['step_type'] = 'run_command'
    with pytest.raises(ProviderError, match='native tool'):
        subscriptions.parse_reply('google-subscription', wire(), 'gemini-4-hydrogen', 'medium',
                                    strict=True, response_schema=schema)


def test_google_schema_requires_matching_attestation_and_a_bounded_number_of_turns():
    for cause in ['wrong_schema', 'extra_turn']:
        events, schema = google_stream(3 if cause == 'extra_turn' else 2)
        if cause == 'wrong_schema':
            events[-1]['result']['json_schema'] = {}
        with pytest.raises(ProviderError, match='attested/bounded'):
            subscriptions.parse_reply('google-subscription', '\n'.join(map(json.dumps, events)),
                'gemini-4-hydrogen', 'medium', strict=True, response_schema=schema)


@pytest.mark.parametrize('invalid', [True, -1, '12'])
def test_google_cache_addition_cannot_hide_invalid_native_input_counter(invalid):
    events, schema = google_stream()
    events[-1]['result']['usage']['input_tokens'] = invalid
    wire = '\n'.join(map(json.dumps, events))
    assert subscriptions.terminal_usage('google-subscription', wire, 'gemini-4-hydrogen', 'medium') is None
    with pytest.raises(ProviderError, match='cache counter'):
        subscriptions.parse_reply('google-subscription', wire, 'gemini-4-hydrogen', 'medium',
                                    strict=True, response_schema=schema)


def test_selected_frozen_row_cannot_execute_neighboring_conditions(tmp_path):
    batch = demo_batch(1, task_ids=['code-clamp'])
    selected = plan(batch)[1]['run_id']
    result = engine.run_batch(batch, tmp_path / 'one', provider_factory=ScriptedProvider,
                              selected_run_ids=[selected])
    assert len(result) == 1 and result[0]['run_id'] == selected
    assert [p.name for p in (tmp_path / 'one/attempts').iterdir()] == [selected]
    with pytest.raises(ValueError, match='unique frozen'):
        engine.run_batch(batch, tmp_path / 'bad', selected_run_ids=['undeclared'])


def test_overlong_native_output_cannot_execute_a_pending_action(tmp_path):
    batch = demo_batch(1, task_ids=['code-clamp'])
    batch = replace(batch, protocol=coding_protocol.VERSION,
                    models=tuple(replace(m, context=131072) for m in batch.models),
                    limits=Limits(output_tokens=100, tokens=500000))
    row = next(r for r in plan(batch) if not r['leader'])

    class Overlong:
        def complete(self, *args):
            return Reply(canonical({'action': 'files.write', 'path': 'solution.py', 'text': 'bad'}), 10, 101)

    result = engine.run_one(batch, row, tmp_path / 'run', lambda _: Overlong())
    assert result['status'] == 'output_token_overrun' and result['tokens'] == 111
    assert result['tool_calls'] == 0


def test_leader_cannot_finish_before_an_assigned_worker_reports(tmp_path):
    batch = demo_batch(1, task_ids=['code-clamp'])
    batch = replace(batch, protocol=coding_protocol.VERSION,
                    models=tuple(replace(m, context=131072) for m in batch.models), limits=Limits(turns=1, tokens=500000))
    row = next(r for r in plan(batch) if r['leader'])

    class Premature:
        def complete(self, *args):
            return Reply(canonical({'action': 'done', 'path': '', 'text': 'ready'}), 10, 10)

    result = engine.run_one(batch, row, tmp_path / 'run', lambda _: Premature())
    events = [json.loads(line) for line in (tmp_path / 'run/trajectory.jsonl').read_text().splitlines()]
    assert result['status'] == 'turn_limit'
    assert any(e['event'] == 'protocol_error' and 'worker' in e['error'] for e in events)


@pytest.mark.parametrize('rewrite', [False, True])
def test_solo_cannot_finish_without_testing_the_current_candidate(tmp_path, rewrite):
    batch = demo_batch(1, task_ids=['code-clamp'])
    actions = ([{'action': 'code.test', 'path': '', 'text': ''},
                {'action': 'files.write', 'path': 'solution.py', 'text': 'def clamp(*args): return 0\n'}] if rewrite else [])
    actions.append({'action': 'done', 'path': '', 'text': 'ready'})
    batch = replace(batch, protocol=coding_protocol.VERSION,
                    models=tuple(replace(m, context=131072) for m in batch.models),
                    limits=Limits(turns=len(actions), tokens=500000))
    row = next(r for r in plan(batch) if not r['leader'])
    observed = []

    class Unchecked:
        def complete(self, messages, *args):
            observed.append(messages[0]['response_schema']['properties']['action']['enum'])
            return Reply(canonical(actions[len(observed) - 1]), 10, 10)

    result = engine.run_one(batch, row, tmp_path / 'run', lambda _: Unchecked())
    events = [json.loads(line) for line in (tmp_path / 'run/trajectory.jsonl').read_text().splitlines()]
    assert result['status'] == 'turn_limit' and 'done' not in observed[-1]
    assert any(e['event'] == 'protocol_error' and 'code.test' in e['error'] for e in events)
    if rewrite:
        assert 'done' in observed[1]  # Testing the old candidate never authorizes finishing a rewritten one.
