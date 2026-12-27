"""Your spreadsheet: an Applied tab and a Rejected tab.

The agent only adds rows. It never changes what you typed in a row, so your notes and
outcomes stay as you left them. A file made by an older version gets today's columns,
in today's order, the next time a row is added.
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
        "Date", "Outcome", "Position", "Company", "Salary", "Feedback on CV", "Interviews",
        "Offer", "Job ID",
    ],
    REJECTED: ["Date", "Position", "Company", "Salary", "Job ID"],
}  # fmt: skip
# How far an application got. You pick one; the agent leaves it empty. The list is typed
# into the dropdown itself (Excel allows 255 characters), because Numbers and Google
# Sheets drop a dropdown that reads its choices from another tab.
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
    "Offer: rejected",
    "Offer: declined",
    "Offer: accepted",
    "Withdrawn by you",
    "Closed",
]
# Names an earlier version used, so a value you picked keeps its meaning.
RENAMED = {
    "1st round (HR)": "HR screen: in progress",
    "Tech round(s)": "Tech round(s): in progress",
    "Offer": "Offer: received",
    "Offer: rejected by them": "Offer: rejected",
    "Offer: declined by you": "Offer: declined",
}
OLD_LISTS_TAB = "Lists"
WIDTHS = {
    "Date": 12, "Outcome": 24, "Position": 38, "Company": 24, "Salary": 28, "Feedback on CV": 60,
    "Interviews": 40,
}  # fmt: skip
LINK = Font(color="0563C1", underline="single")


class TrackerBusy(RuntimeError):
    pass


class Tracker:
    def __init__(self, path: Path):
        self.path = path

    def add_applied(self, job: Job, salary: str, feedback: str) -> bool:
        return self._add(APPLIED, job, {"Salary": salary, "Feedback on CV": feedback})

    def add_rejected(self, job: Job, salary: str) -> bool:
        return self._add(REJECTED, job, {"Salary": salary})

    def _add(self, tab: str, job: Job, values: dict[str, str]) -> bool:
        """False when the job is already in the file."""
        # Excel holds the file in memory and would overwrite a row added meanwhile.
        if self.path.with_name(f"~${self.path.name}").exists():
            raise TrackerBusy(f"{self.path.name} is open. Close it and try again.")
        book = self._open()
        if self.upgrade(book):
            self._save(book)
        for sheet in (book[APPLIED], book[REJECTED]):
            column = _header(sheet).index("Job ID") + 1
            if any(sheet.cell(r, column).value == job.id for r in range(2, sheet.max_row + 1)):
                return False
        sheet = book[tab]
        header = _header(sheet)
        position = header.index("Position") + 1
        row = max(
            (c.row for c in sheet[sheet.cell(1, position).column_letter] if c.value), default=1
        )
        row += 1
        values = {"Date": date.today(), "Position": job.title, "Company": job.company, **values}
        values["Job ID"] = job.id
        for name, value in values.items():
            cell = sheet.cell(row, header.index(name) + 1, value)
            if isinstance(value, str):
                cell.data_type = "s"  # a title that starts with "=" must not become a formula
            cell.alignment = Alignment(vertical="top", wrap_text=True)
        sheet.cell(row, header.index("Date") + 1).number_format = "yyyy-mm-dd"
        if job.url.startswith(("https://", "http://")):
            sheet.cell(row, position).hyperlink = job.url
            sheet.cell(row, position).font = LINK
        self._save(book)
        return True

    def _open(self) -> Workbook:
        if self.path.exists():
            return load_workbook(self.path)
        book = Workbook()
        book.remove(book.active)
        for tab, columns in COLUMNS.items():
            _style(book.create_sheet(tab), columns)
        _outcome_dropdown(book[APPLIED])
        return book

    @staticmethod
    def upgrade(book: Workbook) -> bool:
        """Brings an older file up to today's columns. True when something changed."""
        changed = False
        for tab, columns in COLUMNS.items():
            changed |= _reorder(book, tab, columns)
        changed |= _rename_outcomes(book[APPLIED])
        changed |= _outcome_dropdown(book[APPLIED])
        if OLD_LISTS_TAB in book.sheetnames:
            book.remove(book[OLD_LISTS_TAB])
            changed = True
        return changed

    def _save(self, book: Workbook) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        # Write next to the file, then swap, so a crash cannot leave half a workbook.
        temporary = self.path.with_suffix(".tmp.xlsx")
        try:
            book.save(temporary)
            temporary.replace(self.path)
        except PermissionError as err:
            raise TrackerBusy(f"{self.path.name} is open. Close it and try again.") from err


def _header(sheet) -> list:
    return [cell.value for cell in sheet[1]]


def _style(sheet, columns: list[str]) -> None:
    for column, name in enumerate(columns, 1):
        cell = sheet.cell(1, column, name)
        cell.font = Font(bold=True)
        cell.fill = PatternFill("solid", fgColor="DDEBF7")
        sheet.column_dimensions[cell.column_letter].width = WIDTHS.get(name, 18)
        sheet.column_dimensions[cell.column_letter].hidden = name == "Job ID"
    sheet.freeze_panes = "A2"


def _reorder(book: Workbook, tab: str, columns: list[str]) -> bool:
    """Rebuilds a tab whose columns are missing or out of order, keeping every value and link.

    Columns you added yourself stay, after ours.
    """
    old = book[tab]
    header = _header(old)
    extra = [name for name in header if name and name not in columns]
    wanted = columns + extra
    if header == wanted:
        return False
    rows = []
    for r in range(2, old.max_row + 1):
        cells = {name: old.cell(r, c) for c, name in enumerate(header, 1) if name}
        if any(cell.value is not None for cell in cells.values()):
            rows.append(cells)
    new = book.create_sheet(f"{tab} new", book.sheetnames.index(tab))
    _style(new, wanted)
    for r, cells in enumerate(rows, 2):
        for c, name in enumerate(wanted, 1):
            source = cells.get(name)
            if source is None or source.value is None:
                continue
            cell = new.cell(r, c, source.value)
            if isinstance(source.value, str):
                cell.data_type = "s"
            cell.number_format = source.number_format
            cell.alignment = Alignment(vertical="top", wrap_text=True)
            if source.hyperlink:
                cell.hyperlink = source.hyperlink.target
                cell.font = LINK
    book.remove(old)
    new.title = tab
    return True


def _rename_outcomes(sheet) -> bool:
    column = _header(sheet).index("Outcome") + 1
    changed = False
    for r in range(2, sheet.max_row + 1):
        cell = sheet.cell(r, column)
        if cell.value in RENAMED:
            cell.value = RENAMED[cell.value]
            changed = True
    return changed


def _outcome_dropdown(sheet) -> bool:
    """Puts today's choices on the Outcome column. True when it had to change them."""
    letter = sheet.cell(1, _header(sheet).index("Outcome") + 1).column_letter
    formula = '"' + ",".join(OUTCOMES) + '"'
    cells = f"{letter}2:{letter}1000"
    rules = sheet.data_validations.dataValidation
    if [(v.formula1, str(v.sqref)) for v in rules] == [(formula, cells)]:
        return False
    rules.clear()
    choices = DataValidation(
        type="list", formula1=formula, allow_blank=True, showDropDown=False,
        showErrorMessage=True, errorTitle="Outcome", error="Pick one from the list.",
    )  # fmt: skip
    choices.add(cells)
    sheet.add_data_validation(choices)
    return True
