"""Generate new S0 contracts from preserved policy and historical metadata."""
import csv
import hashlib
import importlib.util
import json
import platform
import shutil
import sys
import time
from pathlib import Path

ROOT=Path(__file__).resolve().parent
SRC=ROOT/'source_package'
SCI=SRC/'ZTF_next_stage_decisions_20261015'
PREV=ROOT.parent/'queued_run_20261015_9a699968'
def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def output(name,x):
    with (ROOT/name).open('x',encoding='utf-8',newline='\n') as f:
        json.dump(x,f,indent=2,ensure_ascii=False,allow_nan=False)
        f.write('\n')
def text(name,s):
    with (ROOT/name).open('x',encoding='utf-8',newline='\n') as f: f.write(s)

def main():
    start=time.perf_counter(); cpu=time.process_time()
    checks=[]
    for manifest in (SRC/'PM_SHA256SUMS.txt',SCI/'SHA256SUMS.txt'):
        for line in manifest.read_text(encoding='utf-8-sig').splitlines():
            if not line.strip(): continue
            expected,name=line.split(None,1); name=name.lstrip('* ')
            p=manifest.parent/name
            actual=sha(p)
            checks.append({'manifest':str(manifest.relative_to(ROOT)),'file':str(p.relative_to(ROOT)),
                           'expected':expected,'actual':actual,'pass':actual==expected,'bytes':p.stat().st_size})
    assert all(x['pass'] for x in checks)
    output('SOURCE_VERIFICATION.json',{'state':'VERIFIED','checks':checks,'source_files_modified':False})
    template=json.loads((SCI/'03_政策与证据闸门模板.json').read_text(encoding='utf-8'))
    policy=template['policies']
    output('scientific_policy_manifest.json',{'decision_version':'SCI-20261015-v1','scientific_changes':[],
        'source_files':[{'file':str(p.relative_to(ROOT)),'bytes':p.stat().st_size,'sha256':sha(p)} for p in sorted(SCI.iterdir()) if p.is_file()],
        'management_source':{'path':'source_package/00_给Codex的项目管理指令.txt','sha256':sha(SRC/'00_给Codex的项目管理指令.txt')},
        'authorized_stages':['S0','BOUNDED_S1'],'real_training_authorized':False,'policies':policy})
    prior=json.loads((PREV/'DATA_CONTRACT.json').read_text(encoding='utf-8'))
    output('data_contract_v2.json',{'version':'SCI-20261015-v1','artifact':'POLICY_AND_SCHEMA_NOT_ACCEPTED_SCIENCE_PAYLOAD',
        'authoritative_previous_contract':{'path':prior['authoritative_server_path'],'expected_sha256':prior['authoritative_server_sha256'],
                                         'new_server_verification':'NOT_RUN_LOGIN_REQUIRED'},
        'preserved_local_reference':{'path':str(PREV/'DATA_CONTRACT.json'),'sha256':sha(PREV/'DATA_CONTRACT.json'),'is_full_server_contract':False},
        'counts':{'measurement_rows_reported':1639079,'tables_reported':22,'canonical_objects':None,'trusted_labels_added_this_task':0,'trusted_label_total':None},
        'layers':{'RAW_ARCHIVE':'immutable source values/measurement ID/stat/version; negative flux and sentinel values retained',
                  'NUMERIC_DERIVED':'float conversion + finite flags; not physical validity',
                  'SCIENCE_VALID':'separate per-field purpose masks; candidate99 excluded, PSF invalid does not drop AUTO; no feature approved'},
        'numeric_components':[{k:c.get(k) for k in ('source_column','array_index','output_column','unit','type','transformation')} for c in prior['column_contracts']],
        'measurement_key':['source_file_version','HDU','original_row_index'],
        'canonical_object_id':'verified physical object; not measurement row or connected component',
        'leakage_group_id':'shared dependence; can contain different physical objects/labels',
        'model_view':'exactly one unique canonical ID per row and prediction',
        'label_axes':['object_kind','agn_evidence','starformation_evidence','stellar_variability_evidence','raw_label','raw_subtype','origin_family','conflicts','evidence_date','freeze_date'],
        'label_classes':['AGN','SF_SPEC','VSTAR'],'unusable_states':['UNLABELED','AMBIGUOUS','OUT_OF_SCOPE'],
        'trainable':False,'disabled_assumptions':['MAG99 normal magnitude','automatic zero_mag addition','numeric FLAGS threshold','CLASS_STAR truth','CCD equals field','mtime/window index equals observing time']})
    formulas=['(Q75(F)-Q25(F))/median(F)','1.4826*median(abs(F-median(F)))/median(F)',
              '(sample_variance(F)-trace((I-11T/n)*C_noise)/(n-1))/mean(F)^2']
    output('feature_registry_v1.json',{'version':'SCI-20261015-v1','approved':{},
        'conditional':{n:{'formula':f,'group':'P','unit':'dimensionless','status':'DISABLED_PENDING_EVIDENCE',
            'evidence_sha256':None,'code_sha256':None,'approver':None,'test_ref':None,
            'input_range':'verified r, same photometry method and relative scale; >=10 exposure-disjoint windows; mean/median>0; mean flux SNR>=5',
            'mask':'verified covariance; detection-only coverage>=0.8 with actual opportunity denominator'} for n,f in zip(policy['feature_policy']['conditional_P_allowlist'],formulas)},
        'absolute_scale':'Unknown constant scale alone does not block relative P once relative calibration is verified',
        'signed_excess_variance':'negative retained','Q_M_S':'separate diagnostic groups; no approved members',
        'disabled':policy['feature_policy']['disabled_first_stage']})
    output('split_policy_v2.json',{'version':'SCI-20261015-v1','development_protocol_frozen':True,
        'holdout_policy_frozen':True,'holdout_assignments_exist':None,'holdout_seal_verified':None,
        'actual_holdout_state':'UNKNOWN','actual_development_assignments':'NOT_AVAILABLE_NO_VERIFIED_OBJECTS',
        'assignment_file':None,'assignment_sha256':None,'seed':20261015,'folds':3,
        'assignment_serialization':'sci_core.canonical_json SHA256; exact id_to_fold consumed, never regenerated at fit',
        'one_object_one_row':True,'split_group':'leakage_group_id','per_validation_fold':{'AGN':10,'SF_SPEC':5,'VSTAR':5},
        'legacy_538_or_current_22_are_fresh_final_test':False,'CCD_is_field':False,
        'no_final_test_blocks_independent_certification':True,'no_final_test_alone_blocks_development':False})
    gates={k:{'status':'UNKNOWN','evidence_ref':None,'sha256':None} for k in template['actual_evidence_gates']}
    output('actual_evidence_gates.json',gates)
    output('FIT_PLAN.json',{'version':'SCI-20261015-v1','limit':24,'stage':'SCI_FIRST_BASELINE_CUMULATIVE',
        'allocations':{'Dummy_3fold':3,'Q_LR_3fold':3,'P_LR_3fold':3,'P_HGB_3fold':3,'PplusQ_LR_3fold':3,
                       'selected_development_refit':1,'two_supported_transfer_directions':2,'optional_tri_3fold_and_refit':4,'failure_retry_reserve':2},
        'fits_this_task':0,'actual_science_fits':0,'actual_synthetic_fits':0,'ledger_simulations_are_fit_calls':False,
        'future_training_orchestration':'DISABLED_PENDING_S2_S5_AND_ENVIRONMENT_VALIDATION'})
    (ROOT/'persistent_fit_ledger').mkdir()
    with (ROOT/'persistent_fit_ledger'/'fits.jsonl').open('xb') as f:
        f.write((json.dumps({'event':'INIT','version':'SCI-20261015-v1','namespace':'REAL_SCI_STAGE','fit_limit':24,'wall_limit_seconds':3600,
                             'stage':'SCI_FIRST_BASELINE_CUMULATIVE','known_started_fits':0,
                             'basis':'New SCI stage; prior two rounds report zero fit; this S0 runs no estimator.fit. Earlier legacy research counts not claimed.'})+'\n').encode())
    text('persistent_fit_ledger/SPEC.txt','Persistent stage ledger: fits.jsonl is the single canonical log for the future SCI first baseline stage.\nMissing, malformed, stale unfinished START or locked ledger => BLOCKED; never auto-initialize/reset.\nOS exclusive lock held through reservation, fit and END. START is fsynced before any call; failed started fit consumes one of24.\nCrash START consumes a reservation and its full reserved wall; requires review before continuation.\nRecord stage/model/object count/input+code hash/scope/time/CPU/wall/peak memory/failure.\nS0 synthetic tests use separate clearly named simulation event logs and NEVER invoke estimator.fit; actual synthetic fits=0.\nFuture training must retain this exact ledger path and stage identity across sessions. Real executor/hard Windows memory path not validated.\n')
    output('DOWNLOAD_LEDGER.json',{'history_actual_bytes':None,'history_verified_upper_bound_bytes':None,'history_state':'UNKNOWN',
        'cap_bytes':50000000000,'science_download_attempts_this_task':0,'science_download_bytes_this_task':0,
        'metadata_file_downloads_from_server_this_task':0,'failed_retry_bytes_this_task':0,
        'browser_display_traffic':'NOT_METERED','public_document_web_tool_traffic':'NOT_METERED_NOT_SCIENCE_PAYLOAD',
        'science_download_permission':'BLOCKED','condition':'verified H + requested bytes + retry reserve <= 50,000,000,000',
        'failed_unmeasured_charge':'full requested file or block size; no reset'})
    output('LOCAL_ENVIRONMENT.json',{'python':sys.executable,'version':sys.version,'platform':platform.platform(),
        'available_modules':{m:importlib.util.find_spec(m) is not None for m in ('numpy','sklearn','scipy','astropy')},
        'disk_free_bytes':shutil.disk_usage(ROOT).free,'installed_packages_this_task':[],
        'windows_hard_memory_path':'NOT_RUN','training':'NOT_RUN'})
    output('READ_AUDIT_CURRENT.json',{'fully_read':['00_给Codex的项目管理指令.txt','01_科学决策与Astra实施规范.md','02_Astra执行入口.md','03_政策与证据闸门模板.json','04_证据核对与待补信息.md','06_最低验收测试清单.md','交付验收清单.txt'],
        'not_claimed_fully_read':['05_READ_AUDIT.json','nested original ZIP contents'],
        'prior_used':['baseline.py','DATA_CONTRACT.json structured reference fields','prior reports and logs in evidence appendix'],
        'read_repair':'01 initial output truncated; missing lines163-242 read separately; 04 read in two chunks; prior large local contract output truncated and not claimed full human review',
        'server_new_reads':0,'private_science_rows_read':0})
    text('evidence_requests.md','# 最小证据需求（不是新科学决定）\n\n'
        '1. 权威契约：先 stat DATA_CONTRACT.json 及小 manifest，核对已登记 SHA256。单文件超过128KiB即停止全文读取；不要拆段绕限额，申请准确字节后续授权。\n'
        '2. 生成链：22份根目录CCD副本与实际输入、软件版本、运行参数、复制映射。egs47代码和默认配置仅支持线索，不证明目标运行。\n'
        '3. 测位：实际WORLD轴、frame、单位、WCS、观测epoch及不确定度；EQUINOX不当epoch。未经验证不做关联。\n'
        '4. 窗口：真实曝光ID、时间/时标、filter、权重、重叠、非检出与机会分母；var索引不是时间，22表每CCD×名义波段只有一表。\n'
        '5. 测光：同方法跨历元相对标定、误差/共同参考协方差、seeing依赖、实际零点应用；未知绝对常数不自动否定已证实的相对尺度。\n'
        '6. 标签：固定DR16Q_v4、MPA-JHU DR8、Gaia DR3 SOS实际字段枚举、质量和原始证据家族；不查询私有对象、不写标签。\n'
        '7. 历史科学下载：可核实累计上界H及失败/重复记录。H UNKNOWN保持阻塞，不用本地文件大小推历史。\n'
        '8. 环境：现有项目Python无sklearn；Windows8GiB硬限未测。只列环境负责人下一步，不安装。\n')
    output('S0_PREPARATION_RESOURCE.json',{'cpu_seconds':time.process_time()-cpu,'wall_seconds':time.perf_counter()-start,'scope':'prepare_s0.py process only'})
    print(json.dumps({'source_checksum_checks':len(checks),'passed':all(x['pass'] for x in checks),'outputs':'S0 contracts created','fit_calls':0}))

if __name__=='__main__': main()
