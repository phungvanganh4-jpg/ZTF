"""SCI-20261015-v1 S0 engineering core. Import has no filesystem/network side effects.

No science catalog adapter, object matcher, or training orchestrator is enabled here.
Pure validation/metric routines are usable for SYNTHETIC tests without model.fit.
"""
import hashlib
import json
import math
import os
import statistics
import time
from pathlib import Path
from core_qualification import CORE_P, finite_number, load_qualification, validate_core

VERSION = 'SCI-20261015-v1'
CLASSES = {'AGN', 'SF_SPEC', 'VSTAR'}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest_bytes(data):
    return hashlib.sha256(data).hexdigest()


def canonical_json(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(',', ':')).encode('utf-8')


def write_new(path, value):
    with Path(path).open('xb') as f:
        f.write(canonical_json(value))
        f.flush()
        os.fsync(f.fileno())


def validate_objects(rows):
    require(bool(rows), 'NO_OBJECTS')
    ids = set()
    for r in rows:
        cid = r.get('canonical_object_id')
        require(isinstance(cid, str) and cid not in ('', 'UNKNOWN'), 'IDENTITY_UNKNOWN')
        require(cid not in ids, 'DUPLICATE_CANONICAL_OBJECT')
        ids.add(cid)
        require(r.get('leakage_group_id') not in (None, '', 'UNKNOWN'), 'LEAKAGE_GROUP_UNKNOWN')
        require(r.get('label') in CLASSES, 'NON_TRAINING_LABEL')
        require(r.get('evidence_grade') in ('E2', 'E3'), 'INSUFFICIENT_LABEL_EVIDENCE')
        require(r.get('identity_status') == 'VERIFIED', 'IDENTITY_NOT_VERIFIED')
    # Different physical objects in one dependence group may have different labels.
    return ids


def reconcile_canonical_labels(rows):
    labels = {}
    for r in rows:
        cid = r['canonical_object_id']
        if cid in labels:
            require(labels[cid] == r['label'], 'LABEL_CONFLICT_WITHIN_OBJECT')
        labels[cid] = r['label']
    return labels


def validate_assignments(rows, assignments, expected_sha256, enforce_support=True):
    ids = validate_objects(rows)
    require(digest_bytes(canonical_json(assignments)) == expected_sha256, 'ASSIGNMENT_HASH_MISMATCH')
    require(assignments['role'] == 'DEVELOPMENT_ONLY', 'WRONG_ROLE')
    require(assignments['seed'] == 20261015 and assignments['folds'] == 3, 'WRONG_SPLIT_POLICY')
    mapping = assignments['id_to_fold']
    require(set(mapping) == ids, 'FOLD_MEMBERSHIP_MISMATCH')
    groups = {}
    for r in rows:
        fold = mapping[r['canonical_object_id']]
        require(type(fold) is int and fold in range(3), 'INVALID_FOLD')
        group = r['leakage_group_id']
        require(group not in groups or groups[group] == fold, 'LEAKAGE_GROUP_CROSSES_FOLDS')
        groups[group] = fold
    if enforce_support:
        for fold in range(3):
            count = {k: sum(r['label'] == k and mapping[r['canonical_object_id']] == fold for r in rows) for k in CLASSES}
            require(count['AGN'] >= 10 and count['SF_SPEC'] >= 5 and count['VSTAR'] >= 5, 'INSUFFICIENT_FOLD_SUPPORT')
    return [(tuple(i for i, r in enumerate(rows) if mapping[r['canonical_object_id']] != f),
             tuple(i for i, r in enumerate(rows) if mapping[r['canonical_object_id']] == f)) for f in range(3)]


def feature_matrix(rows, registry, names, required_group):
    require(bool(names) and len(set(names)) == len(names), 'EMPTY_OR_DUPLICATE_FEATURES')
    approved = registry['approved']
    for n in names:
        require(n in approved, 'FEATURE_NOT_ALLOWLISTED:' + n)
        spec = approved[n]
        require(spec.get('group') in required_group, 'WRONG_FEATURE_GROUP')
        for key in ('formula', 'unit', 'input_range', 'mask', 'evidence_sha256', 'code_sha256', 'test_ref', 'approver'):
            require(bool(spec.get(key)), 'INCOMPLETE_FEATURE_APPROVAL:' + key)
        require(spec.get('status') == 'VERIFIED', 'FEATURE_NOT_VERIFIED')
        if spec['group'] == 'P':
            require(n in CORE_P, 'P_NOT_IN_FROZEN_POLICY')
        if n in CORE_P:
            require(spec['group'] == 'P', 'CORE_P_GROUP_RELABEL_FORBIDDEN')
    core_names = [n for n in names if approved[n]['group'] == 'P']
    qualification = load_qualification(registry, core_names)
    matrix = []
    for r in rows:
        require(set(r['features']) == set(names), 'FEATURE_SCHEMA_MISMATCH')
        require(r.get('core_qualified') is True, 'CORE_QUALIFICATION_MISSING')
        validate_core(r, core_names, qualification)
        vals = [r['features'][n] for n in names]
        for n, value in zip(names, vals):
            if value is None:
                require(approved[n]['group'] != 'P', 'CORE_P_MISSING_OR_INVALID')
                require(approved[n].get('missing_policy') == 'TRAIN_FOLD_MEDIAN_WITH_INDICATOR',
                        'AUX_MISSING_POLICY_NOT_APPROVED')
            else:
                require(finite_number(value), 'BAD_NUMERIC_FEATURE')
        matrix.append(vals)
    return matrix


def science_view(raw):
    # RAW_ARCHIVE never changes. Numeric values alone cannot approve science semantics.
    masks = {k: 'SEMANTICS_UNVERIFIED' for k in raw}
    for k, v in raw.items():
        if type(v) in (int, float) and not math.isfinite(v):
            masks[k] = 'NONFINITE'
        elif k.startswith('MAG') and v == 99:
            masks[k] = 'CANDIDATE_SENTINEL_99'
        elif k == 'FLUX_PSF' and v == 0:
            masks[k] = 'CANDIDATE_PSF_NONDETECTION'
    return {'raw': dict(raw), 'science_values': {k: None for k in raw}, 'science_mask': masks}


def gate_permissions(evidence, split):
    required = ('canonical_identity_verified', 'label_adapters_and_provenance_verified',
                'class_support_verified', 'physical_features_approved',
                'relative_photometry_and_window_members_verified', 'actual_development_assignments_frozen',
                'local_payload_accepted', 'local_environment_and_limits_verified')
    blocked = []
    for k in required:
        e = evidence.get(k, {})
        if not (e.get('status') == 'VERIFIED' and e.get('evidence_ref') and e.get('sha256')):
            blocked.append(k)
    if split.get('development_protocol_frozen') is not True:
        blocked.append('development_protocol_frozen')
    sealed = all(split.get(k) is True for k in ('holdout_policy_frozen', 'holdout_assignments_exist', 'holdout_seal_verified'))
    return {'development_permission': 'BLOCKED' if blocked else 'DEVELOPMENT_ONLY',
            'independent_test_permission': 'REQUIRES_SEPARATE_AUTHORIZATION' if sealed and not blocked else 'BLOCKED',
            'deployment_permission': 'BLOCKED', 'blocked': blocked,
            'actual_holdout_sealed': sealed, 'science_fit_this_task': 'NOT_AUTHORIZED'}


def agn_scores(classes, probabilities):
    require(len(classes) == len(set(classes)) and classes.count('AGN') == 1, 'BAD_CLASS_ORDER')
    j = classes.index('AGN')
    out = []
    for p in probabilities:
        require(len(p) == len(classes) and all(math.isfinite(v) and 0 <= v <= 1 for v in p), 'BAD_PROBABILITY')
        require(abs(sum(p) - 1) <= 1e-8, 'PROBABILITY_SUM')
        out.append(p[j])
    return out


def average_precision(labels, scores):
    require(len(labels) == len(scores), 'LENGTH_MISMATCH')
    require(all(math.isfinite(s) for s in scores), 'NONFINITE_SCORE')
    positives = sum(y == 'AGN' for y in labels)
    if positives == 0 or positives == len(labels):
        return None  # missing a class is explicitly not evaluable in this protocol
    ordered = sorted(zip(scores, labels), key=lambda x: -x[0])
    tp = seen = 0
    ap = 0.0
    i = 0
    while i < len(ordered):
        j = i
        gained = 0
        while j < len(ordered) and ordered[j][0] == ordered[i][0]:
            gained += ordered[j][1] == 'AGN'
            j += 1
        tp += gained
        seen += j - i
        ap += (gained / positives) * (tp / seen)
        i = j
    return ap


def ranking_review(rows, fraction=0.5):
    # Inputs only identity, eligibility and score. Labels are deliberately unused.
    require(0 < fraction <= 1, 'BAD_REVIEW_FRACTION')
    ids = [r['canonical_object_id'] for r in rows]
    require(len(ids) == len(set(ids)), 'DUPLICATE_CANONICAL_OBJECT')
    scoreable = [r for r in rows if r.get('eligible') is True and r.get('score') is not None]
    require(all(math.isfinite(r['score']) for r in scoreable), 'NONFINITE_SCORE')
    ordered = sorted(scoreable, key=lambda r: (-r['score'], digest_bytes(r['canonical_object_id'].encode())))
    selected = {r['canonical_object_id'] for r in ordered[:math.ceil(len(ordered) * fraction)]}
    result = []
    for r in rows:
        cid = r['canonical_object_id']
        hard_review = r not in scoreable
        result.append({'canonical_object_id': cid, 'review_selected': hard_review or cid in selected,
                       'reason': 'UNSCOREABLE_IDENTITY_OR_QUALITY' if hard_review else 'RANK_REVIEW' if cid in selected else 'LOWER_RANK_UNCLASSIFIED',
                       'assigned_class': None, 'automatic_action': None})
    return result


def action_metrics(rows):
    ids = [r['canonical_object_id'] for r in rows]
    require(len(ids) == len(set(ids)), 'DUPLICATE_CANONICAL_OBJECT')
    require(all(r['label'] in CLASSES and r['action'] in ('A', 'N', 'R') for r in rows), 'BAD_ACTION_TABLE')
    n = len(rows)
    nagn = sum(r['label'] == 'AGN' for r in rows)
    n_a = sum(r['action'] == 'A' for r in rows)
    tp_a = sum(r['label'] == 'AGN' and r['action'] == 'A' for r in rows)
    loss_n = sum(r['label'] == 'AGN' and r['action'] == 'N' for r in rows)
    loss = loss_n / nagn if nagn else None
    return {'n_objects': n, 'n_true_AGN': nagn, 'n_auto_AGN': n_a,
            'AGN_auto_negative_risk': loss, 'AGN_protection': 1-loss if loss is not None else None,
            'AGN_auto_recall': tp_a/nagn if nagn else None, 'auto_AGN_PPV': tp_a/n_a if n_a else None,
            'review_fraction': sum(r['action'] == 'R' for r in rows)/n if n else None,
            'binary_N_is_SF': False}


def review_metrics(rows, decisions):
    lookup = {r['canonical_object_id']: r for r in rows}
    require(len(lookup) == len(rows) and len(decisions) == len(rows), 'OBJECT_COUNT_MISMATCH')
    require({d['canonical_object_id'] for d in decisions} == set(lookup), 'OBJECT_ID_MISMATCH')
    confirmed = [r for r in rows if r.get('label') in CLASSES]
    require(len(confirmed) == len(rows), 'UNKNOWN_LABEL_DENOMINATOR')
    scoreable = [r for r in rows if r.get('eligible') is True and r.get('score') is not None]
    selected = {d['canonical_object_id'] for d in decisions if d['review_selected']}
    def recall(group):
        a = [r for r in group if r['label'] == 'AGN']
        return sum(r['canonical_object_id'] in selected for r in a)/len(a) if a else None
    return {'known_object_denominator': len(rows), 'scoreable_denominator': len(scoreable),
            'scoreable_review_recall_AGN': recall(scoreable), 'all_confirmed_review_recall_AGN': recall(rows),
            'total_review_fraction': len(selected)/len(rows) if rows else None,
            'unresolved_measurement_coverage': None, 'automatic_classification': False}


def paired_group_bootstrap(rows, repetitions=1000, seed=20261015):
    import random
    validate_objects(rows)
    groups = {}
    for r in rows:
        groups.setdefault(r['leakage_group_id'], []).append(r)
    keys = sorted(groups)
    rng = random.Random(seed)
    values = []
    for _ in range(repetitions):
        sample = [r for _ in keys for r in groups[rng.choice(keys)]]
        y = [r['label'] for r in sample]
        a = average_precision(y, [r['score_a'] for r in sample])
        b = average_precision(y, [r['score_b'] for r in sample])
        if a is not None and b is not None:
            values.append(b-a)
    values.sort()
    def q(p):
        if not values:
            return None
        x=(len(values)-1)*p
        lo=int(x); hi=min(lo+1,len(values)-1)
        return values[lo]+(x-lo)*(values[hi]-values[lo])
    return {'unit': 'leakage_group', 'paired': True, 'requested': repetitions, 'valid': len(values),
            'missing_class_replicates': repetitions-len(values), 'interval_95': [q(.025), q(.975)],
            'independent_objects': len(rows), 'independent_groups': len(keys)}


def learn_preprocessor(training_rows):
    # Pure reference implementation: no model fitting, and no validation data parameter.
    require(bool(training_rows), 'EMPTY_TRAIN')
    width = len(training_rows[0])
    require(all(len(r) == width for r in training_rows), 'RAGGED_MATRIX')
    keep = [j for j in range(width) if any(r[j] is not None for r in training_rows)]
    medians = [statistics.median(r[j] for r in training_rows if r[j] is not None) for j in keep]
    indicators = [j for j in keep if any(r[j] is None for r in training_rows)]
    spec = {'keep': keep, 'medians': medians, 'indicators': indicators, 'input_width': width}
    values = apply_preprocessor(training_rows, spec, scale=False)
    spec['means'] = [statistics.mean(c) for c in zip(*values)]
    spec['scales'] = [statistics.pstdev(c) or 1.0 for c in zip(*values)]
    return spec


def apply_preprocessor(rows, spec, scale=True):
    out=[]
    for r in rows:
        require(len(r) == spec['input_width'], 'PREPROCESS_SCHEMA')
        v=[r[j] if r[j] is not None else spec['medians'][k] for k,j in enumerate(spec['keep'])]
        v += [float(r[j] is None) for j in spec['indicators']]
        if scale:
            v=[(x-m)/s for x,m,s in zip(v,spec['means'],spec['scales'])]
        out.append(v)
    return out


def save_prediction_snapshot(path, rows, classes, probabilities, code_sha256):
    validate_objects(rows)
    scores = agn_scores(classes, probabilities)
    require(len(scores) == len(rows), 'PREDICTION_COUNT')
    records=[]
    for r, p, s in zip(rows, probabilities, scores):
        records.append({k:r.get(k) for k in ('canonical_object_id','leakage_group_id','label','evidence_grade','domain','origin_family','fold')})
        records[-1].update(probabilities=p, score_AGN=s, operation='DEVELOPMENT_RANK_ONLY', assigned_class=None)
    payload = {'role':'DEVELOPMENT_ONLY', 'score_calibration':'UNCALIBRATED', 'classes_':classes,
               'records':records, 'code_sha256':code_sha256, 'version':VERSION}
    write_new(path,payload)
    loaded=json.loads(Path(path).read_bytes())
    require([r['score_AGN'] for r in loaded['records']] == scores, 'SERIALIZATION_SCORE_MISMATCH')
    return digest_bytes(Path(path).read_bytes())


def download_gate(history_upper, new_bytes, retry_reserve, cap=50_000_000_000):
    require(type(history_upper) is int and history_upper >= 0, 'HISTORY_UPPER_UNKNOWN')
    require(type(new_bytes) is int and type(retry_reserve) is int and min(new_bytes,retry_reserve)>=0, 'BAD_DOWNLOAD_BUDGET')
    require(history_upper+new_bytes+retry_reserve <= cap, 'DOWNLOAD_BUDGET_EXCEEDED')
    return history_upper+new_bytes+retry_reserve


def failed_transfer_charge(requested, measured):
    require(type(requested) is int and requested>=0, 'BAD_REQUEST_BYTES')
    require(measured is None or type(measured) is int and 0<=measured<=requested, 'BAD_MEASURED_BYTES')
    return requested if measured is None else measured


class FitLedger:
    """Fail-closed append log, with OS byte lock across processes held for one full fit.

    Missing/invalid/truncated ledger is never silently initialized. A crash START
    consumes its fit reservation and entire reserved wall allowance. Recovery of
    an unfinished fit needs explicit adjudication; no reset operation is offered.
    """
    def __init__(self, path, namespace='REAL_SCI_STAGE'):
        self.path=Path(path)
        self.namespace=namespace
        self.handle=None

    def __enter__(self):
        self.handle=self.path.open('r+b')
        try:
            if os.name=='nt':
                import msvcrt
                msvcrt.locking(self.handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(self.handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self.handle.seek(0)
            content=self.handle.read()
            require(content.endswith(b'\n'), 'TRUNCATED_LEDGER')
            self.events=[json.loads(s) for s in content.splitlines()]
            init=self.events[0]
            require(init['event']=='INIT' and init['version']==VERSION and init['namespace']==self.namespace,
                    'WRONG_LEDGER')
            require(init['fit_limit']==24 and init['wall_limit_seconds']==3600, 'WRONG_LEDGER_LIMITS')
            starts={}
            ends={}
            for e in self.events[1:]:
                if e['event']=='START':
                    require(e['fit_id']==len(starts)+1, 'LEDGER_SEQUENCE')
                    starts[e['fit_id']]=e
                elif e['event']=='END':
                    require(e['fit_id'] in starts and e['fit_id'] not in ends, 'LEDGER_END_SEQUENCE')
                    ends[e['fit_id']]=e
                else:
                    raise ValueError('UNKNOWN_LEDGER_EVENT')
            self.starts=starts; self.ends=ends
            return self
        except BaseException:
            self.handle.close(); self.handle=None
            raise

    def append(self,event):
        self.handle.seek(0,2)
        self.handle.write(canonical_json(event)+b'\n')
        self.handle.flush(); os.fsync(self.handle.fileno())
        self.events.append(event)

    def reserve(self, metadata, max_wall_seconds):
        require(not(set(self.starts)-set(self.ends)), 'UNFINISHED_FIT_REQUIRES_REVIEW')
        require(len(self.starts)<24, 'FIT_LIMIT_EXHAUSTED')
        used=sum(self.ends[k]['wall_seconds'] if k in self.ends else s['reserved_wall_seconds'] for k,s in self.starts.items())
        require(0<max_wall_seconds<=3600-used, 'WALL_BUDGET_EXHAUSTED')
        for key in ('stage','model','n_objects','input_sha256','code_sha256','scope'):
            require(key in metadata, 'FIT_METADATA_MISSING:'+key)
        fit_id=len(self.starts)+1
        e=dict(metadata,event='START',fit_id=fit_id,started_at=time.time(),reserved_wall_seconds=max_wall_seconds)
        self.append(e); self.starts[fit_id]=e
        return fit_id

    def finish(self,fit_id,status,wall_seconds,cpu_seconds,peak_memory_bytes,failure=None):
        require(fit_id in self.starts and fit_id not in self.ends,'BAD_FIT_END')
        require(status in ('FINISHED','FAILED') and wall_seconds>=0 and cpu_seconds>=0, 'BAD_FIT_ACCOUNTING')
        e={'event':'END','fit_id':fit_id,'status':status,'wall_seconds':wall_seconds,'cpu_seconds':cpu_seconds,
           'peak_memory_bytes':peak_memory_bytes,'failure':failure,'finished_at':time.time()}
        self.append(e); self.ends[fit_id]=e

    def __exit__(self,*args):
        if self.handle is not None:
            self.handle.close()  # OS releases the lock, including on process termination.

