"""Stop this acquisition tranche at its cumulative body-byte soft boundary."""
import json,pathlib,time
from datetime import datetime,timezone
R=pathlib.Path(__file__).resolve().parent
limit=5*1024**3
while not (R/'STOP_HATS').exists():
    n=0
    for line in (R/'hats_http.jsonl').read_text(encoding='utf8').splitlines():
        try:n+=json.loads(line).get('download_bytes',0)
        except json.JSONDecodeError:pass
    if n>=limit:
        (R/'STOP_HATS').write_text('Root tranche boundary: cumulative production HATS HTTP reached 5 GiB; finish the current row group, start no new partition. Historical H remains UNKNOWN.',encoding='utf8')
        (R/'SOFT_BOUNDARY_STOP.json').write_text(json.dumps({'utc':datetime.now(timezone.utc).isoformat(),'cumulative_observed_body_bytes':n,'soft_boundary_bytes':limit,'action':'stop_after_current_row_groups','historical_H':'UNKNOWN'},indent=2),encoding='utf8')
        print('STOP_SIGNAL_WRITTEN',n,flush=True)
        break
    time.sleep(10)
print('BOUNDARY_CONTROLLER_FINISHED',flush=True)
