"""Test methods for the qdir job queue

Execute with:
    python pytest
"""

import json
import os
import subprocess
from pathlib import Path
from time import sleep

import pytest

dummy = Path(__file__).parent / "dummy.py"


@pytest.fixture(autouse=True)
def change_to_tmp_path(tmp_path, monkeypatch):
    # chdir so output files are collected in tmp_path
    monkeypatch.chdir(tmp_path)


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


def test_affinity():
    """Verify affinity can be set by environment variable"""
    env = os.environ.copy()
    env["QDIR_AFFINITY"] = "0,1"
    subprocess.run(
        ["qsub", dummy],
        check=True,
    )
    subprocess.run(
        ["qsub", dummy],
        check=True,
        env=env,
    )
    out = subprocess.run(
        ["qstat", "--json"], capture_output=True, text=True, check=True
    )
    jobs = json.loads(out.stdout)
    assert len(jobs) == 2
    assert jobs[1]["affinity"] == [0, 1]
    subprocess.run(["qdel", "directive"], check=True)
    out = subprocess.run(
        ["qstat", "--json"], capture_output=True, text=True, check=True
    )
    jobs = json.loads(out.stdout)
    assert len(jobs) == 1, "qdel should only delete the first match"
    subprocess.run(["qdel", "directive"], check=True)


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
    assert job["name"] == "one", "Job one should be at top of queue"
    assert "Started" in job["status"], "Job one should have started"
    assert job["position"] == 1
    job = jobs[1]
    assert job["name"] == "two", "Job two should be second in queue"
    assert "Queued" in job["status"], "Job two should have queued status"
    assert job["position"] == 2
    job = jobs[2]
    assert job["name"] == "three", "Job three should be third in queue"
    assert "Queued" in job["status"], "Job three should have queued status"
    assert job["position"] == 3
    subprocess.run(["qdel", "two"], check=True)  # dequeue job "two"
    out = subprocess.run(
        ["qstat", "--json"], capture_output=True, text=True, check=True
    )
    jobs = json.loads(out.stdout)
    assert len(jobs) == 2
    sleep(3.0)  # wait long enough for "one" to complete and "three" to begin
    with open("one.out") as outfile:
        lines = outfile.readlines()
        assert "Ending" in lines[-1]
    out = subprocess.run(
        ["qstat", "--json"], capture_output=True, text=True, check=True
    )
    jobs = json.loads(out.stdout)
    assert len(jobs) == 1, "Job one should have finished"
    job = jobs[0]
    assert job["name"] == "three", "Job three should be at top of queue"
    assert "Started" in job["status"], "Third job should have started"
    assert job["position"] == 1, "Running Job position should be 1"
    subprocess.run(["qdel", "three"], check=True)  # terminate job "three"
    out = subprocess.run(
        ["qstat", "--json"], capture_output=True, text=True, check=True
    )
    jobs = json.loads(out.stdout)
    assert len(jobs) == 0, "Unsuccessful job termination"
