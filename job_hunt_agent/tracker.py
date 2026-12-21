"""Your spreadsheet: an Applied tab and a Rejected tab.

The agent only adds rows. It never changes a row that exists, so anything you type
stays as you left it.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill

from .models import Job

APPLIED = "Applied"
REJECTED = "Rejected"
COLUMNS = {
    APPLIED: [
        "Date", "Position", "Company", "Salary", "Feedback on CV", "Interviews", "Offer", "Job ID",
    ],
    REJECTED: ["Date", "Position", "Company", "Salary", "Job ID"],
}  # fmt: skip
WIDTHS = {"Date": 12, "Position": 38, "Company": 24, "Salary": 28, "Feedback on CV": 60}


class TrackerBusy(RuntimeError):
    pass


class Tracker:
    def __init__(self, path: Path):
        self.path = path

    def add_applied(self, job: Job, salary: str, feedback: str) -> bool:
        return self._add(APPLIED, job, [salary, feedback, "", ""])

    def add_rejected(self, job: Job, salary: str) -> bool:
        return self._add(REJECTED, job, [salary])

    def _add(self, tab: str, job: Job, values: list[str]) -> bool:
        """False when the job is already in the file."""
        # Excel holds the file in memory and would overwrite a row added meanwhile.
        if self.path.with_name(f"~${self.path.name}").exists():
            raise TrackerBusy(f"{self.path.name} is open. Close it and try again.")
        book = self._open()
        for sheet in (book[APPLIED], book[REJECTED]):
            header = [cell.value for cell in sheet[1]]
            if "Job ID" in header:
                column = header.index("Job ID") + 1
                if any(sheet.cell(r, column).value == job.id for r in range(2, sheet.max_row + 1)):
                    return False
        sheet = book[tab]
        row = max((c.row for c in sheet["B"] if c.value), default=1) + 1
        for column, value in enumerate([date.today(), job.title, job.company, *values, job.id], 1):
            cell = sheet.cell(row, column, value)
            if isinstance(value, str):
                cell.data_type = "s"  # a title that starts with "=" must not become a formula
            cell.alignment = Alignment(vertical="top", wrap_text=True)
        sheet.cell(row, 1).number_format = "yyyy-mm-dd"
        if job.url.startswith(("https://", "http://")):
            sheet.cell(row, 2).hyperlink = job.url
            sheet.cell(row, 2).font = Font(color="0563C1", underline="single")
        self._save(book)
        return True

    def _open(self) -> Workbook:
        if self.path.exists():
            return load_workbook(self.path)
        book = Workbook()
        book.remove(book.active)
        for tab, columns in COLUMNS.items():
            sheet = book.create_sheet(tab)
            sheet.append(columns)
            sheet.freeze_panes = "A2"
            for cell in sheet[1]:
                cell.font = Font(bold=True)
                cell.fill = PatternFill("solid", fgColor="DDEBF7")
                sheet.column_dimensions[cell.column_letter].width = WIDTHS.get(cell.value, 18)
                sheet.column_dimensions[cell.column_letter].hidden = cell.value == "Job ID"
        return book

    def _save(self, book: Workbook) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        # Write next to the file, then swap, so a crash cannot leave half a workbook.
        temporary = self.path.with_suffix(".tmp.xlsx")
        try:
            book.save(temporary)
            temporary.replace(self.path)
        except PermissionError as err:
            raise TrackerBusy(f"{self.path.name} is open. Close it and try again.") from err
