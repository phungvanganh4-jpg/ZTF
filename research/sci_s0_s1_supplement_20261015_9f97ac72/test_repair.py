"""Fixed synthetic guard/ledger tests. No estimator is constructed or fitted."""
import ast
import copy
import hashlib
import json
import math
import os
import subprocess
import sys
import time
import zipfile
from pathlib import Path
from sci_core import FitLedger, canonical_json, digest_bytes, feature_matrix, learn_preprocessor, apply_preprocessor
from core_qualification import CORE_P, value_hash
from stage_budget import StageBudget

ROOT = Path(__file__).resolve().parent
OUT = ROOT / 'no_fit_tests'
OUT.mkdir(exist_ok=False)
T0, CPU0 = time.perf_counter(), time.process_time()
RESULTS = []
CODE = {n: digest_bytes((ROOT/n).read_bytes()) for n in
        ('core_qualification.py', 'sci_core.py', 'stage_budget.py', 'future_fit_adapter.py', 'baseline_v2.py', 'test_repair.py')}


def case(name, inputs, expected, run):
    try:
        actual = run()
    except Exception as error:
        actual = {'exception': type(error).__name__, 'message': str(error)}
    RESULTS.append({'id': name, 'fixed_input': inputs, 'input_sha256': digest_bytes(canonical_json(inputs)),
                    'expected': expected, 'actual': actual, 'status': 'PASS' if actual == expected else 'FAIL',
                    'code_sha256': CODE, 'scope': 'SYNTHETIC_NO_ESTIMATOR_FIT'})


def rejected(fn, expected_fragment):
    try:
        fn()
    except (ValueError, OSError) as error:
        return {'rejected': expected_fragment in str(error), 'reason': expected_fragment}
    return {'rejected': False}


CORE = CORE_P[0]
CHECKS = {key: True for key in ('r_filter_verified', 'same_photometry_method', 'relative_calibration_verified',
    'error_units_verified', 'window_members_disjoint', 'observation_opportunities_traceable',
    'window_type_known', 'noise_covariance_verified', 'negative_flux_preserved')}
CHECKS.update(valid_window_count=10, mean_flux=2., median_flux=2., mean_flux_snr=5., photometry_mode='FORCED')
COMMON = {'namespace': 'SYNTHETIC_ONLY_NOT_SCIENCE_APPROVAL', 'canonical_object_id': 'SYNTHETIC-001',
          'core_values': {CORE: .25}, 'qualification_checks': CHECKS, 'policy': 'SCI-20261015-v1'}
(OUT/'FIXTURE.json').write_bytes(canonical_json(COMMON))
COMMON_REF = {'file': 'no_fit_tests/FIXTURE.json', 'sha256': digest_bytes(canonical_json(COMMON))}
SEQ = 0


def fixture(value=.25, modifications=None):
    global SEQ
    SEQ += 1
    checks = dict(CHECKS); checks.update(modifications or {})
    evidence = {'version': 'SCI-20261015-v1', 'role': 'QUALIFICATION_EVIDENCE', 'namespace': 'SYNTHETIC_ONLY',
        'objects': {'SYNTHETIC-001': {'status': 'QUALIFIED', 'features': [CORE], 'feature_values': {CORE: .25},
            'feature_values_sha256': value_hash({CORE: .25}), 'checks': checks}}}
    raw = canonical_json(evidence)
    path = OUT/f'qualification_fixture_{SEQ:02}.json'; path.write_bytes(raw)
    sha = digest_bytes(raw)
    spec = {'group': 'P', 'formula': '(Q75(F)-Q25(F))/median(F)', 'unit': 'dimensionless',
            'input_range': 'SCI 4.2 unchanged', 'mask': 'SCI 4.2 unchanged', 'status': 'VERIFIED',
            'evidence_sha256': sha, 'code_sha256': CODE['core_qualification.py'],
            'test_ref': 'SYNTHETIC_ONLY', 'approver': 'SYNTHETIC_FIXTURE_NOT_REAL_APPROVAL', 'qualification_sha256': sha}
    registry = {'approved': {CORE: spec}, 'core_qualification': {'evidence_ref': str(path), 'sha256': sha}}
    rows = [{'canonical_object_id': 'SYNTHETIC-001', 'features': {CORE: value}, 'core_qualified': True}]
    return rows, registry


def fm(rows, registry): return feature_matrix(rows, registry, [CORE], ['P'])


rows, reg = fixture()
case('P_valid_bound_fixture', {'common': COMMON_REF}, [[.25]], lambda: fm(rows, reg))
for label, value in [('None', None), ('NaN', float('nan')), ('Inf', float('inf')), ('negative_Inf', -float('inf')),
                     ('string_numeric', '.25'), ('boolean', True), ('list', [.25]), ('dictionary', {'v': .25})]:
    rows, reg = fixture(value)
    case('P_reject_' + label, {'common': COMMON_REF, 'core_qualified': True, 'value_representation': label},
         {'rejected': True, 'reason': 'CORE_P_MISSING_OR_INVALID'},
         lambda: rejected(lambda: fm(rows, reg), 'CORE_P_MISSING_OR_INVALID'))
rows, reg = fixture(); reg.pop('core_qualification')
case('boolean_without_evidence', {'common': COMMON_REF, 'remove': 'core_qualification'},
     {'rejected': True, 'reason': 'CORE_EVIDENCE_REQUIRED'}, lambda: rejected(lambda: fm(rows, reg), 'CORE_EVIDENCE_REQUIRED'))
rows, reg = fixture(); reg['core_qualification']['sha256'] = '0'*64
case('evidence_hash_mismatch', {'common': COMMON_REF, 'sha256': '0'*64},
     {'rejected': True, 'reason': 'CORE_EVIDENCE_HASH'}, lambda: rejected(lambda: fm(rows, reg), 'CORE_EVIDENCE_HASH'))
rows, reg = fixture(); rows[0]['canonical_object_id'] = 'OTHER_SYNTHETIC_OBJECT'
case('object_identity_binding', {'common': COMMON_REF, 'object': 'OTHER_SYNTHETIC_OBJECT'},
     {'rejected': True, 'reason': 'CORE_OBJECT_NOT_QUALIFIED'}, lambda: rejected(lambda: fm(rows, reg), 'CORE_OBJECT_NOT_QUALIFIED'))
rows, reg = fixture(.5)
case('feature_value_binding', {'common': COMMON_REF, 'value': .5},
     {'rejected': True, 'reason': 'CORE_VALUES_NOT_BOUND'}, lambda: rejected(lambda: fm(rows, reg), 'CORE_VALUES_NOT_BOUND'))
for change, reason in [({'valid_window_count': 9}, 'CORE_WINDOW_COUNT'), ({'mean_flux_snr': 4.99}, 'CORE_MEAN_SNR'),
        ({'mean_flux': 0}, 'CORE_NORMALIZATION:mean_flux'), ({'median_flux': -1}, 'CORE_NORMALIZATION:median_flux'),
        ({'relative_calibration_verified': False}, 'CORE_REQUIREMENT:relative_calibration_verified'),
        ({'window_members_disjoint': False}, 'CORE_REQUIREMENT:window_members_disjoint'),
        ({'noise_covariance_verified': False}, 'CORE_REQUIREMENT:noise_covariance_verified'),
        ({'photometry_mode': 'DETECTION_ONLY'}, 'CORE_COVERAGE_DENOMINATOR'),
        ({'photometry_mode': 'DETECTION_ONLY', 'qualified_opportunities': 79, 'available_opportunities': 100,
          'severe_truncation_excluded': True}, 'CORE_DETECTION_COVERAGE')]:
    rows, reg = fixture(modifications=change)
    case('qualification_' + reason, {'common': COMMON_REF, 'changes': change},
         {'rejected': True, 'reason': reason}, lambda: rejected(lambda: fm(rows, reg), reason))
change = {'photometry_mode': 'DETECTION_ONLY', 'qualified_opportunities': 80, 'available_opportunities': 100,
          'severe_truncation_excluded': True}
rows, reg = fixture(modifications=change)
case('coverage_boundary_80_percent', {'common': COMMON_REF, 'changes': change}, [[.25]], lambda: fm(rows, reg))
rows, reg = fixture(); reg['approved'][CORE]['group'] = 'Q'
case('P_cannot_relabel_as_auxiliary', {'common': COMMON_REF, 'group': 'Q'},
     {'rejected': True, 'reason': 'CORE_P_GROUP_RELABEL_FORBIDDEN'},
     lambda: rejected(lambda: feature_matrix(rows, reg, [CORE], ['Q']), 'CORE_P_GROUP_RELABEL_FORBIDDEN'))
rows, reg = fixture()
aux = dict(reg['approved'][CORE], group='Q', missing_policy='TRAIN_FOLD_MEDIAN_WITH_INDICATOR')
areg = {'approved': {'SYNTHETIC_AUX': aux}}
arows = [{'features': {'SYNTHETIC_AUX': None}, 'core_qualified': True}]
case('approved_auxiliary_missing_allowed', {'auxiliary': None, 'policy': 'TRAIN_FOLD_MEDIAN_WITH_INDICATOR'},
     [[None]], lambda: feature_matrix(arows, areg, ['SYNTHETIC_AUX'], ['Q']))
areg['approved']['SYNTHETIC_AUX'].pop('missing_policy')
case('unapproved_auxiliary_missing_rejected', {'auxiliary': None, 'policy': None},
     {'rejected': True, 'reason': 'AUX_MISSING_POLICY_NOT_APPROVED'},
     lambda: rejected(lambda: feature_matrix(arows, areg, ['SYNTHETIC_AUX'], ['Q']), 'AUX_MISSING_POLICY_NOT_APPROVED'))
case('auxiliary_train_only_imputation', {'train': [[1., None], [3., 10.]], 'valid': [[2., None]]},
     [[2., 10., 1.]], lambda: apply_preprocessor([[2., None]], learn_preprocessor([[1., None], [3., 10.]]), scale=False))
case('real_registry_still_empty', {'file': 'feature_registry_v1.json'}, {},
     lambda: json.loads((ROOT/'feature_registry_v1.json').read_bytes())['approved'])


class Clock:
    def __init__(self, utc=1000., mono=100.): self.utc, self.mono = utc, mono
    def advance(self, seconds): self.utc += seconds; self.mono += seconds


class FakeTimer:
    calls = []
    def __init__(self, seconds, callback): self.seconds = seconds; self.cancelled = False
    def start(self): self.calls.append(self.seconds)
    def cancel(self): self.cancelled = True


def init_stage(name):
    path = OUT/(name + '.jsonl')
    fit = OUT/(name + '_MOCK_FIT.jsonl')
    path.write_bytes(canonical_json({'event': 'INIT', 'version': 'SCI-20261015-v1', 'namespace': 'SIMULATION_NO_FIT',
                                    'wall_limit_seconds': 3600, 'fit_ledger_path': str(fit.resolve())}) + b'\n')
    return path, fit


def budget(path, fit, clock):
    return StageBudget(path, expected_path=path, fit_ledger_path=fit, namespace='SIMULATION_NO_FIT',
                       clock=lambda: clock.utc, monotonic=lambda: clock.mono, timer_factory=FakeTimer)


def all_phases():
    path, fit = init_stage('phases'); clock = Clock()
    with budget(path, fit, clock) as stage:
        for name, seconds in [('preprocess', 11), ('construction', 13), ('prediction', 17), ('saving', 19)]:
            stage.checkpoint(name); clock.advance(seconds)
    events = [json.loads(x) for x in path.read_bytes().splitlines()]
    return {'deadline': events[1]['deadline_utc'], 'controlled_seconds': events[-1]['controlled_operation_wall_seconds'],
            'phases': [e['phase'] for e in events if e['event'] == 'CHECKPOINT'], 'actual_fit': 0}
case('stage_all_controlled_phases', {'start': 1000, 'seconds': [11, 13, 17, 19], 'fake_timer': True},
     {'deadline': 4600., 'controlled_seconds': 60., 'phases': ['preprocess', 'construction', 'prediction', 'saving'], 'actual_fit': 0}, all_phases)


def failure_and_restart():
    path, fit = init_stage('restart'); clock = Clock()
    try:
        with budget(path, fit, clock):
            clock.advance(40)
            raise RuntimeError('SYNTHETIC_PREPROCESS_FAILURE')
    except RuntimeError:
        pass
    clock.advance(20)  # idle also charged, never a fresh 3600
    with budget(path, fit, clock) as stage:
        remaining = stage.remaining(); clock.advance(10)
    events = [json.loads(x) for x in path.read_bytes().splitlines()]
    return {'remaining_at_restart': remaining, 'deadlines': [x['deadline_utc'] for x in events if x['event'] == 'BEGIN'],
            'statuses': [x['status'] for x in events if x['event'] == 'END']}
case('failure_and_restart_keep_deadline', {'first_seconds': 40, 'idle': 20, 'second_seconds': 10},
     {'remaining_at_restart': 3540., 'deadlines': [4600., 4600.], 'statuses': ['FAILED', 'FINISHED']}, failure_and_restart)


def overrun():
    path, fit = init_stage('overrun'); clock = Clock()
    def work():
        with budget(path, fit, clock) as stage:
            clock.advance(3601); stage.checkpoint('save_complete')
    first = rejected(work, 'STAGE_WALL_BUDGET_EXHAUSTED')
    second = rejected(lambda: budget(path, fit, clock).__enter__(), 'STAGE_WALL_BUDGET_EXHAUSTED')
    return {'first': first['rejected'], 'restart': second['rejected']}
case('stage_overrun_and_restart_exhaustion', {'advance': 3601}, {'first': True, 'restart': True}, overrun)


def clock_rollback():
    path, fit = init_stage('rollback'); clock = Clock()
    with budget(path, fit, clock): clock.advance(2)
    clock.utc -= 1
    return rejected(lambda: budget(path, fit, clock).__enter__(), 'STAGE_CLOCK_ROLLBACK')
case('persistent_clock_rollback_rejected', {'advance': 2, 'rollback': 1},
     {'rejected': True, 'reason': 'STAGE_CLOCK_ROLLBACK'}, clock_rollback)


def crash():
    path, fit = init_stage('crash'); clock = Clock()
    stage = budget(path, fit, clock).__enter__()
    stage.timer.cancel(); stage.handle.close()  # simulate process death: persisted BEGIN, no END
    return rejected(lambda: budget(path, fit, clock).__enter__(), 'UNFINISHED_STAGE_REQUIRES_REVIEW')
case('crash_does_not_reset_stage', {'crash_after': 'BEGIN', 'end_written': False},
     {'rejected': True, 'reason': 'UNFINISHED_STAGE_REQUIRES_REVIEW'}, crash)


def child_lock():
    path, fit = init_stage('lock'); clock = Clock()
    with budget(path, fit, clock):
        command = "from stage_budget import StageBudget; import sys\ntry:\n with StageBudget(sys.argv[1],expected_path=sys.argv[1],fit_ledger_path=sys.argv[2],namespace='SIMULATION_NO_FIT'): pass\nexcept OSError:\n print('LOCK_REJECTED')\nelse:\n raise SystemExit(7)"
        result = subprocess.run([sys.executable, '-B', '-c', command, str(path), str(fit)], cwd=ROOT,
                                capture_output=True, text=True, timeout=10)
    return {'returncode': result.returncode, 'stdout': result.stdout.strip()}
case('stage_OS_lock_second_process', {'lock_owner': 'parent', 'contender': 'child_stdlib_only'},
     {'returncode': 0, 'stdout': 'LOCK_REJECTED'}, child_lock)


def persistent_child_restart():
    path, fit = init_stage('process_restart'); clock = Clock()
    with budget(path, fit, clock): clock.advance(10)
    command = "from stage_budget import StageBudget\nimport sys,json\nclass T:\n def __init__(self,*a): pass\n def start(self): pass\n def cancel(self): pass\nwith StageBudget(sys.argv[1],expected_path=sys.argv[1],fit_ledger_path=sys.argv[2],namespace='SIMULATION_NO_FIT',clock=lambda:1100.,monotonic=lambda:1.,timer_factory=T) as s: print(json.dumps({'remaining':s.remaining(),'deadline':s.deadline}))"
    result = subprocess.run([sys.executable, '-B', '-c', command, str(path), str(fit)], cwd=ROOT,
                            capture_output=True, text=True, timeout=10)
    return {'returncode': result.returncode, 'result': json.loads(result.stdout)}
case('stage_new_process_keeps_deadline', {'first_start_utc': 1000, 'new_process_utc': 1100},
     {'returncode': 0, 'result': {'remaining': 3500., 'deadline': 4600.}}, persistent_child_restart)


def fit_limit():
    path = OUT/'SIMULATION_NOT_FIT_LEDGER.jsonl'
    path.write_bytes(canonical_json({'event': 'INIT', 'version': 'SCI-20261015-v1', 'namespace': 'SIMULATION_NO_FIT',
                                    'fit_limit': 24, 'wall_limit_seconds': 3600}) + b'\n')
    for i in range(24):
        with FitLedger(path, namespace='SIMULATION_NO_FIT') as ledger:
            fid = ledger.reserve({'stage': 'MOCK', 'model': 'NO_ESTIMATOR', 'n_objects': 0,
                'input_sha256': '0'*64, 'code_sha256': CODE['sci_core.py'], 'scope': 'MOCK_NOT_FIT'}, 1)
            ledger.finish(fid, 'FAILED' if i == 0 else 'FINISHED', .01, 0, None, 'SIMULATED' if i == 0 else None)
    with FitLedger(path, namespace='SIMULATION_NO_FIT') as ledger:
        return rejected(lambda: ledger.reserve({}, 1), 'FIT_LIMIT_EXHAUSTED')
case('24_mock_reservations_count_failure_and_restart', {'mock_reservations': 24, 'actual_estimator_fit': 0},
     {'rejected': True, 'reason': 'FIT_LIMIT_EXHAUSTED'}, fit_limit)


def adapter_structure():
    tree = ast.parse((ROOT/'future_fit_adapter.py').read_text(encoding='utf-8'))
    outer = next(x for x in tree.body if isinstance(x, ast.FunctionDef) and x.name == 'one_registered_development_fold')
    inner = next(x for x in tree.body if isinstance(x, ast.FunctionDef) and x.name == '_controlled_development_fold')
    phases = [n.args[0].value for n in ast.walk(inner) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
              and n.func.attr == 'checkpoint' and n.args and isinstance(n.args[0], ast.Constant)]
    return {'outer_has_stage_context': any(isinstance(n, ast.With) for n in ast.walk(outer)),
            'required_phases_present': all(x in phases for x in ['input_and_evidence_validation', 'model_construction',
             'preprocessing', 'fit_transaction', 'prediction', 'saving_and_reload', 'fold_complete']),
            'actual_adapter_executed': False}
case('adapter_static_stage_wiring', {'file': 'future_fit_adapter.py', 'check': 'AST-only'},
     {'outer_has_stage_context': True, 'required_phases_present': True, 'actual_adapter_executed': False}, adapter_structure)
for arg in ([], ['--run']):
    def preflight():
        p = subprocess.run([sys.executable, '-B', str(ROOT/'baseline_v2.py'), *arg], capture_output=True, text=True, timeout=10)
        obj = json.loads(p.stdout)
        return {'returncode': p.returncode, 'status': obj['status'], 'fits': obj['actual_fit_count_this_task'],
                'final_test_opened': obj['final_test_opened']}
    case('baseline_' + ('run' if arg else 'default'), {'argv': arg},
         {'returncode': 2 if arg else 0, 'status': 'BLOCKED', 'fits': 0, 'final_test_opened': False}, preflight)

for name in ('Windows_hard_job_limit_and_watchdog', 'real_model_preprocess_predict_save_integration',
             'true_P_qualification_engine_and_data_validation'):
    RESULTS.append({'id': name, 'status': 'NOT_RUN', 'reason': 'Outside no-fit scope / real evidence or dependencies absent',
                    'code_sha256': CODE, 'expected': 'Later authorized integration acceptance', 'actual': 'NOT_RUN'})
real = ROOT/'persistent_fit_ledger/fits.jsonl'
old = ROOT/'predecessor/persistent_fit_ledger/fits.jsonl'
case('real_fit_ledger_unchanged', {'old': 'predecessor/persistent_fit_ledger/fits.jsonl', 'new': 'persistent_fit_ledger/fits.jsonl'},
     {'same_bytes': True, 'START_events': 0}, lambda: {'same_bytes': real.read_bytes() == old.read_bytes(),
       'START_events': sum(json.loads(line)['event'] == 'START' for line in real.read_bytes().splitlines())})
summary = {key: sum(r['status'] == key for r in RESULTS) for key in ('PASS', 'FAIL', 'PARTIAL', 'NOT_RUN')}
payload = {'scope': 'SYNTHETIC_AND_STATIC_NO_FIT', 'summary': summary, 'tests': RESULTS,
    'actual_estimator_fit_calls': 0, 'mock_ledger_START_events': 24, 'real_ledger_new_START_events': 0,
    'parent_cpu_seconds': time.process_time()-CPU0, 'wall_seconds': time.perf_counter()-T0,
    'subprocess_cpu_and_peak_memory': 'NOT_SEPARATELY_METERED'}
(OUT/'RESULTS.json').write_bytes(canonical_json(payload))
print(json.dumps(summary))
raise SystemExit(1 if summary['FAIL'] else 0)
