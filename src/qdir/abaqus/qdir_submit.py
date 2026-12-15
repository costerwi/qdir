"""Abaqus Queue class to create a job script and submit it to qdir

This module is compatible with at least Abaqus 2019 thru 2027
under Windows and Linux.

Carl Osterwisch, January 2024
"""

from __future__ import print_function, with_statement  # use Python3 syntax

__all__ = ["QDirQueue"]

import os
from string import Template
from subprocess import Popen
from textwrap import dedent

import uti
from driverQueues import Queue

dirname = os.path.dirname(os.path.normpath(__file__))


def init(queues, queue=None):
    """Add the queue instance, QDirQueue() by default, to dict of solver queues"""
    if queue is None:
        queue = QDirQueue()
    assert isinstance(queue, QDirQueue)
    queues[queue.name] = queue  # add to solver
    queues.setdefault("default", queue)
    initCAE(queue)  # also add to CAE


def initCAE(queue):
    """Register callback to add queue to Abaqus CAE Job queues"""
    try:
        from abaqus import addImportCallback, session
        from abaqusConstants import UNIX, WINDOWS
    except ImportError:
        return  # not running within CAE
    assert isinstance(queue, QDirQueue)
    if uti.getPlatform().startswith("win"):
        platform = WINDOWS
    else:
        platform = UNIX

    def addQueue(moduleName, userData):
        """Add queue to list of selectable Abaqus CAE Job queues"""
        if queue.name not in session.queues:
            session.Queue(
                name=queue.name,
                queueName=queue.name,
                hostName="localhost",
                remotePlatform=platform,
                driver="qdir",
                directory=queue.qdir_queue,
                description=getattr(queue, "description", "Sequential job queue"),
            )

    addImportCallback("job", addQueue)


def submitCAEJobs(qName, nameList=None):
    """For specified CAE Jobs (all by default), set the queue and submit to queue"""
    import abaqus

    for job in abaqus.mdb.jobs.values():
        if not nameList or job.name in nameList:
            try:
                print("Submitting {} to {}".format(job.name, qName))
                job.setValues(queue=qName)
                job.submit()
            except abaqus.AbaqusException as e:
                print(e)


def dequeueCAEJobs(qName, jobList, nameList):
    """Called by CAE to dequeue list of jobIds, reset Submitted status"""
    import abaqus
    from abaqusConstants import SUBMITTED

    assert len(jobList) > 0
    python = os.environ.get("QDIR_PYTHON", "python3")
    qdel = [python, "-m", "qdir.qdel"] + jobList
    sessionQueue = abaqus.session.queues[qName]
    assert sessionQueue.driver == "qdir"
    env = os.environ.copy()
    if sessionQueue.directory:
        env["QDIR_QUEUE"] = sessionQueue.directory
    del env["PYTHONPATH"]  # remove Abaqus modified PYTHONPATH
    Popen(cmd, env=env)

    nameSet = set(nameList or [])
    for job in abaqus.mdb.jobs.values():
        if job.status == SUBMITTED and job.queue == qName and job.name in nameSet:
            # Jobs in "Submitted" status do not receive notification when they
            # are dequeued so their status must be reset manually:
            job.clearMessages()


class QDirQueue(Queue):
    """Creates a job script and submits it to a qdir queue."""

    def __init__(self, name=None):
        if hasattr(Queue, "__init__"):
            Queue.__init__(self)
        self.name = name or "qdir"
        self.qdir_queue = ""
        self.description = ""
        if uti.getPlatform().startswith("win"):
            # Windows OS
            self.extension = ".cmd"  # job script filename extension
            self.setenv = "set"  # shell command to set environment variables
            self.template = Template(  # job script template
                dedent(
                    """\
                @echo off
                rem QDIR --name "$job"
                rem QDIR --output "{name}.log"
                set JOB="$job"
                set ABAQUS="$abaqus"
                $exports
                cd /D "%~dp0"

                set t=0
                :do
                if not exist %JOB%.lck goto done
                    set /a t+=5
                    echo Paused %t% seconds for %JOB%.lck to clear
                    ping 127.0.0.1 -n 6 >nul
                    if not %t%==90 goto do
                :done

                %ABAQUS% python -u %JOB%.com
                """
                )
            )

        else:
            # Non-Windows OS
            self.extension = ".sh"  # job script filename extension
            self.setenv = "export"  # shell command to set environment variables
            self.template = Template(  # job script template
                dedent(
                    """\
                #!/bin/sh
                #QDIR --name "$job"
                #QDIR --output "{name}.log"
                JOB="$job"
                ABAQUS="$abaqus"
                $exports
                cd "$$(dirname "$$0")"

                let t=0
                while [[ -e "$$JOB.lck" && $$t != 90 ]]
                do
                    let t+=5
                    echo Paused $$t seconds for $$JOB.lck to clear
                    sleep 5
                done

                umask 0007
                exec "$$ABAQUS" python -u "$$JOB.com"
                """
                )
            )

    def exports(self, options, env):
        """Return a dict of os.environ settings to be inserted into the command script"""
        exports = {}
        if uti.getProductVersion() == "Abaqus 2026":
            exports["ABQ_DLALLOCATOR"] = "1"  # example usage for BR10000415659
        return exports

    def createJobScript(self, options, env):
        """Create shell script to run Abaqus job"""
        job = options["job"]
        scriptName = os.path.join(".", job + self.extension)
        exports = self.exports(options, env) or ""
        if isinstance(exports, dict):
            # expand dict of os.environ settings to multiline str
            exports = "\n".join(
                self.setenv + " {0}={1}".format(*i) for i in sorted(exports.items())
            )

        with open(scriptName, "w") as jobFile:
            print(
                self.template.substitute(
                    abaqus=env["ABA_COMMAND"],
                    job=job,
                    exports=exports,
                ),
                file=jobFile,
            )
        try:
            os.chmod(scriptName, 0o775)  # Set permissions
        except OSError:
            pass
        return scriptName

    def submit(self, options, env):
        """Create Abaqus job script and submit it to qdir"""
        scriptName = self.createJobScript(options, env)
        cmd = "python3 -m qdir.qsub {!r}".format(scriptName)
        localenv = env.copy()
        if self.qdir_queue:
            localenv["QDIR_QUEUE"] = self.qdir_queue
        del localenv["PYTHONPATH"]  # remove Abaqus modified PYTHONPATH
        return self.spawn(cmd, localenv, options.get("verbose", 0))
