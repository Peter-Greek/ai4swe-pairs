"""Bounded postprocessing and quota-window followup; no LLM-based polling or retries."""
from __future__ import annotations

import argparse
import ctypes
import hashlib
import json
import os
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import psutil

from ai4swe import coding_study as study
from ai4swe import engine, vm, vm_clients
from ai4swe.providers import ProviderError
from ai4swe.safety import SafetyError
from ai4swe.schema import digest, write_json


def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def carryover(main_plan, main_state, followup):
    usage = main_state['usage_by_model']
    luna = usage['luna-medium']
    if luna['unknown_calls']:
        raise SafetyError('Luna has an uncounted prior call; no new delivery is allowed')
    if followup['max_tokens'] + luna['conservative_charge'] > main_plan['model_token_allocations']['luna-medium']:
        raise SafetyError('Followup exceeds the unused Luna allocation')
    if sum(v['conservative_charge'] for v in usage.values()) + followup['max_tokens'] > main_plan['max_tokens']:
        raise SafetyError('Followup cannot fit the original shared token ceiling')
    if sum(v['requests'] for v in usage.values()) + followup['max_requests'] > main_plan['max_requests']:
        raise SafetyError('Followup cannot fit the original request ceiling')
    if any(r['leader'] is not None or r['worker'] != 'luna-medium' for r in followup['rows']):
        raise SafetyError('Only the declared Luna solo followup is admitted')
    if any(v for k, v in followup['model_token_allocations'].items() if k != 'luna-medium'):
        raise SafetyError('Other accounts cannot receive a redistributed allowance')


def run(main, output):
    from report_coding_study import export

    main, output = Path(main).resolve(), Path(output).resolve()
    plan, original = read(output / 'plan.json'), read(main / 'plan.json')
    end = datetime.fromisoformat(plan['deadline'])
    start_after = datetime.fromisoformat(plan['not_before'])
    owner = {'pid': os.getpid(), 'created': psutil.Process().create_time()}
    state = {'phase': 'waiting-for-main', 'owner': owner, 'started_at': engine.now(),
             'not_before': plan['not_before'], 'deadline': plan['deadline'], 'quota_check_interval_seconds': 1800}
    owned_vm = None

    def save(**values):
        state.update(values)
        write_json(output / 'controller-state.json', state)

    def integrity():
        if engine.source_hash() != plan['source_hash'] or plan['source_hash'] != original['source_hash']:
            raise SafetyError('Frozen source changed; deferred inference blocked')
        if hashlib.sha256(Path(__file__).read_bytes()).hexdigest() != plan['controller_sha256']:
            raise SafetyError('Deferred controller changed after freeze')
        analysis = Path(__file__).with_name('report_coding_study.py')
        if hashlib.sha256(analysis.read_bytes()).hexdigest() != plan['analysis_sha256']:
            raise SafetyError('Deferred analysis changed after freeze')
        if plan['plan_hash'] != digest({k: v for k, v in plan.items() if k != 'plan_hash'}):
            raise SafetyError('Followup plan integrity mismatch')
        if (output / 'STOP').exists() or (main / 'STOP').exists():
            raise SafetyError('Explicit stop prevents deferred delivery')

    try:
        if os.name == 'nt':
            ctypes.windll.kernel32.SetThreadExecutionState(0x80000001)
        integrity()
        save()
        while not (main / 'completion.json').exists():
            integrity()
            if datetime.now(UTC) >= end:
                raise SafetyError('Main collection has not finished before the hard deadline')
            permits = sorted(main.glob('cells/*/permit.json'))
            if permits:
                parent = read(permits[0]).get('controller_owner')
                if parent:
                    try:
                        if abs(psutil.Process(parent['pid']).create_time() - parent['created']) > .01:
                            raise SafetyError('Main controller PID was replaced')
                    except psutil.Error:
                        raise SafetyError('Main controller exited without durable completion') from None
            time.sleep(20)
        summary = export(main)
        main_state = read(main / 'completion.json')
        if main_state.get('phase') != 'finished' or not summary['state_accounting_matches_ledgers']:
            raise SafetyError('Main completion/accounting must reconcile before followup')
        for path in main.glob('cells/*/ledger.json'):
            ledger = read(path)
            if ledger.get('in_flight_model') == 'luna-medium' and (ledger.get('unknown_usage') or ledger.get('in_flight')):
                raise SafetyError('Uncertain original Luna ledger cannot be cleared by a new quota window')
        carryover(original, main_state, plan)
        save(phase='waiting-for-quota-reset', main_results=summary['result_available'],
             main_workflow_passes=summary['successful_workflows'])
        while datetime.now(UTC) < start_after:
            integrity()
            if datetime.now(UTC) >= end:
                raise SafetyError('Quota reset is outside the collection deadline')
            time.sleep(min(30, max(.1, (start_after - datetime.now(UTC)).total_seconds())))
        while datetime.now(UTC) + timedelta(seconds=study.LIMITS.seconds + 90) < end:
            integrity()
            current = vm.active(vm.home())
            if owned_vm is None and current and current.get('running'):
                for _ in range(45):
                    time.sleep(1)
                    current = vm.active(vm.home())
                    if not current or not current.get('running'):
                        break
            if not current or not current.get('running'):
                current = vm.start(vm.home(), 'login', minutes=min(240, int((end - datetime.now(UTC)).total_seconds() / 60)),
                                   visible=False, profile='power', accelerator='whpx')
                owned_vm = current['run']
                for _ in range(45):
                    try:
                        if vm.ssh(vm.home(), 'true', timeout=8)['exit_code'] == 0:
                            break
                    except (TimeoutError, OSError):
                        pass
                    time.sleep(1)
                else:
                    raise SafetyError('Deferred account VM did not become ready')
            if current['run'] != owned_vm:
                raise SafetyError('A different VM session exists; deferred controller will not take it over')
            study.bind_account()
            try:
                identity = vm_clients.identity(study.models()[0])
            except ProviderError as exc:
                if 'quota ceiling' not in str(exc):
                    raise
                save(phase='waiting-for-quota', next_quota_check=(datetime.now(UTC) + timedelta(minutes=30)).isoformat())
                until = min(end, datetime.now(UTC) + timedelta(minutes=30))
                while datetime.now(UTC) < until:
                    integrity()
                    time.sleep(min(30, max(.1, (until - datetime.now(UTC)).total_seconds())))
                continue
            if study.runtime_config(identity) != plan['frozen_cli_configs']['luna-medium']:
                raise SafetyError('Luna runtime changed since the admitted baseline')
            save(phase='running-luna', inference_started_at=engine.now())
            result = study.run(output)
            followup_summary = export(output)
            save(phase='finished', followup_results=followup_summary['result_available'],
                 followup_workflow_passes=followup_summary['successful_workflows'], run_fatal=result.get('fatal'))
            break
        else:
            save(phase='finished-without-followup', reason='Deadline cannot fit another full workflow')
    except BaseException as exc:
        save(phase='stopped', error=type(exc).__name__ + ': ' + str(exc))
    finally:
        current = vm.active(vm.home())
        if owned_vm and current and current.get('running') and current['run'] == owned_vm:
            vm.request(vm.home(), 'stop')
            for _ in range(45):
                current = vm.active(vm.home())
                if not current or not current.get('running') or current['run'] != owned_vm:
                    break
                time.sleep(1)
        if os.name == 'nt':
            ctypes.windll.kernel32.SetThreadExecutionState(0x80000000)
        save(finished_at=engine.now(), owned_vm_stopped=not (current and current.get('running') and current['run'] == owned_vm))
        summaries = {str(folder): read(folder / 'summary.json') if (folder / 'summary.json').exists() else None
                     for folder in (main, output)}
        write_json(output / 'overnight-summary.json', {'controller': state, 'cohorts': summaries,
            'interpretation': 'Separate quota-window cohorts; original skipped rows remain censored. No rankings or merged balanced-repeat claim.'})
    return state


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--main', required=True)
    parser.add_argument('--output', required=True)
    args = parser.parse_args()
    print(json.dumps(run(args.main, args.output), indent=2))
