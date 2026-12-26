"""A very low overhead sequential job queue for the local machine

This type of queue is ideal when you have multiple commands (jobs)
that must run sequentially rather than in parallel,
often due to resource constraints or dependencies.
For example, to run several finite element analysis models in sequence.

Each job runs a user specified command with optional parameters.
The command may be an executable program or batch file (job script).
Jobs are executed one at a time in the order they were submitted.
You can add jobs to the end of the queue at any time,
monitor the current job list and remove unwanted jobs as necessary.
(see [usage](#usage) below)

This queue operates by maintaining a directory of small job status files.
When a new job is added, it identifies preceeding jobs by their status files
and then creates its own file.
Each job waits for all preceding jobs to finish before running its command.
By default, jobs check every 2 seconds for their turn to run.
Once a job finishes, it deletes its status file.

The queue directory where status files are stored may be set to a
shared location on multi-user systems
in order to coordinate sequential execution among all users.
"""

__author__ = "Carl Osterwisch"
__version__ = "1.4.4"
__url__ = "https://github.com/costerwi/qdir/"

import json
import os
import signal
import string
import subprocess
import sys
from argparse import ArgumentParser, Namespace
from pathlib import Path
from tempfile import gettempdir
from time import asctime, perf_counter, sleep

import psutil
from filelock import FileLock

default = Namespace

parser = ArgumentParser(epilog=f"qdir {__version__} {__url__}")
default.queue = Path(os.environ.get("QDIR_QUEUE", gettempdir()))
parser.add_argument(
    "-q",
    "--queue",
    type=Path,
    help="Directory to store the queue files. "
    f"Default is environment variable QDIR_QUEUE or {default.queue}",
    default=default.queue,
)
default.verbose = int(os.environ.get("QDIR_VERBOSE", "2"))
parser.add_argument(
    "-v",
    "--verbose",
    type=int,
    help="Verbosity level, integer 0 thru 3 regulating the amount of output from qdir commands. "
    f"Default is environment variable QDIR_VERBOSE or {default.verbose}",
    default=default.verbose,
)
parser.add_argument("--version", action="version", version=f"qdir {__version__}")

qFileSuffix = os.environ.get("QDIR_SUFFIX", ".qdir")  # suffix for queue files


class Formatter(string.Formatter):
    """String formatter also supporting negative index for {cmd[-1]}"""

    def get_field(self, field_name, args, kwargs):
        first, rest = string._string.formatter_field_name_split(field_name)
        obj = self.get_value(first, args, kwargs)

        # loop through the rest of the field_name, doing
        #  getattr or getitem as needed
        for is_attr, i in rest:
            if is_attr:
                obj = getattr(obj, i)
            elif hasattr(obj, "index"):  # list-like
                obj = obj[int(i)]
            else:
                obj = obj[i]

        return obj, first


class JobProcess(psutil.Process):
    """Class to contain process information about a running job"""

    def __init__(self, qFilePath: Path):
        super().__init__(pid=int(qFilePath.stem))
        self.qFilePath = qFilePath
        self.jobInfo = {
            "jobId": str(self.pid),
            "name": "Unknown",
        }
        # Retrieve some information from the Process
        pAttrs = self.as_dict(attrs=["username", "create_time", "cmdline", "cwd"])
        self.jobInfo["owner"] = pAttrs.get("username", "Unknown")
        self.jobInfo["create_time"] = pAttrs.get("create_time", 0)
        self.jobInfo["cmd"] = pAttrs.get("cmdline", [])  # includes qsub and its options
        self.jobInfo["directory"] = pAttrs.get("cwd", "Unknown")
        # Retrieve accurate information from the qFilePath, if possible
        try:
            with qFilePath.open() as qFile:
                self.jobInfo.update(json.load(qFile))
        except FileNotFoundError:
            raise psutil.NoSuchProcess(self.pid)
        except (PermissionError, json.JSONDecodeError):
            pass  # keep values from the Process
        if 0.1 < abs(
            self.create_time() - self.jobInfo.get("create_time", self.create_time())
        ):
            # Same pid but different create_time
            raise psutil.NoSuchProcess(self.pid)
        # Add transient attributes
        now = perf_counter()
        self.jobInfo["duration"] = humanDuration(
            now - self.jobInfo.get("perf_counter", now)
        )

    def dequeue(self):
        """Delete qFile to abort job"""
        self.qFilePath.unlink(missing_ok=True)
        if os.name == "posix":
            # On Linux the SIGTERM signal has immediate effect
            self.terminate()


class Queue:
    """Main class for qdir job queue"""

    def __init__(self, **kwargs):
        """Create the queue, allowing parameters to override defaults"""
        for parameter, value in vars(default).items():
            setattr(self, parameter, kwargs.pop(parameter, value))
        if not self.queue.is_dir():
            raise FileNotFoundError(f"The QDIR directory {self.queue} does not exist")
        if not os.access(self.queue, os.W_OK):
            raise PermissionError(f"The QDIR directory {self.queue} is not writable")

    def getQueuedJobs(self) -> list[JobProcess]:
        """Yield Process for currently queued jobs, sorted oldest to newest."""
        queuedJobs = []
        for filePath in self.queue.glob(
            "*" + qFileSuffix
        ):  # loop over potential qFiles
            if not filePath.stem.isnumeric():
                continue
            if not filePath.is_file():
                continue
            try:
                queuedJobs.append(JobProcess(filePath))
            except psutil.NoSuchProcess:
                # Remove orphaned qFile
                filePath.unlink(missing_ok=True)
        return sorted(queuedJobs, key=lambda job: job.jobInfo.get("create_time"))

    def enqueue(self, cmd: list[str]):
        """Wait in queue until prior jobs finish, then run cmd"""
        import shutil

        if len(cmd) < 1:
            raise SyntaxError("Missing cmd")
        if self.verbose >= 1 and not shutil.which(cmd[0]):
            print(f"WARNING: {cmd[0]} is not in PATH", file=sys.stderr)
        if self.interval <= 0:
            self.interval = 0.1  # special case

        cmdProcess = None  # Process running the cmd, if any

        p = psutil.Process()
        with p.oneshot():
            jobInfo = {  # information about this job
                "jobId": str(p.pid),  # process id of this script
                "name": "",
                "owner": p.username(),
                "create_time": p.create_time(),
                "perf_counter": perf_counter(),  # time enqueued
                "cmd": cmd,  # type: list[str]
                "directory": p.cwd(),
                "affinity": self.affinity,
            }
        jobInfo["name"] = Formatter().format(self.name, **jobInfo)  # format name

        def updateStatus(priority, status, save=True):
            """Notify user of status change and optionally save in qFile"""
            now = perf_counter()
            jobInfo["status"] = status
            jobInfo["time"] = asctime()
            jobInfo.setdefault("history", [])
            ji = jobInfo.copy()  # contain transient jobInfo fields never saved
            ji["duration"] = humanDuration(now - ji["perf_counter"])
            jobInfo["perf_counter"] = now  # reset for current status
            if status == "Started":
                jobInfo["history"].append(f"Waited in queue {ji['duration']}")
            jobInfo["history"].append("{time} {status}".format(**ji))
            if self.verbose >= priority:
                # Echo status to the terminal
                print(Formatter().format(self.status, **ji))
            if save:
                with qFilePath.open("w") as qFile:
                    json.dump(jobInfo, qFile)

        qFilePath = (self.queue / jobInfo["jobId"]).with_suffix(qFileSuffix)
        lock = FileLock(self.queue / "qdir.lock")  # prevent previousJobs race
        with lock.acquire(timeout=5):
            previousJobs = self.getQueuedJobs()
            jobInfo["position"] = len(previousJobs) + 1  # initial position
            jobInfo["behind"] = [job.jobInfo["jobId"] for job in previousJobs]
            updateStatus(priority=2, status="Queued")

        def terminateCmd(sig=None, frame=None):
            """Terminate the cmd if running or dequeue this job if not"""
            nonlocal cmdProcess
            result = ""
            qFilePath.unlink(missing_ok=True)  # remove its qFile
            if cmdProcess is None:
                # removed from the queue before starting
                result = ".. Dequeued"
            elif hasattr(cmdProcess, "pid"):  # cmdProcess is or was running
                if cmdProcess.poll() is None:
                    # cmdProcess is still running
                    if self.verbose >= 2:
                        result = ".. Killed"
                    if os.name == "nt":
                        cmdProcess.send_signal(signal.CTRL_BREAK_EVENT)
                    else:
                        # pass SIGTERM signal to all child processes in this process group
                        os.killpg(os.getpgid(cmdProcess.pid), signal.SIGTERM)
                elif self.verbose >= 1:
                    # cmdProcess is no longer running; check returncode
                    if cmdProcess.returncode <= 0:
                        result = "** Done"
                    else:
                        result = "-- Error"
            if result:
                updateStatus(priority=2, status=result, save=False)
                cmdProcess = result  # prevent this from duplicate reporting

        signal.signal(
            signal.SIGTERM, terminateCmd
        )  # catch termination signal (unfortunately ignored on Windows)

        # Wait for all previousJobs to complete
        previousJobs.reverse()  # check newest jobs first
        while qFilePath.exists() and any(
            previousJob.is_running() for previousJob in previousJobs
        ):
            sleep(self.interval)

        # Launch the cmd only if this job's qFile still exists
        if qFilePath.exists():
            logFilePath = Path(Formatter().format(self.output, **jobInfo))
            jobInfo["output"] = str(logFilePath)
            updateStatus(priority=3, status="Started")
            env = os.environ.copy()
            env["QDIR_FILE"] = str(qFilePath)  # will be exported to cmd
            with logFilePath.open("w") as logFile:
                opts = {}
                if os.name == "nt":
                    opts["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
                try:
                    cmdProcess = psutil.Popen(
                        cmd,
                        shell=False,
                        start_new_session=True,
                        stdin=subprocess.DEVNULL,
                        stdout=logFile,
                        stderr=subprocess.STDOUT,
                        env=env,
                        **opts,
                    )
                    if self.affinity:
                        if hasattr(cmdProcess, "cpu_affinity"):
                            cmdProcess.cpu_affinity(self.affinity)
                        elif self.verbose >= 1:
                            print(
                                "WARNING: cpu_affinity is not supported",
                                file=sys.stderr,
                            )
                    while qFilePath.exists() and cmdProcess.poll() is None:
                        # cmd is still running
                        sleep(self.interval)
                except OSError as e:
                    print(e, file=logFile)

        terminateCmd()  # Clean up at the end


def humanDuration(seconds: float) -> str:
    for unit, per in (
        ("months", 86400 * 365 / 12),
        ("weeks", 86400 * 7),
        ("days", 86400),
        ("hours", 3600),
        ("minutes", 60),
    ):
        if seconds >= 1.1 * per:
            return f"{seconds / per:.2g} {unit}"
    return f"{seconds:.2g} seconds"
