"""One synchronous worker; combined parent/native-child CPU and RSS accounting."""
import os,time,json,resource,subprocess,signal,math
from pathlib import Path
P=Path('REDACTED_LOCAL_PATH/ztf_s18cal_v12_resume_20261016_c63f8b2e')
STATE=P/'state/SESSION_RESOURCE.json'
old=json.load(STATE.open()) if STATE.exists() else {'start_unix':time.time(),'cpu_completed_s':0,'stages':[]}
prior_cpu=old['cpu_completed_s'];started=time.time();live=None;peak_combined=0
def proc(pid):
    try:
        fields=Path('/proc/%s/stat'%pid).read_text().rsplit(')',1)[1].split()
        return (int(fields[11])+int(fields[12]))/os.sysconf('SC_CLK_TCK'),int(fields[21])*os.sysconf('SC_PAGE_SIZE')
    except FileNotFoundError:return 0,0
def checkpoint(save=False):
    global peak_combined
    u=resource.getrusage(resource.RUSAGE_CHILDREN);childcpu=u.ru_utime+u.ru_stime
    lc,lr=proc(live.pid) if live is not None and live.poll() is None else (0,0)
    _,rss=proc(os.getpid());peak_combined=max(peak_combined,rss+lr)
    cpu=prior_cpu+time.process_time()+childcpu+lc;wall=time.time()-old['start_unix']
    if save:
        out={**old,'cpu_completed_s':prior_cpu+time.process_time()+childcpu,'elapsed_wall_s':wall,'peak_combined_rss_bytes':max(old.get('peak_combined_rss_bytes',0),peak_combined),'last_checkpoint_unix':time.time(),'stages':old['stages']+[{'stage':os.environ.get('S18_STAGE','unknown'),'wall_s':time.time()-started,'self_cpu_s':time.process_time(),'child_cpu_s':childcpu,'maxrss_kib':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss}]}
        STATE.write_text(json.dumps(out,indent=2))
    if cpu>3600 or wall>7200 or rss+lr>2147483648:
        if live is not None and live.poll() is None:live.kill();live.wait()
        raise RuntimeError('RESOURCE_BUDGET_STOP cpu=%.2f wall=%.2f combined_rss=%d'%(cpu,wall,rss+lr))
def guarded_run(cmd,log,timeout):
    global live
    checkpoint();start=time.time();why=None
    with log.open('x') as f:
        live=subprocess.Popen(cmd,stdout=f,stderr=subprocess.STDOUT,cwd=str(P))
        try:
            while live.poll() is None:
                checkpoint()
                if time.time()-start>timeout:why='TIMEOUT_300_SECONDS';live.kill();break
                time.sleep(.2)
            rc=live.wait()
        except BaseException:
            live.kill();live.wait();raise
        finally:live=None
    return {'returncode':rc,'failure':why,'wall_s':time.time()-start}
def alarm(signum,frame):checkpoint()
signal.signal(signal.SIGALRM,alarm);signal.setitimer(signal.ITIMER_REAL,2,2)
