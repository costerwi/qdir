import json
import subprocess
from pathlib import Path
from time import sleep

dummy = Path(__file__).parent / "dummy.py"


def test_foreground():
    """Verify job does not fork to background"""
    subprocess.run(
        ["qsub", "--foreground", dummy],
        check=True,
    )
    out = subprocess.run(
        ["qstat", "--json"], capture_output=True, text=True, check=True
    )
    jobs = json.loads(out.stdout)
    assert len(jobs) == 0  # Should have finished already


def test_directive_parse():
    """Verify name can be set by job script directive"""
    subprocess.run(
        ["qsub", dummy],
        check=True,
    )
    out = subprocess.run(
        ["qstat", "--json"], capture_output=True, text=True, check=True
    )
    jobs = json.loads(out.stdout)
    assert jobs[-1]["name"] == "directive"
    sleep(1.1)
    subprocess.run(["qdel", "directive"], check=True)


def test_arg_parse():
    """Force the job name to a specific string using argument"""
    subprocess.run(
        ["qsub", "--name", "argName", dummy],
        check=True,
    )
    out = subprocess.run(
        ["qstat", "--json"], capture_output=True, text=True, check=True
    )
    jobs = json.loads(out.stdout)
    assert jobs[-1]["name"] == "argName"
    sleep(1.1)
    subprocess.run(["qdel", "argName"], check=True)


def test_name_format():
    """Use a formatted job name referring to the last argument of cmd"""
    subprocess.run(
        ["qsub", "--name", "{cmd[-1]}", dummy, "lastArg"],
        check=True,
    )
    out = subprocess.run(
        ["qstat", "--json"], capture_output=True, text=True, check=True
    )
    jobs = json.loads(out.stdout)
    assert jobs[-1]["name"] == "lastArg"
    sleep(1.1)
    subprocess.run(["qdel", "lastArg"], check=True)


def test_remainder():
    """Verify that qsub does not parse args intended for its cmd"""
    subprocess.run(
        ["qsub", "-N", "skip", dummy, "--skip"],
        check=True,
    )
    out = subprocess.run(
        ["qstat", "--json"], capture_output=True, text=True, check=True
    )
    jobs = json.loads(out.stdout)
    assert jobs[-1]["name"] == "skip"
    sleep(1.1)
    subprocess.run(["qdel", "skip"], check=True)


def test_queue():
    """Exercise the queue with three jobs"""
    subprocess.run(["qsub", "-N", "one", dummy], check=True)
    subprocess.run(["qsub", "-N", "two", dummy], check=True)
    subprocess.run(["qsub", "-N", "three", dummy], check=True)
    out = subprocess.run(
        ["qstat", "--json"], capture_output=True, text=True, check=True
    )
    jobs = json.loads(out.stdout)
    assert len(jobs) == 3, "Three jobs should be queued"
    job = jobs[0]
    assert job["name"] == "one", "First job should be at top of queue"
    assert "Started" in job["status"], "First job should have started"
    job = jobs[1]
    assert job["name"] == "two", "Second job should be second in queue"
    assert "Queued" in job["status"], "Second job should have queued status"
    job = jobs[2]
    assert job["name"] == "three", "Third job should be third in queue"
    assert "Queued" in job["status"], "Third job should have queued status"
    subprocess.run(["qdel", "two"], check=True)  # dequeue job "two"
    out = subprocess.run(
        ["qstat", "--json"], capture_output=True, text=True, check=True
    )
    jobs = json.loads(out.stdout)
    assert len(jobs) == 2
    sleep(3.0)  # wait long enough for "one" to complete and "three" to begin
    with open("one.out") as outfile:
        lines = outfile.readlines()
        assert 2 == len(lines)
        assert "Ending" in lines[1]
    out = subprocess.run(
        ["qstat", "--json"], capture_output=True, text=True, check=True
    )
    jobs = json.loads(out.stdout)
    assert len(jobs) == 1, "First job should have finished"
    job = jobs[0]
    assert job["name"] == "three", "Third job should be at top of queue"
    assert "Started" in job["status"], "Third job should have started"
    subprocess.run(["qdel", "three"], check=True)  # terminate job "three"
    out = subprocess.run(
        ["qstat", "--json"], capture_output=True, text=True, check=True
    )
    jobs = json.loads(out.stdout)
    assert len(jobs) == 0, "Unsuccessful job termination"
