"""Check qdir installation

This short script is meant to be invoked as `python3 -m qdir` and will check
for the availability of qsub, qstat, and qdel in the user's PATH.
"""

import os
import shutil
import sys
import sysconfig

from qdir import __url__, __version__

scripts = "qsub", "qstat", "qdel"

print("QDir job queue module", __version__, __url__)
print("Python executable: ", sys.executable)
print("Python platform:", sysconfig.get_platform())
print("Python version:", sys.version)

schemeDirs = set()
for scheme in sysconfig.get_scheme_names():
    p = sysconfig.get_path("scripts", scheme)
    if not p:
        continue
    schemeDirs.add(p)

print("Checking for scripts in PATH")
path = os.environ.get("PATH", "")
for p in path.split(os.pathsep):
    found = [script for script in scripts if shutil.which(script, path=p)]
    if not any(found):
        continue
    print("\t", p, *found)
