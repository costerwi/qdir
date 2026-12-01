#!/usr/bin/env python
# QDIR --name directive
# QDIR --interval 0.1
# QDIR --output {name}.out
from pprint import pprint
from time import asctime, sleep

import psutil

print(asctime(), "Starting dummy job")
p = psutil.Process()
pprint(p.as_dict())
sleep(2)
print(asctime(), "Ending dummy job")
