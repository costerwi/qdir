#!/bin/env python3
"""Dequeue (remove) specified jobs from the qdir job queue"""

import sys

from qdir import Queue, parser

parser.prog = "qdel"
parser.description = __doc__
parser.add_argument(
    "job", nargs="+", help="The list of job Ids or job names to dequeue."
)


def dequeueJobs(queue, jobList: list[str]):
    """Remove a list of jobIds or job names from the queue."""
    queuedJobs = queue.getQueuedJobs()
    if not queuedJobs and queue.verbose >= 2:
        print("No jobs queued", file=sys.stderr)
    for job in jobList:
        matched = 0
        for queuedJob in queuedJobs:
            if job == queuedJob.jobInfo.get("jobId") or job == queuedJob.jobInfo.get(
                "name"
            ):
                # Matched either jobId or job name
                matched += 1
                if queue.verbose >= 3:
                    print("Dequeing", queue.info.format(**queuedJob.jobInfo))
                queuedJob.dequeue()
                break
        else:
            if queue.verbose >= 1:
                print(job, "is not queued", file=sys.stderr)


def qdel(argv):
    """Dequeue the specified jobId numbers or job names"""
    options = parser.parse_args(argv[1:])
    queue = Queue(**vars(options))
    dequeueJobs(queue, options.job)


def main():
    qdel(sys.argv)


if __name__ == "__main__":
    main()
