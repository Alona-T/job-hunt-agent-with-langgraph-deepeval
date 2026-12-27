"""Your spreadsheet: an Applied tab and a Rejected tab.

The agent only adds rows. It never changes a row that exists, so anything you type
stays as you left it.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation

from .models import Job

APPLIED = "Applied"
REJECTED = "Rejected"
COLUMNS = {
    APPLIED: [
        "Date", "Position", "Company", "Salary", "Feedback on CV", "Interviews", "Offer", "Outcome",
        "Job ID",
    ],
    REJECTED: ["Date", "Position", "Company", "Salary", "Job ID"],
}  # fmt: skip
LISTS = "Lists"
# How far an application got. You pick one in Excel; the agent leaves it empty.
OUTCOMES = [
    "No response",
    "CV rejected",
    "HR screen: in progress",
    "HR screen: rejected",
    "Tech round(s): in progress",
    "Tech round(s): rejected",
    "Final round: in progress",
    "Final round: rejected",
    "Offer: received",
    "Offer: rejected by them",
    "Offer: declined by you",
    "Offer: accepted",
    "Withdrawn by you",
    "Closed",
]
WIDTHS = {"Date": 12, "Position": 38, "Company": 24, "Salary": 28, "Feedback on CV": 60}


class TrackerBusy(RuntimeError):
    pass


class Tracker:
    def __init__(self, path: Path):
        self.path = path

    def add_applied(self, job: Job, salary: str, feedback: str) -> bool:
        return self._add(APPLIED, job, [salary, feedback, "", "", ""])

    def add_rejected(self, job: Job, salary: str) -> bool:
        return self._add(REJECTED, job, [salary])

    def _add(self, tab: str, job: Job, values: list[str]) -> bool:
        """False when the job is already in the file."""
        # Excel holds the file in memory and would overwrite a row added meanwhile.
        if self.path.with_name(f"~${self.path.name}").exists():
            raise TrackerBusy(f"{self.path.name} is open. Close it and try again.")
        book = self._open()
        if _add_outcome_column(book[APPLIED]) | _outcome_dropdown(book[APPLIED]):
            self._save(book)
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
        _outcome_dropdown(book[APPLIED])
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


def _outcome_dropdown(sheet) -> bool:
    """Puts today's choices on the Outcome column. True when it had to change them."""
    header = [cell.value for cell in sheet[1]]
    if "Outcome" not in header:
        return False
    letter = sheet.cell(1, header.index("Outcome") + 1).column_letter
    # Excel allows 255 characters in a typed list, so the choices live on a hidden tab.
    book = sheet.parent
    lists = book[LISTS] if LISTS in book.sheetnames else book.create_sheet(LISTS)
    lists.sheet_state = "hidden"
    changed = [lists.cell(i, 1).value for i in range(1, lists.max_row + 1)] != OUTCOMES
    if changed:
        lists.delete_cols(1)
        for i, outcome in enumerate(OUTCOMES, 1):
            lists.cell(i, 1, outcome)
    formula = f"{LISTS}!$A$1:$A${len(OUTCOMES)}"
    on_column = [v for v in sheet.data_validations.dataValidation if f"{letter}2" in str(v.sqref)]
    if [v.formula1 for v in on_column] == [formula]:
        return changed
    for old in on_column:
        sheet.data_validations.dataValidation.remove(old)
    choices = DataValidation(type="list", formula1=formula, allow_blank=True)
    choices.add(f"{letter}2:{letter}1000")
    sheet.add_data_validation(choices)
    return True


def _add_outcome_column(sheet) -> bool:
    """A tracker made before the Outcome column gets one, just before Job ID."""
    header = [cell.value for cell in sheet[1]]
    if "Outcome" in header or "Job ID" not in header:
        return False
    column = header.index("Job ID") + 1
    sheet.insert_cols(column)
    title = sheet.cell(1, column, "Outcome")
    title.font = Font(bold=True)
    title.fill = PatternFill("solid", fgColor="DDEBF7")
    letter = title.column_letter
    sheet.column_dimensions[letter].width = 18
    sheet.column_dimensions[letter].hidden = False
    job_id = sheet.cell(1, column + 1).column_letter
    sheet.column_dimensions[job_id].hidden = True
    return True
