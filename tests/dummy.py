#!/usr/bin/env python
# QDIR --name directive
# QDIR --interval 0.1
# QDIR --output {name}.out
from time import asctime, sleep

print(asctime(), "Starting dummy job")
sleepTime = 2
sleep(sleepTime)
print(asctime(), "Ending dummy job")
