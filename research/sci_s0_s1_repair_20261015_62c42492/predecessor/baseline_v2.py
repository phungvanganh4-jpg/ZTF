"""Local SCI baseline preparation. This S0/S1 entry never trains."""
import argparse
import importlib.util
import json
from pathlib import Path
from sci_core import gate_permissions, require, digest_bytes


def build_model(name, approved_sklearn_version):
    # Deferred imports: module import and default preflight require only stdlib.
    import sklearn
    require(sklearn.__version__ == approved_sklearn_version, 'UNAPPROVED_SKLEARN_VERSION')
    if name == 'Dummy':
        from sklearn.dummy import DummyClassifier
        return DummyClassifier(strategy='prior')
    if name == 'LR':
        from sklearn.linear_model import LogisticRegression
        return LogisticRegression(penalty='l2', C=1.0, max_iter=500, solver='lbfgs', class_weight=None, random_state=20261015)
    if name == 'HGB':
        from sklearn.ensemble import HistGradientBoostingClassifier
        return HistGradientBoostingClassifier(max_iter=100, max_leaf_nodes=15, learning_rate=.1, early_stopping=False,
                                              random_state=20261015)
    raise ValueError('UNREGISTERED_MODEL')


def save_reload_verified(estimator, prediction_inputs, path):
    # Only newly created local estimator objects, never untrusted downloaded pickle.
    import pickle
    before=estimator.predict_proba(prediction_inputs)
    before=before.tolist() if hasattr(before,'tolist') else before
    classes=list(estimator.classes_)
    payload=pickle.dumps(estimator,protocol=5)
    with Path(path).open('xb') as f:
        f.write(payload)
    restored=pickle.loads(Path(path).read_bytes())
    after=restored.predict_proba(prediction_inputs)
    after=after.tolist() if hasattr(after,'tolist') else after
    require(list(restored.classes_)==classes and before==after, 'MODEL_SERIALIZATION_MISMATCH')
    return {'sha256':digest_bytes(payload),'exact_predict_proba_equal':True,'classes_':classes}


def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--run',action='store_true')
    ap.add_argument('--root',type=Path,default=Path(__file__).resolve().parent)
    args=ap.parse_args()
    evidence=json.loads((args.root/'actual_evidence_gates.json').read_text(encoding='utf-8'))
    split=json.loads((args.root/'split_policy_v2.json').read_text(encoding='utf-8'))
    status=gate_permissions(evidence,split)
    status.update(status='BLOCKED', requested_run=args.run, actual_fit_count_this_task=0,
                  dependencies={p:importlib.util.find_spec(p) is not None for p in ('numpy','scipy','sklearn')},
                  windows_hard_memory_path='NOT_RUN', real_model_serialization='NOT_RUN',
                  training_orchestrator='DISABLED_FOR_AUTHORIZED_S0_S1', final_test_opened=False)
    print(json.dumps(status,ensure_ascii=False))
    return 2 if args.run else 0


if __name__=='__main__':
    raise SystemExit(main())
