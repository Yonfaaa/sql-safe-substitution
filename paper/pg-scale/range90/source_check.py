import tarfile,pathlib,hashlib,json
roots={p:pathlib.Path('/tmp/obs',p,'src') for p in ('stock','inferred')}
base=pathlib.Path('/tmp/pg.tar.bz2')
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
assert sha(base)=='555610c24d53e4316da5b7d3fc25c279d96856d5e0e23ee308c328c5fa881d9f'
d={'release':'PostgreSQL 18.6','tarball_sha256':sha(base),'release_regular_files':0,'differences_in_release_files':{p:[] for p in roots},'added_optimizer_inputs':{}}
with tarfile.open(base,'r|bz2') as t:
    for f in t:
        if not f.isfile():continue
        rel=f.name.split('/',1)[1]
        data=t.extractfile(f).read()
        d['release_regular_files']+=1
        for p,root in roots.items():
            path=root/rel
            if not path.is_file() or path.read_bytes()!=data:d['differences_in_release_files'][p].append(rel)
assert not d['differences_in_release_files']['stock']
for name,rel in [('observations.inc','observations.inc'),('transfers.h','generated/transfers.h')]:
    path=roots['inferred']/'src/backend/optimizer/util'/name
    assert sha(path)==sha(pathlib.Path('/repo/experiments/inference',rel))
    d['added_optimizer_inputs'][name]=sha(path)
d['binaries']={p:sha(root.parent/'binroot/bin/postgres') for p,root in roots.items()}
print(json.dumps(d,indent=2))
