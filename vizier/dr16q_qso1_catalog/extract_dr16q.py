import gzip,csv,json,pathlib,datetime,collections
p=pathlib.Path(__file__).resolve().parent
fields=[('SDSS',1,18),('RAJ2000',20,29),('DEJ2000',31,40),('QSO',181,181),('z',183,193),('r_z',195,203),('Plate',42,46),('MJD',48,52),('Fiber',54,57),('Class',134,135),('f_zvis',131,132)]
counts=collections.Counter(); n=0; lo=[float('inf')]*2; hi=[float('-inf')]*2
with gzip.open(p/'dr16q.dat.gz','rt',encoding='ascii') as src,open(p/'dr16q_qso1.tsv','w',newline='') as out:
    w=csv.writer(out,delimiter='\t',lineterminator='\n');w.writerow([x[0] for x in fields])
    for line in src:
        assert len(line.rstrip('\n'))==2099, (n,len(line))
        n+=1;qso=line[180];counts[qso]+=1
        if qso!='1':continue
        row=[line[a-1:b].strip() for _,a,b in fields]
        for i,x in enumerate(row[1:3]):
            x=float(x);lo[i]=min(lo[i],x);hi[i]=max(hi[i],x)
        assert 0<=float(row[1])<360 and -90<=float(row[2])<=90
        w.writerow(row)
assert n==750414, n
meta={'catalog':'VII/289/dr16q','title':'SDSS quasar catalog, sixteenth data release (DR16Q), Lyke et al. 2020','downloaded_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'source_url':'https://vizier.cfa.harvard.edu/ftp/cats/VII/289/dr16q.dat.gz','readme_url':'https://vizier.cfa.harvard.edu/ftp/cats/VII/289/ReadMe','source_rows':n,'source_qso_flag_counts':dict(counts),'filter':'QSO = 1','output_rows':counts['1'],'output_file':'dr16q_qso1.tsv','output_bytes':(p/'dr16q_qso1.tsv').stat().st_size,'source_gzip_bytes':(p/'dr16q.dat.gz').stat().st_size,'columns':[{'name':k,'source_bytes_1_indexed_inclusive':[a,b]} for k,a,b in fields],'coordinates':'J2000 degrees; source fixed-width RAdeg and DEdeg renamed RAJ2000 and DEJ2000 to match VizieR query labels','coordinate_ranges':{'RAJ2000':[lo[0],hi[0]],'DEJ2000':[lo[1],hi[1]]},'nulls':'Source blank values retained as empty TSV fields; source numeric sentinel values retained unchanged. See ReadMe for interpretations.','validation':'Full source row count, fixed record width, gzip decoding/CRC, QSO selection, numeric coordinate ranges checked; no cryptographic hash audit.'}
(p/'metadata.json').write_text(json.dumps(meta,indent=2)+'\n');print(json.dumps(meta,indent=2))
