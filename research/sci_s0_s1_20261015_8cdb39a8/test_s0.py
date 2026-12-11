"""Deterministic SYNTHETIC tests. No call to estimator.fit anywhere in this suite."""
import ast
import copy
import importlib.util
import json
import os
import subprocess
import sys
import time
from pathlib import Path
import sci_core as c
import baseline_v2 as b

ROOT=Path(__file__).resolve().parent


class FixedProbabilityStub:
    classes_=['SF_SPEC','AGN']
    def predict_proba(self, inputs):
        return [[1-x[0],x[0]] for x in inputs]


def rejects(call, reason):
    try: call()
    except (ValueError, FileNotFoundError, PermissionError) as e:
        assert reason in str(e), (reason,str(e))
        return
    raise AssertionError('Expected rejection: '+reason)


def object_rows():
    return [dict(canonical_object_id='SYNTHETIC_'+str(i), leakage_group_id='G'+str(i),
                 label=['AGN','SF_SPEC','VSTAR'][i%3],evidence_grade='E2',identity_status='VERIFIED',
                 domain='SYNTHETIC_FIELD',origin_family='SYNTHETIC_SOURCE',fold=i//3)
            for i in range(9)]


def assignment(rows):
    return {'role':'DEVELOPMENT_ONLY','seed':20261015,'folds':3,
            'id_to_fold':{r['canonical_object_id']:i//3 for i,r in enumerate(rows)}}


def main():
    start=time.perf_counter(); cpu=time.process_time()
    out=ROOT/'tests_synthetic'; out.mkdir(exist_ok=False)
    fixture={'scope':'SYNTHETIC','rows':object_rows(),'scores':[.9,.2,.4,.8,.1,.3,.7,.4,.5],
             'raw':{'MAG_PSF':99.,'FLUX_PSF':0.,'FLUX_AUTO':-3.,'MAG_AUTO':20.,'FLAGS':16}}
    c.write_new(out/'FIXTURE.json',fixture)
    fixture_hash=c.digest_bytes(c.canonical_json(fixture))
    code_hash=c.digest_bytes((ROOT/'sci_core.py').read_bytes()+(ROOT/'baseline_v2.py').read_bytes()+(ROOT/'test_s0.py').read_bytes())
    records=[]
    def run(tid, description, fn, remaining=None):
        t=time.perf_counter()
        try:
            observed=fn()
            status='PARTIAL' if remaining else 'PASS'
            failure=None
        except BaseException as e:
            observed=None; status='FAIL'; failure=repr(e)
        rec={'test_id':tid,'scope':'SYNTHETIC','status':status,'expected':description,'observed':observed,
             'failure_reason':failure,'remaining':remaining,'fixture_sha256':fixture_hash,'code_version_sha256':code_hash,
             'wall_seconds':time.perf_counter()-t,'actual_fit_calls':0,'log':'tests_synthetic/RESULTS.json'}
        records.append(rec)
    def t01():
        raw=fixture['raw']; v=c.science_view(raw)
        assert raw==fixture['raw']==v['raw'] and v['science_values']['MAG_PSF'] is None
        assert v['science_mask']['MAG_PSF']=='CANDIDATE_SENTINEL_99'
        assert v['science_mask']['MAG_AUTO']=='SEMANTICS_UNVERIFIED' and raw['FLUX_AUTO']==-3
        return 'Original99/zero/negative/FLAGS unchanged; masks independent; no zero-point operation'
    run('T01','RAW unchanged, science99 masked and PSF/AUTO separate',t01)
    def t02():
        gates=json.loads((ROOT/'actual_evidence_gates.json').read_text(encoding='utf-8'))
        split=json.loads((ROOT/'split_policy_v2.json').read_text(encoding='utf-8'))
        r=c.gate_permissions(gates,split)
        assert r['development_permission']=='BLOCKED'
        assert 'relative_photometry_and_window_members_verified' in r['blocked']
        assert json.loads((ROOT/'feature_registry_v1.json').read_text(encoding='utf-8'))['approved']=={}
        return r
    run('T02','Unknown metadata keeps science and development blocked',t02,'S2/S4 coordinate and photometry engines not implemented/executed in S0')
    for tid,why in [('T03','Spherical/epoch/PM propagation belongs to S2; no matcher implemented'),
                    ('T04','Candidate/extended/blend matcher deferred to S2'),('T05','Covariance/prior/none-counterpart model deferred to S2'),
                    ('T06','Canonical association graph deferred to S2'),('T07','No physical ID generator without source evidence'),
                    ('T09','No real label adjudication; policy frozen, S3 adapter not implemented'),
                    ('T10','Version documents partly reachable; actual catalog bytes and quality adapters not acquired'),
                    ('T11','Actual window membership absent; S4 window engine not implemented'),
                    ('T12','P feature engine disabled; verified covariance and relative calibration absent')]:
        records.append({'test_id':tid,'scope':'NOT_RUN','status':'NOT_RUN','expected':why,'observed':None,
                        'failure_reason':why,'fixture_sha256':None,'code_version_sha256':code_hash,'actual_fit_calls':0,
                        'log':'tests_synthetic/RESULTS.json'})
    def t08():
        rows=object_rows(); rows[1]['leakage_group_id']=rows[0]['leakage_group_id']
        c.validate_objects(rows)
        bad=copy.deepcopy(rows[0]); bad['label']='SF_SPEC'
        rejects(lambda:c.reconcile_canonical_labels([rows[0],bad]),'LABEL_CONFLICT_WITHIN_OBJECT')
        return 'Different labels in one leakage group accepted; conflicting same canonical rejected'
    run('T08','Canonical and dependence group are distinct',t08)
    def t13():
        rows=object_rows(); rejects(lambda:c.validate_objects(rows+[rows[0]]),'DUPLICATE_CANONICAL_OBJECT')
        assert len(c.validate_objects(rows))==9
        return 'Duplicate feature row rejected, one vote/object'
    run('T13','Duplicate measurement cannot create duplicate training weight',t13)
    def t14():
        rows=object_rows(); a=assignment(rows); sha=c.digest_bytes(c.canonical_json(a))
        c.write_new(out/'SYNTHETIC_ASSIGNMENTS.json',a)
        a=json.loads((out/'SYNTHETIC_ASSIGNMENTS.json').read_bytes())
        folds=c.validate_assignments(rows,a,sha,False)
        reordered=list(reversed(rows)); c.validate_assignments(reordered,a,sha,False)
        for tr,va in folds: assert not {rows[i]['leakage_group_id'] for i in tr}&{rows[i]['leakage_group_id'] for i in va}
        bad=copy.deepcopy(rows); bad[3]['leakage_group_id']=bad[0]['leakage_group_id']
        rejects(lambda:c.validate_assignments(bad,a,sha,False),'LEAKAGE_GROUP_CROSSES_FOLDS')
        rejects(lambda:c.validate_assignments(rows,a,sha,True),'INSUFFICIENT_FOLD_SUPPORT')
        changed=copy.deepcopy(a); changed['id_to_fold']['SYNTHETIC_0']=2
        rejects(lambda:c.validate_assignments(rows,changed,sha,False),'ASSIGNMENT_HASH_MISMATCH')
        return 'Frozen fixture assignments survive reorder; corrupt hash/group overlap/low support rejected; actual IDs not available'
    run('T14','Consume frozen assignments; no generated folds at fit',t14,'No real ID→fold assignment created because verified objects absent')
    def t15():
        training=[[1,None,None],[3,2,None],[5,4,None]]
        spec=c.learn_preprocessor(training); state=copy.deepcopy(spec)
        c.apply_preprocessor([[1e99,1e99,1e99]],spec)
        assert spec==state and spec['keep']==[0,1] and spec['medians']==[3,3]
        rows=[dict(canonical_object_id=str(i),score=s,eligible=True,label='AGN') for i,s in enumerate([.4,.4,.8,.2])]
        d1=c.ranking_review(rows)
        for r in rows:r['label']='SF_SPEC'
        assert c.ranking_review(rows)==d1
        return 'Training-only median/scaler unchanged by heldout extremes; review selection ignores labels'
    run('T15','Train-only preprocessing and heldout label isolation',t15,'Real sklearn fit/pipeline path NOT_RUN; reference preprocessor tested')
    def t16():
        gates=json.loads((ROOT/'actual_evidence_gates.json').read_text(encoding='utf-8'))
        split=json.loads((ROOT/'split_policy_v2.json').read_text(encoding='utf-8'))
        for e in gates.values(): e.update(status='VERIFIED',evidence_ref='SYNTHETIC',sha256='SYNTHETIC')
        p=c.gate_permissions(gates,split)
        assert p['development_permission']=='DEVELOPMENT_ONLY' and not p['actual_holdout_sealed']
        assert p['independent_test_permission']=='BLOCKED' and p['science_fit_this_task']=='NOT_AUTHORIZED'
        return p
    run('T16','Policy frozen alone never means actual holdout sealed',t16)
    def t17():
        rows=[dict(canonical_object_id=str(i),label=l,action=a) for i,(l,a) in enumerate([('AGN','N'),('AGN','R'),('AGN','A'),('SF_SPEC','A')])]
        m=c.action_metrics(rows)
        assert m['AGN_auto_negative_risk']==1/3 and m['auto_AGN_PPV']==.5 and m['AGN_auto_recall']==1/3
        for r in rows:r['action']='R'
        m=c.action_metrics(rows)
        assert m['AGN_protection']==1 and m['AGN_auto_recall']==0 and m['review_fraction']==1 and m['auto_AGN_PPV'] is None
        assert c.action_metrics([dict(canonical_object_id='N',label='VSTAR',action='N')])['AGN_auto_negative_risk'] is None
        assert c.agn_scores(['SF_SPEC','AGN'],[[.2,.8]])==[.8]
        assert c.average_precision(['AGN','SF_SPEC','AGN'],[.9,.8,.1])==(1+.6666666666666666)/2
        assert c.average_precision(['AGN','VSTAR'],[.5,.5])==.5
        return {'all_review':m,'probability_mapping':'classes_ lookup verified','tied_AP':.5}
    run('T17','Object-level action denominators, NA zeros and classes_ mapping',t17)
    def t18():
        rows=[dict(canonical_object_id=str(i),score=i/10,eligible=(i<3),label=['AGN','SF_SPEC','VSTAR','AGN'][i]) for i in range(4)]
        d=c.ranking_review(rows)
        assert all(v['assigned_class'] is None and v['automatic_action'] is None for v in d)
        assert d[-1]['review_selected'] and any(v['reason']=='LOWER_RANK_UNCLASSIFIED' for v in d)
        metrics=c.review_metrics(rows,d)
        assert metrics['scoreable_denominator']==3 and metrics['known_object_denominator']==4
        return {'decisions':d,'metrics':metrics}
    run('T18','Lower ranking is not negative/SF; hard review counted separately',t18)
    def t19():
        p=out/'SIMULATION_NOT_FIT_LEDGER.jsonl'
        p.write_bytes(c.canonical_json({'event':'INIT','version':c.VERSION,'namespace':'SIMULATION_NO_FIT','fit_limit':24,'wall_limit_seconds':3600})+b'\n')
        meta={'stage':'SYNTHETIC','model':'NO_ESTIMATOR_CALL','n_objects':0,'input_sha256':fixture_hash,'code_sha256':code_hash,'scope':'SIMULATION_NO_FIT'}
        with c.FitLedger(p,'SIMULATION_NO_FIT') as ledger:
            i=ledger.reserve(meta,10); ledger.finish(i,'FAILED',.01,.001,None,'SIMULATED_FAILURE_NO_FIT')
            probe="import sys; from sci_core import FitLedger;\ntry:\n with FitLedger(sys.argv[1],'SIMULATION_NO_FIT'): pass\nexcept (OSError,ValueError): print('LOCK_REFUSED')\nelse: raise SystemExit(9)"
            res=subprocess.run([sys.executable,'-B','-c',probe,str(p)],cwd=ROOT,capture_output=True,text=True,timeout=20)
            assert res.returncode==0 and 'LOCK_REFUSED' in res.stdout
        code="from sci_core import FitLedger; import sys;\nwith FitLedger(sys.argv[1],'SIMULATION_NO_FIT') as x: print(len(x.starts))"
        res=subprocess.run([sys.executable,'-B','-c',code,str(p)],cwd=ROOT,capture_output=True,text=True,timeout=20)
        assert res.returncode==0 and res.stdout.strip()=='1'
        with c.FitLedger(p,'SIMULATION_NO_FIT') as ledger:
            for _ in range(23):
                i=ledger.reserve(meta,10); ledger.finish(i,'FINISHED',.01,.001,None)
            rejects(lambda:ledger.reserve(meta,10),'FIT_LIMIT_EXHAUSTED')
        rejects(lambda:c.download_gate(None,10,10),'HISTORY_UPPER_UNKNOWN')
        assert c.failed_transfer_charge(100,None)==100
        assert c.download_gate(100,100,100)==300
        return 'Cross-process lock/refuse/restart/failed-start count/exhaustion verified on simulation events; actual fit calls=0'
    run('T19','Persistent failed-start budget and download unknown gate',t19)
    def t20():
        model=FixedProbabilityStub()
        result=b.save_reload_verified(model,[[.2],[.8]],out/'SYNTHETIC_STUB.pickle')
        rows=object_rows()
        c.save_prediction_snapshot(out/'SYNTHETIC_PREDICTIONS.json',rows,['SF_SPEC','AGN'],[[.4,.6]]*9,code_hash)
        rejects(lambda:c.feature_matrix([{'features':{'ccd':2}}],{'approved':{}},['ccd'],['P']),'FEATURE_NOT_ALLOWLISTED')
        check="import sys; sys.dont_write_bytecode=True; import pathlib; import sci_core, baseline_v2; print('IMPORT_OK')"
        env=dict(os.environ,PYTHONDONTWRITEBYTECODE='1')
        before={str(p):c.digest_bytes(p.read_bytes()) for p in ROOT.rglob('*') if p.is_file()}
        res=subprocess.run([sys.executable,'-B','-c',check],cwd=ROOT,capture_output=True,text=True,timeout=20,env=env)
        after={str(p):c.digest_bytes(p.read_bytes()) for p in ROOT.rglob('*') if p.is_file()}
        assert before==after and res.returncode==0 and res.stdout.strip()=='IMPORT_OK'
        for name in ('sci_core.py','baseline_v2.py'):
            tree=ast.parse((ROOT/name).read_text(encoding='utf-8'))
            assert not any(isinstance(n,ast.Call) and isinstance(n.func,ast.Attribute) and n.func.attr=='fit' for n in ast.walk(tree))
        return dict(result, import_tree_unchanged=True, actual_fit_calls=0)
    run('T20','Serialization exact with deterministic stub; positive schema; import leaves files unchanged',t20,
        'Real sklearn model serialization and Windows8GiB hard-limit path NOT_RUN; training orchestration disabled')
    def t21():
        rows=object_rows()
        for r in rows:r['score_a']=.5; r['score_b']=.7 if r['label']=='AGN' else .2
        rows[1]['leakage_group_id']=rows[0]['leakage_group_id']
        result=c.paired_group_bootstrap(rows,200)
        assert result['independent_objects']==9 and result['independent_groups']==8 and result['paired']
        assert c.paired_group_bootstrap([rows[0]],20)['valid']==0
        return result
    run('T21','Paired bootstrap resamples groups; missing-class replicates are NA',t21)
    def t22():
        res=subprocess.run([sys.executable,'-B',str(ROOT/'baseline_v2.py'),'--run'],cwd=ROOT,capture_output=True,text=True,timeout=20)
        assert res.returncode==2
        data=json.loads(res.stdout); assert data['status']=='BLOCKED' and data['actual_fit_count_this_task']==0
        assert len((ROOT/'persistent_fit_ledger'/'fits.jsonl').read_bytes().splitlines())==1
        return data
    run('T22','Attempted run fails closed; no real or synthetic fit consumed',t22)
    records.sort(key=lambda x:x['test_id'])
    summary={'scope':'SYNTHETIC_AND_STATIC_ONLY','actual_science_fit_calls':0,'actual_synthetic_fit_calls':0,
             'ledger_simulated_start_events':24,'results':records,'cpu_seconds_parent':time.process_time()-cpu,
             'wall_seconds_including_children':time.perf_counter()-start,'child_cpu_seconds':'NOT_SEPARATELY_METERED',
             'peak_memory_bytes':'NOT_METERED','counts':{s:sum(r['status']==s for r in records) for s in ('PASS','PARTIAL','FAIL','NOT_RUN')}}
    c.write_new(out/'RESULTS.json',summary)
    print(json.dumps({k:v for k,v in summary.items() if k!='results'},ensure_ascii=False))
    return int(any(r['status']=='FAIL' for r in records))

if __name__=='__main__': raise SystemExit(main())
