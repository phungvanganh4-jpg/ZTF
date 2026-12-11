from cal_core import *
dest=P/'state/TIME_LOOKUP.json'
if dest.exists():
    print('TIME_LOOKUP_REUSED',flush=True)
    sys.exit(0)
evidence=[];used=0
base=Path('REDACTED_LOCAL_PATH/egs47/AGN-curve/workspace_ccdid-1')
for v in range(21):
    ev={'var':v,'directories':[],'actual_input_ids':None,'TIME_STATUS':'TIME_UNKNOWN','t_start':None,'t_end':None,'t_eff':None,'time_system':None}
    for directory in [base/'r_coadd'/('var_'+str(v)),base/'r_resample'/('resample_'+str(v))]:
        entry={'path':str(directory),'entries':[],'records':[]}
        try:
            with os.scandir(str(directory)) as it:
                for k,e in enumerate(it):
                    if k>=128:entry['status']='ENTRY_LIMIT_STOP';break
                    entry['entries'].append(e.name)
                    if e.is_file(follow_symlinks=False) and e.name.lower().endswith(('.xml','.log','.txt','.json','.list','.lst')):
                        if used>=4194304:entry['status']='TIME_TEXT_BYTE_LIMIT_STOP';break
                        with Path(e.path).open('rb') as rf:b=rf.read(min(131072,4194304-used))
                        used+=len(b);entry['records'].append({'name':e.name,'text':b.decode('utf-8',errors='replace'),'truncated':e.stat(follow_symlinks=False).st_size>len(b)})
            entry.setdefault('status','READABLE')
        except Exception as exc:entry['status']='UNREADABLE';entry['error']=repr(exc)
        ev['directories'].append(entry)
    found=sum(len(d['records']) for d in ev['directories'])
    ev['reason']='NO_SUCCESSFUL_INPUT_MEMBERSHIP_RECORD_IN_SCOPED_DIRECTORIES' if not found else 'RECORDS_REQUIRE_OUTPUT_BINDING_REVIEW'
    evidence.append(ev)
dump('state/TIME_LOOKUP.json',evidence)
print('TIME_LOOKUP',json.dumps({'windows':len(evidence),'record_files':sum(len(d['records']) for e in evidence for d in e['directories']),'text_bytes':used,'directory_statuses':{s:sum(d['status']==s for e in evidence for d in e['directories']) for s in set(d['status'] for e in evidence for d in e['directories'])},'resample_entries':sum(len(e['directories'][1]['entries']) for e in evidence)}),flush=True)
