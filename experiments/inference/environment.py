"""Record the actual experimental binary, interpreter and server settings."""
from hashlib import sha256
import json
import subprocess
import os
from pathlib import Path
import platform
import sys
from .run import session,RESULTS,HERE

def fingerprint():
    lab=Path(os.getenv("LAB","/tmp/obs"))
    def digest(file):
        return sha256(file.read_bytes()).hexdigest()
    info=dict(platform=platform.platform(),python=sys.version,
              packages=sorted(subprocess.check_output(["apk","info","-v"],text=True).splitlines()))
    info["sources"]={file:digest(HERE/file) for file in ("observations.inc","install.py","compile.py",
                     "generated/transfers.h","generated/derivations.json","solver/__init__.py")}
    info["builds"]={}
    for mode in ("stock","inferred"):
        tools=lab/mode/"binroot/bin"
        info["builds"][mode]=dict(sha=digest(tools/"postgres"),
                         configuration=subprocess.check_output([tools/"pg_config","--configure"],text=True).strip())
    with session() as c:
        info["version"]=c.execute("SELECT version()").fetchone()[0]
        params=("server_encoding","TimeZone","max_parallel_workers_per_gather","shared_buffers",
                "jit","work_mem","random_page_cost","effective_cache_size","autovacuum","fsync")
        info["settings"]={t:c.execute(f"SHOW {t}").fetchone()[0] for t in params}
    return info


if __name__=="__main__":
    out=fingerprint()
    (RESULTS/"environment.json").write_text(json.dumps(out,sort_keys=True,indent=2)+"\n")
    print(out["version"],out["settings"],out["builds"]["inferred"]["sha"])
