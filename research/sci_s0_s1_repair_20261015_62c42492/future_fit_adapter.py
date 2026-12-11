"""Unexecuted future local adapter. S0/S1 baseline entry deliberately does not call it.

Requires a later explicitly authorized stage, accepted evidence and an approved
existing sklearn version. Windows resource path is NOT_RUN in this handoff.
"""
import ctypes
import json
import os
import threading
import time
from pathlib import Path
from sci_core import (FitLedger, require, canonical_json, digest_bytes, validate_objects,
                      validate_assignments, feature_matrix, learn_preprocessor, apply_preprocessor,
                      agn_scores, write_new, gate_permissions)
from baseline_v2 import build_model, save_reload_verified
from stage_budget import StageBudget


class WindowsHardLimit:
    """Process/job memory cap; process-lifetime handle. Never changes machine settings."""
    def __init__(self):
        require(os.name=='nt','LOCAL_WINDOWS_ONLY')
        from ctypes import wintypes as w
        class Basic(ctypes.Structure):
            _fields_=[('process_time',ctypes.c_longlong),('job_time',ctypes.c_longlong),('flags',w.DWORD),
                      ('minimum',ctypes.c_size_t),('maximum',ctypes.c_size_t),('active',w.DWORD),
                      ('affinity',ctypes.c_size_t),('priority',w.DWORD),('scheduling',w.DWORD)]
        class IO(ctypes.Structure):
            _fields_=[('i'+str(i),ctypes.c_ulonglong) for i in range(6)]
        class Extended(ctypes.Structure):
            _fields_=[('basic',Basic),('io',IO),('process_memory',ctypes.c_size_t),('job_memory',ctypes.c_size_t),
                      ('peak_process_memory',ctypes.c_size_t),('peak_job_memory',ctypes.c_size_t)]
        api=ctypes.WinDLL('kernel32',use_last_error=True)
        api.CreateJobObjectW.argtypes=[ctypes.c_void_p,w.LPCWSTR];api.CreateJobObjectW.restype=w.HANDLE
        api.SetInformationJobObject.argtypes=[w.HANDLE,ctypes.c_int,ctypes.c_void_p,w.DWORD];api.SetInformationJobObject.restype=w.BOOL
        api.QueryInformationJobObject.argtypes=[w.HANDLE,ctypes.c_int,ctypes.c_void_p,w.DWORD,ctypes.c_void_p];api.QueryInformationJobObject.restype=w.BOOL
        api.AssignProcessToJobObject.argtypes=[w.HANDLE,w.HANDLE];api.AssignProcessToJobObject.restype=w.BOOL
        api.GetCurrentProcess.restype=w.HANDLE
        handle=api.CreateJobObjectW(None,None)
        require(bool(handle),'JOB_CREATE_FAILED')
        limits=Extended();limits.basic.flags=0x100|0x200|0x8;limits.basic.active=1
        limits.process_memory=8589934592;limits.job_memory=8589934592
        require(bool(api.SetInformationJobObject(handle,9,ctypes.byref(limits),ctypes.sizeof(limits))),'JOB_LIMIT_FAILED')
        require(bool(api.AssignProcessToJobObject(handle,api.GetCurrentProcess())),'JOB_ASSIGN_FAILED')
        self.api=api;self.handle=handle;self.Extended=Extended
        actual=self.query()
        require(actual.process_memory==8589934592 and actual.job_memory==8589934592 and actual.basic.active==1,'JOB_VERIFY_FAILED')

    def query(self):
        value=self.Extended()
        require(bool(self.api.QueryInformationJobObject(self.handle,9,ctypes.byref(value),ctypes.sizeof(value),None)),'JOB_QUERY_FAILED')
        return value

    def peak_bytes(self): return self.query().peak_process_memory


def verify_evidence_files(gates):
    # Permission flags alone cannot replace actual hash-linked records.
    for name in ('canonical_identity_verified','label_adapters_and_provenance_verified','class_support_verified',
                 'physical_features_approved','relative_photometry_and_window_members_verified',
                 'actual_development_assignments_frozen','local_payload_accepted','local_environment_and_limits_verified'):
        entry=gates[name]
        require(entry['status']=='VERIFIED','EVIDENCE_GATE:'+name)
        require(digest_bytes(Path(entry['evidence_ref']).read_bytes())==entry['sha256'],'EVIDENCE_HASH:'+name)


def one_registered_development_fold(*, whole_stage_ledger_path, expected_stage_budget_path, **kwargs):
    """Future single-worker entry. Stage deadline begins before any gate/input work.

    Future orchestration must enter this stage guard before loading/preparing its
    payload, too. This adapter's preloaded arguments are not a complete driver.
    No entry in this module is invoked by the current baseline command.
    """
    require(kwargs.get('later_stage_authorization') == 'EXPLICIT_FUTURE_S6_AUTHORIZATION', 'S0_S1_FIT_FORBIDDEN')
    with StageBudget(whole_stage_ledger_path, expected_path=expected_stage_budget_path,
                     fit_ledger_path=kwargs['stage_ledger_path']) as stage:
        return _controlled_development_fold(stage=stage, **kwargs)


def _controlled_development_fold(*, stage, later_stage_authorization, rows, assignments, assignment_sha256,
        registry, features, feature_groups, fold, model_name, gates, split, approved_sklearn_version,
        stage_ledger_path, expected_ledger_path, output_dir, max_wall_seconds=300):
    """One future registered fit; requires frozen rows/folds and an existing global ledger.

    Caller must follow FIT_PLAN allocations; this is not a model-search driver.
    The current baseline_v2.py entry never calls this function.
    """
    require(later_stage_authorization=='EXPLICIT_FUTURE_S6_AUTHORIZATION','S0_S1_FIT_FORBIDDEN')
    stage.checkpoint('input_and_evidence_validation')
    require(gate_permissions(gates,split)['development_permission']=='DEVELOPMENT_ONLY','DEVELOPMENT_GATES_BLOCKED')
    verify_evidence_files(gates)
    require(Path(stage_ledger_path).resolve()==Path(expected_ledger_path).resolve(),'WRONG_CANONICAL_LEDGER_PATH')
    require(fold in (0,1,2),'INVALID_FOLD')
    validate_objects(rows)
    splits=validate_assignments(rows,assignments,assignment_sha256)
    X=feature_matrix(rows,registry,features,feature_groups)
    tr,va=splits[fold]
    for r in rows:
        require(r.get('domain') and r.get('origin_family'),'MISSING_DOMAIN_OR_ORIGIN')
    require(model_name in ('Dummy','LR','HGB'),'UNREGISTERED_MODEL')
    require(approved_sklearn_version,'NO_APPROVED_LIBRARY_VERSION')
    for key in ('OMP_NUM_THREADS','MKL_NUM_THREADS','OPENBLAS_NUM_THREADS','NUMEXPR_NUM_THREADS'):
        os.environ[key]='4'  # process-local; future worker must start fresh
    # Fail before importing libraries, creating a START, or calling fit if hard limit fails.
    guard=WindowsHardLimit()
    out=Path(output_dir);out.mkdir(exist_ok=False)
    # Full transaction lock prevents another participating process from training concurrently.
    with FitLedger(stage_ledger_path) as ledger:
        stage.checkpoint('model_construction')
        model=build_model(model_name,approved_sklearn_version)
        stage.checkpoint('preprocessing')
        prep=learn_preprocessor([X[i] for i in tr])
        train=apply_preprocessor([X[i] for i in tr],prep,scale=model_name=='LR')
        valid=apply_preprocessor([X[i] for i in va],prep,scale=model_name=='LR')
        require(bool(prep['keep']),'ALL_FEATURES_EMPTY_IN_TRAIN')
        y=['AGN' if rows[i]['label']=='AGN' else 'COMPARISON_SF_SPEC_OR_VSTAR' for i in tr]
        metadata={'stage':'SCI_FIRST_BASELINE_CUMULATIVE','model':model_name,'fold':fold,'n_objects':len(tr),
                  'input_sha256':digest_bytes(canonical_json(rows)),'code_sha256':digest_bytes(Path(__file__).read_bytes()),
                  'scope':'REAL_DEVELOPMENT_ONLY','assignment_sha256':assignment_sha256,'feature_names':features}
        stage.checkpoint('fit_transaction')
        fit_allowance = min(max_wall_seconds, stage.remaining())
        fit_id=ledger.reserve(metadata,fit_allowance)
        t=time.perf_counter();cpu=time.process_time()
        timer=threading.Timer(fit_allowance,lambda:os._exit(124));timer.daemon=True;timer.start()
        try:
            model.fit(train,y)
            stage.checkpoint('prediction')
            probabilities=model.predict_proba(valid).tolist()
            classes=list(model.classes_)
            scores=agn_scores(classes,probabilities)
            stage.checkpoint('saving_and_reload')
            serial=save_reload_verified(model,valid,out/'model.pickle')
            write_new(out/'preprocessor.json',prep)
            # Read back preprocessing too; serialization check covers the complete transform path.
            loaded=json.loads((out/'preprocessor.json').read_bytes())
            require(apply_preprocessor([X[i] for i in va],loaded,scale=model_name=='LR')==valid,'PREPROCESS_SERIALIZATION')
            prediction=[]
            for index,p,s in zip(va,probabilities,scores):
                r=rows[index]
                prediction.append({k:r[k] for k in ('canonical_object_id','leakage_group_id','label','evidence_grade','domain','origin_family')})
                prediction[-1].update(fold=fold,score_AGN=s,probabilities=p,classes_=classes,
                                      automatic_action=None,assigned_class=None,reason='DEVELOPMENT_RANK_ONLY')
            write_new(out/'predictions.json',{'predictions':prediction,'model_serialization':serial,'calibration':'UNCALIBRATED','run_id':out.name})
        except BaseException as e:
            ledger.finish(fit_id,'FAILED',time.perf_counter()-t,time.process_time()-cpu,guard.peak_bytes(),repr(e))
            raise
        else:
            ledger.finish(fit_id,'FINISHED',time.perf_counter()-t,time.process_time()-cpu,guard.peak_bytes())
        finally:
            timer.cancel()
    stage.checkpoint('fold_complete')
    return prediction
