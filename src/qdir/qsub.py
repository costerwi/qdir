#!/bin/env python3
"""Submit a job (command) to the qdir job queue"""

import argparse
import os
import subprocess
import sys

from qdir import Queue, default, parser

dprefix = os.environ.get(
    "QDIR_DPREFIX",
    os.environ.get("PBS_DPREFIX", r"(#|@?(?i:rem ))\s*(QDIR|PBS)\s"),
)  # regular expression prefix used to recognize optional file directives

parser.prog = "qsub"
parser.description = __doc__

default.affinity = os.environ.get("QDIR_AFFINITY", "")
parser.add_argument(
    "--affinity",
    help="Optionally specify the list of cpu cores the cmd is allowed to run on. "
    "This can be used, for example, to increase performance by avoiding efficiency cores. "
    "For example: --affinity 0,1,2,3 if the first 4 cores are high performance. "
    'If the list contains spaces then it must be enclosed by " quotes to prevent errors. '
    "Default is environment variable QDIR_AFFINITY or no specific affinity",
    default=default.affinity,
)
default.name = os.environ.get("QDIR_JOBNAME", "{cmd[0]}")
parser.add_argument(
    "-N",
    "--name",
    help="Name for the job. "
    f"Default is environment variable QDIR_JOBNAME or {default.name}",
    default=default.name,
)
try:
    default.interval = max(0, float(os.environ.get("QDIR_POLL_INTERVAL", "2")))
except ValueError:
    default.interval = 2
parser.add_argument(
    "-c",
    "--interval",
    type=float,
    help="Polling interval in seconds. "
    f"Default is environment variable QDIR_POLL_INTERVAL or {default.interval}",
    default=default.interval,
)
parser.add_argument(
    "-f",
    "--foreground",
    action="store_true",
    help="Prevent qsub from forking to wait in background.",
    default=False,
)
default.output = os.environ.get("QDIR_LOGNAME", "{name}._{jobId}")
parser.add_argument(
    "-o",
    "--output",
    help="File name for combined stdout and stderr. "
    f"Default is environment variable QDIR_LOGNAME or {default.output!r}",
    default=default.output,
)
default.status = os.environ.get(
    "QDIR_STATUS", "{jobId} {name} {status} after {duration}"
)
parser.add_argument(
    "-s",
    "--status",
    help="Specify the format of job status messages output to terminal. "
    f"Default is environment variable QDIR_STATUS or {default.status!r}",
    default=default.status,
)
parser.add_argument(
    "cmd",
    help="The command to enqueue. "
    "This command must be in your PATH or explicitly specified. ",
)
parser.add_argument(
    "args",
    nargs=argparse.REMAINDER,  # capture position arguments and remaining options
    help="Arguments for cmd, if any.",
)


def parseArguments(argv: list[str]):
    """Parse the given list of arguments

    Uses commandline arguments for top priority followed by in-file directives
    and lastly default values.

    In-file directives are the same format as commandline options and should
    occur in comment lines at the beginning of the job script.
    Directive lines and are preceeded by the dprefix regular expression.
    """

    import re
    import shlex

    # Parse commandline arguments to find cmd
    argvNamespace = parser.parse_args(argv)

    # Scan cmd for optional file directives
    directives = []
    dprefixRe = re.compile(dprefix)
    try:
        with open(argvNamespace.cmd) as jobScript:
            for line in jobScript:
                m = dprefixRe.match(line)
                if m:
                    directives.extend(shlex.split(line[m.end() :]))
    except (OSError, UnicodeError):
        pass
    directives.append("cmd")  # a cmd is required for parse_known_args
    _, unknown = parser.parse_known_args(directives)
    directives.pop()  # remove dummy cmd

    # Finally, parse the combined options with priority for argv
    options, _ = parser.parse_known_args(directives + argv)

    # The cmd may only come from argv
    options.cmd = argvNamespace.cmd
    options.args = argvNamespace.args

    # Convert affinity string to list of integers
    options.affinity = [
        int(core)
        for core in options.affinity.translate(
            # cpu numbers may be separated by , ; or space
            str.maketrans(",;", "  ", "[]()")
        ).split()
    ]

    if unknown and options.verbose >= 2:
        print("WARNING: Unknown file directives", *unknown, file=sys.stderr)
    if options.verbose >= 5:
        print("Arguments", argv, file=sys.stderr)
        print("Directives", directives, file=sys.stderr)
        print("options", options, file=sys.stderr)
    return options


def qsub(argv: list[str]):
    """Enqueue a new command"""
    options = parseArguments(argv)
    if options.foreground:
        queue = Queue(**vars(options))
        queue.enqueue([options.cmd] + options.args)
    else:
        # re-run as a background process
        cmd = [sys.executable, "-m", "qdir.qsub", "-f"] + argv
        opts = {}
        if os.name == "nt":
            # Required to prevent terminal ctrl-c from killing background job
            opts["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
        subprocess.Popen(cmd, start_new_session=True, **opts)


def main():
    qsub(sys.argv[1:])


if __name__ == "__main__":
    main()
