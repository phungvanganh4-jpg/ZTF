"""Refresh cumulative provenance when the acquisition agent atomically adds matches."""
from pathlib import Path
import subprocess,sys,time
P=Path(__file__).resolve().parent
source=P.parent/'acquisition/matched_extra_identities.csv'
signature=None
while not (P/'STOP_EXTRA_ENRICHMENT').exists():
    if source.exists():
        s=source.stat();current=(s.st_mtime_ns,s.st_size)
        if current!=signature:
            result=subprocess.run([sys.executable,str(P/'enrich_cached_matches.py'),'--matches',str(source),'--prefix','cached_extra_current'])
            if result.returncode==0:signature=current
    time.sleep(25)
