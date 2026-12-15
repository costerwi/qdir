"""Abaqus CAE plugin to interact with qdir Queue

OS environment variables may be used for customization:

    QDIR_GUI_INTERVAL (default 2) whole number of seconds between job list refresh
    QDIR_GUI_HEADINGS (default "time status name") job list headings
"""

from __future__ import print_function, with_statement

__version__ = "1.3.0"
__author__ = "Carl Osterwisch"
__url__ = "https://github.com/costerwi/qdir/"

import json
import os
from subprocess import PIPE, Popen

from abaqusGui import *

if isinstance(u"unicode", str):  # fmt: skip

    def a(unicodeString):
        "Do nothing for Python3, Abaqus >=2024"
        return unicodeString
else:

    def a(unicodeString):
        "Convert unicode to str for Abaqus <2024"
        return unicodeString.encode("ascii", "ignore")


class QDirQueueMonitor(AFXDataDialog):
    (ID_TABLE, ID_REFRESH, ID_HELP, ID_SUBMITALL, ID_LAST) = range(
        AFXDataDialog.ID_LAST, AFXDataDialog.ID_LAST + 5
    )

    def __init__(self, form):
        AFXDataDialog.__init__(
            self,
            form,
            title="QDir Job Queue Monitor",
            opts=DIALOG_NORMAL | DECOR_RESIZE,
        )
        self.qNames = [  # TODO add GUI selection of qName
            sessionQueue.name
            for sessionQueue in session.queues.values()
            if sessionQueue.driver == "qdir"
        ]
        assert len(self.qNames > 0)
        self.appendActionButton("Queue all Jobs", self, self.ID_SUBMITALL)
        FXMAPFUNC(self, SEL_COMMAND, self.ID_SUBMITALL, QDirQueueMonitor.submitAll)
        self.appendActionButton("Help", self, self.ID_HELP)
        FXMAPFUNC(self, SEL_COMMAND, self.ID_HELP, QDirQueueMonitor.getHelp)
        self.appendActionButton(self.DISMISS)
        self.updateTimer = None
        userHeadings = os.environ.get("QDIR_GUI_HEADINGS", "time status name").split()
        self.headings = userHeadings.copy()
        for requiredHeading in ("name", "jobId"):
            if not requiredHeading in self.headings:
                self.headings.insert(0, requiredHeading)
        self.jobData = []  # active jobs

        sp = FXSplitter(self, LAYOUT_FILL_X | LAYOUT_FILL_Y | SPLITTER_VERTICAL)
        self.table = AFXTable(
            p=sp,
            numVisRows=6,
            numVisColumns=1 + len(self.headings),
            numRows=1,
            numColumns=1 + len(self.headings),
            tgt=self,
            sel=self.ID_TABLE,
            opts=AFXTABLE_NORMAL | AFXTABLE_ROW_MODE,
        )
        FXMAPFUNC(self, SEL_SELECTED, self.ID_TABLE, QDirQueueMonitor.onSelected)
        FXMAPFUNC(self, SEL_DELETED, self.ID_TABLE, QDirQueueMonitor.onDelete)
        self.table.setLeadingRows(numRows=1)
        self.table.setLeadingColumns(numColumns=1)
        self.table.setLeadingRowLabels("\t".join([h.title() for h in self.headings]))
        for c, heading in enumerate(self.headings):
            if not heading in userHeadings:
                # hide columns which were not requested by the user
                self.table.setColumnWidth(column=1 + c, width=0)
        try:
            c = self.headings.index("time")
            self.table.setColumnWidthInChars(column=1 + c, numChars=30)
        except ValueError:
            pass  # skip if not found
        self.table.setStretchableColumn(
            len(self.headings)
        )  # Last column expands with dialog
        self.table.setPopupOptions(AFXTable.POPUP_DELETE_ROW)
        self.jobDetails = FXText(p=sp, opts=TEXT_READONLY | LAYOUT_FILL_Y)
        self.jobDetails.setVisRows(5)
        try:
            self.interval = max(1, int(os.environ.get("QDIR_GUI_INTERVAL", "2")))
        except ValueError:
            self.interval = 2
        FXMAPFUNC(self, SEL_TIMEOUT, self.ID_REFRESH, QDirQueueMonitor.updateTable)

    def qstat(self):
        """Collect jobInfo of currently queued jobs"""
        self.jobData = []
        cmd = ["python3", "-m", "qdir.qstat", "--json"]
        env = os.environ.copy()
        python = env.get("QDIR_PYTHON", "python3")
        qstat = [python, "-m", "qdir.qstat", "--json"]
        sessionQueue = session.queues[self.qNames[0]]
        if sessionQueue.directory:
            env["QDIR_QUEUE"] = sessionQueue.directory
        del env["PYTHONPATH"]  # remove Abaqus modified PYTHONPATH
        try:
            process = Popen(cmd, stdout=PIPE, stderr=PIPE, env=env)
            stdout, stderr = process.communicate()
            returncode = process.returncode
        except OSError as e:
            returncode = "OSError"
            stdout = ""
            stderr = str(e)
        if returncode:
            # report error data
            jobInfo = {
                "status": "Error {}".format(returncode),
                "name": " ".join(cmd),
                "stdout": stdout,
                "stderr": stderr,
            }
            self.jobData.append(jobInfo)
        else:
            self.jobData.extend(json.loads(stdout))

    def detailedText(self, jobInfo):
        """Summarize full job status"""
        h = []
        for key, value in jobInfo.items():
            if key in ("create_time", "perf_counter"):
                continue  # skip these fields
            if isinstance(value, list):
                if "history" == key:
                    h.append(key.upper())
                    h.extend(["\t{}".format(v) for v in value])
                else:
                    h.append(
                        "{}\t{}".format(key.upper(), " ".join(str(v) for v in value))
                    )
            else:
                h.append("{}\t{}".format(key.upper(), value))
        return "\n".join(h)

    def updateTable(self, *args):
        """Update manager with list of currently queued jobs"""
        row = self.table.getCurrentRow()
        currentJobId = None
        selectedJobIds = set()
        jobIdIndex = self.headings.index("jobId")
        if row > 0:
            currentJobId = self.table.getItemText(row, column=1 + jobIdIndex)
        for row in range(1, self.table.getNumRows()):
            if self.table.isRowSelected(row):
                selectedJobIds.add(self.table.getItemText(row, column=1 + jobIdIndex))
        self.qstat()
        diff = len(self.jobData) + 1 - self.table.getNumRows()
        if diff < 0:
            self.table.deleteRows(
                startRow=1,
                numRows=-diff,
                notify=FALSE,  # delete from top
            )
        elif diff > 0:
            self.table.insertRows(
                startRow=self.table.getNumRows(),  # add to bottom
                numRows=diff,
                notify=FALSE,
            )
        jobDetails = ""
        for row, jobInfo in enumerate(self.jobData, 1):
            for column, heading in enumerate(self.headings, 1):
                self.table.setItemValue(
                    row=row,
                    column=column,
                    valueText=a(jobInfo.get(heading, "")),
                )
            if jobInfo["jobId"] in selectedJobIds:
                self.table.selectRow(row)
            else:
                self.table.deselectRow(row)
            if jobInfo["jobId"] == currentJobId or (currentJobId is None and row == 1):
                self.table.setCurrentItem(row, 1)  # set current row
                jobDetails = self.detailedText(jobInfo)
        self.jobDetails.setText(a(jobDetails))
        self.updateTimer = getAFXApp().addTimeout(
            1000 * self.interval, self, self.ID_REFRESH
        )

    def onSelected(self, sender, sel, ptr):
        """Show the details for selected job"""
        row = sender.getCurrentRow()
        if row > 0:
            jobInfo = self.jobData[row - 1]
            jobDetails = self.detailedText(jobInfo)
            self.jobDetails.setText(a(jobDetails))

    def onDelete(self, sender, sel, ptr):
        """Dequeue jobs for selected table rows"""
        jobIdIndex = self.headings.index("jobId")
        nameIndex = self.headings.index("name")
        jobList = []
        nameList = []
        for row in range(1, self.table.getNumRows()):
            if self.table.isRowSelected(row):
                jobList.append(self.table.getItemText(row, column=1 + jobIdIndex))
                nameList.append(self.table.getItemText(row, column=1 + nameIndex))
        sendCommand(
            "qdir_submit.dequeueCAEJobs(qName={!r}, jobList={!r}, nameList={!r}".format(
                self.qNames[0], jobList, nameList
            )
        )

    def submitAll(self, sender, sel, ptr):
        """Submit all CAE jobs"""
        sendCommand("qdir_submit.submitCAEJobs(qName={!r})".format(self.qNames[0]))
        return 1

    def getHelp(self, sender, sel, ptr):
        """Open webbrowser to plugin helpUrl"""
        import webbrowser

        webbrowser.open(__url__)
        return 1

    def show(self):
        """Update the job data"""
        AFXDataDialog.show(self)
        self.updateTable()  # update the table and start the updateTimer

    def hide(self):
        """Remove the updateTimer"""
        if self.updateTimer is not None:
            getAFXApp().removeTimeout(self.updateTimer)
            self.updateTimer = None
        AFXDataDialog.hide(self)


class QDirForm(AFXForm):
    def getFirstDialog(self):
        return QDirQueueMonitor(self)


###########################################################################
# Register the plugin
###########################################################################
toolset = getAFXApp().getAFXMainWindow().getPluginToolset()

toolset.registerGuiMenuButton(
    buttonText="&QDir Job Queue Monitor...",
    object=QDirForm(toolset),
    kernelInitString="import qdir_submit # {}".format(__version__),
    author=__author__,
    version=str(__version__),
    helpUrl=__url__,
    description="Check the status of jobs in QDir Queue",
)
