"""Designed PDF timetable report.

Each class gets its own page-ready timetable followed by a compact key: slot
cells show unique subject and teacher codes, and the table right below maps
those subject codes to subject names and teacher codes to teacher names.
"""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Sequence

from fpdf import FPDF
from fpdf.enums import TableBordersLayout, TableCellFillMode
from fpdf.fonts import FontFace

from .models import (
    GeneratedResponse,
    TimeTableEntryOutput,
    TimeTableGenerationInput,
    WeekDay,
)

_FONT_DIR = Path(__file__).resolve().parent / "fonts"

# A4 landscape geometry, in millimetres.
_PAGE_W, _PAGE_H = 297.0, 210.0
_MARGIN = 12.0
_CONTENT_W = _PAGE_W - 2 * _MARGIN

# Page chrome heights: the first page carries a full title band, later pages
# a slim running header.
_FIRST_BAND = 24.0
_FIRST_TOP = 28.0
_NEXT_BAND = 10.0
_NEXT_TOP = 14.0
_BOTTOM = 15.0

# Timetable grid geometry, in millimetres.
_DAY_COL = 16.0
_GRID_GAP = 1.0
_HEAD_H = 5.2
_TILE_H = 7.6
_TILE_GAP = 0.6

# Palette: deep navy chrome, teal accent, soft pastel subject tiles with
# matching dark ink so codes stay legible in print.
_NAVY = (22, 50, 79)
_NAVY_SOFT = (44, 74, 107)
_ACCENT = (45, 212, 191)
_INK = (31, 41, 55)
_MUTED = (100, 116, 139)
_FAINT = (148, 163, 184)
_SOFT_WHITE = (203, 213, 225)
_LINE = (226, 232, 240)
_TILE_EMPTY = (241, 245, 249)
_TILE_BREAK = (233, 238, 244)
_ROW_TINT = (248, 250, 252)
_WHITE = (255, 255, 255)
_WARN_BG = (254, 243, 199)
_WARN_FG = (146, 64, 14)

_PALETTE: tuple[tuple[tuple[int, int, int], tuple[int, int, int]], ...] = (
    ((224, 242, 254), (7, 89, 133)),
    ((220, 252, 231), (22, 101, 52)),
    ((254, 249, 195), (133, 77, 14)),
    ((243, 232, 255), (107, 33, 168)),
    ((255, 228, 230), (159, 18, 57)),
    ((255, 237, 213), (154, 52, 18)),
    ((224, 231, 255), (55, 48, 163)),
    ((204, 251, 241), (17, 94, 89)),
    ((252, 231, 243), (157, 23, 77)),
    ((236, 252, 203), (63, 98, 18)),
    ((226, 232, 240), (51, 65, 85)),
    ((254, 226, 226), (153, 27, 27)),
)

_WORD_RE = re.compile(r"[^\W\d_]+", re.UNICODE)


def _base_code(name: str) -> str:
    words = _WORD_RE.findall(name)
    if len(words) >= 2:
        base = "".join(word[0] for word in words)
    elif words:
        base = words[0][:3]
    else:
        base = name.strip()[:3]
    return (base or "SUB").upper()


def _unique_codes(names: Iterable[str]) -> dict[str, str]:
    codes: dict[str, str] = {}
    used: set[str] = set()
    for name in names:
        base = _base_code(name)
        code = base
        suffix = 2
        while code in used:
            code = f"{base}{suffix}"
            suffix += 1
        codes[name] = code
        used.add(code)
    return codes


def subject_codes(subjects: Iterable[str]) -> dict[str, str]:
    """Return a short, unique uppercase code for every subject name.

    Multi-word names become acronyms ("Computer Science" -> CS); single words
    lose their ending ("Mathematics" -> MAT). Collisions get a numeric suffix.
    """
    return _unique_codes(subjects)


def teacher_codes(teachers: Iterable[str]) -> dict[str, str]:
    """Return a short, unique uppercase code for every teacher name."""
    return _unique_codes(teachers)


def entry_label(entry: TimeTableEntryOutput, codes: dict[str, str]) -> str:
    """Return the subject code for an assignment entry."""
    return codes.get(entry.subject_name, _base_code(entry.subject_name))


def slot_labels(
    entries: Sequence[TimeTableEntryOutput],
    codes: dict[str, str],
    teacher_codes_map: dict[str, str],
) -> list[str]:
    """Return unique ``SUBJECT·TEACHER`` labels for one timetable slot."""
    return list(
        dict.fromkeys(
            f"{entry_label(entry, codes)}·"
            f"{teacher_codes_map.get(entry.teacher_name, _base_code(entry.teacher_name))}"
            for entry in entries
        )
    )


@dataclass(frozen=True)
class GridRun:
    """A span of adjacent slots that display the same set of assignments."""

    start_slot: int
    span: int
    entries: tuple[TimeTableEntryOutput, ...]


def day_grid_runs(
    entries: Sequence[TimeTableEntryOutput],
    day: WeekDay,
    slots: int,
    codes: dict[str, str],
) -> list[GridRun]:
    """Group a day's entries into labelled spans for grid drawing.

    The solver emits one entry per occupied slot, with ``period_length`` on
    each, so a multi-period block is recognised by the same assignment ids
    appearing in adjacent slots; co-scheduled batches share a slot.
    """
    per_slot: dict[int, list[TimeTableEntryOutput]] = defaultdict(list)
    for entry in entries:
        if entry.day == day and 1 <= entry.slot <= slots:
            per_slot[entry.slot].append(entry)

    runs: list[GridRun] = []
    previous: tuple = ()
    for slot in range(1, slots + 1):
        here = per_slot.get(slot, [])
        current = tuple(sorted(entry.assignment_id for entry in here)) if here else ()
        block_length = min((max(1, entry.period_length) for entry in here), default=1)
        if (
            here
            and current == previous
            and runs[-1].span < block_length
        ):
            runs[-1] = GridRun(runs[-1].start_slot, runs[-1].span + 1, runs[-1].entries)
        elif here:
            ordered = tuple(
                sorted(
                    here,
                    key=lambda e: (entry_label(e, codes), e.teacher_name, e.room_name),
                )
            )
            runs.append(GridRun(slot, 1, ordered))
        previous = current
    return runs


def _class_detail_rows(
    entries: Sequence[TimeTableEntryOutput],
    codes: dict[str, str],
    teacher_codes_map: dict[str, str],
) -> list[tuple[str, str, str, str]]:
    """Map each code used in a class timetable to its subject and teacher."""
    keys = {(entry.subject_name, entry.tag, entry.teacher_name) for entry in entries}
    rows = [
        (
            codes.get(subject, _base_code(subject)),
            subject + (f" · {tag}" if tag else ""),
            teacher_codes_map.get(teacher, _base_code(teacher)),
            teacher,
        )
        for subject, tag, teacher in keys
    ]
    rows.sort(key=lambda row: (row[0], row[1], row[2], row[3]))
    return rows


class _ReportPDF(FPDF):
    def __init__(self, data: TimeTableGenerationInput, response: GeneratedResponse):
        super().__init__(orientation="L", unit="mm", format="A4")
        self.data = data
        self.response = response
        self.codes = subject_codes(self._subject_names())
        self.teacher_codes = teacher_codes(self._teacher_names())
        self.styles = {
            code: _PALETTE[index % len(_PALETTE)]
            for index, code in enumerate(self.codes.values())
        }
        self.breaks = set(data.project.break_slots)
        self.day_names = self._days()
        self.slots = self._slot_count()
        self.class_names = sorted(
            {entry.class_name for entry in response.entries}, key=str.casefold
        )

        self.set_margins(_MARGIN, _FIRST_TOP, _MARGIN)
        self.set_auto_page_break(True, margin=_BOTTOM)
        self.add_font("Roboto", fname=str(_FONT_DIR / "Roboto-Regular.ttf"))
        self.add_font(
            "Roboto", style="B", fname=str(_FONT_DIR / "Roboto-Bold.ttf")
        )
        self.alias_nb_pages()
        self.set_title(f"{data.project.name} — Timetable")
        self.set_author("MakeTable")
        self.set_creator("MakeTable timetable generation")

    # -- content helpers -------------------------------------------------

    def _subject_names(self) -> list[str]:
        names = [subject.name for subject in self.data.subjects]
        known = set(names)
        extras = sorted(
            {
                entry.subject_name
                for entry in self.response.entries
                if entry.subject_name not in known
            },
            key=str.casefold,
        )
        return names + extras

    def _teacher_names(self) -> list[str]:
        names = [teacher.name for teacher in self.data.teachers]
        known = set(names)
        extras = sorted(
            {
                entry.teacher_name
                for entry in self.response.entries
                if entry.teacher_name not in known
            },
            key=str.casefold,
        )
        return names + extras

    def _days(self) -> list[WeekDay]:
        days = list(self.data.project.days)
        known = set(days)
        for entry in self.response.entries:
            if entry.day not in known:
                days.append(entry.day)
                known.add(entry.day)
        order = list(WeekDay)
        extras = [day for day in days if day not in self.data.project.days]
        extras.sort(key=order.index)
        return [day for day in self.data.project.days] + extras

    def _slot_count(self) -> int:
        highest = max(
            [self.data.project.slots, *self.breaks],
            default=self.data.project.slots,
        )
        # The solver already emits an entry for each occupied slot of a block.
        for entry in self.response.entries:
            highest = max(highest, entry.slot)
        return max(1, highest)

    def _style_for(self, subject_name: str) -> tuple[tuple[int, int, int], tuple[int, int, int]]:
        code = self.codes.get(subject_name, _base_code(subject_name))
        return self.styles.get(code, _PALETTE[0])

    def _fit_size(
        self, style: str, text: str, max_width: float, start: float, minimum: float
    ) -> float:
        size = start
        while size > minimum:
            self.set_font("Roboto", style, size)
            if self.get_string_width(text) <= max_width:
                break
            size -= 0.5
        return size

    def _ensure_space(self, height: float) -> None:
        max_height = _PAGE_H - _BOTTOM - self.t_margin
        if height <= max_height and self.y + height > _PAGE_H - _BOTTOM:
            self.add_page()

    # -- page chrome -----------------------------------------------------

    def header(self) -> None:  # noqa: D401 - fpdf hook
        first = self.page_no() == 1
        self.set_top_margin(_FIRST_TOP if first else _NEXT_TOP)
        band = _FIRST_BAND if first else _NEXT_BAND
        self.set_fill_color(*_NAVY)
        self.rect(0, 0, self.w, band, style="F")
        self.set_fill_color(*_ACCENT)
        self.rect(0, band, self.w, 1.0, style="F")

        name = self.data.project.name
        if first:
            self.set_text_color(147, 197, 253)
            self.set_font("Roboto", "B", 8)
            self.set_xy(_MARGIN, 8.5)
            self.cell(_CONTENT_W, 4, "TIMETABLE REPORT", align="R")

            size = self._fit_size("B", name, _CONTENT_W - 80, 21, 12)
            self.set_font("Roboto", "B", size)
            self.set_text_color(*_WHITE)
            self.set_xy(_MARGIN, 7.0)
            self.cell(_CONTENT_W, 9, name)

            self.set_font("Roboto", "", 9.5)
            self.set_text_color(*_SOFT_WHITE)
            self.set_xy(_MARGIN, 16.0)
            self.cell(_CONTENT_W, 5, self._subtitle())
        else:
            self.set_text_color(*_WHITE)
            self.set_font("Roboto", "B", 9.5)
            self.set_xy(_MARGIN, 3.0)
            self.cell(190, 5, name)
            self.set_font("Roboto", "", 8.5)
            self.set_text_color(*_SOFT_WHITE)
            self.set_xy(_MARGIN, 3.0)
            self.cell(_CONTENT_W, 5, "Class timetables & code keys", align="R")
        self.set_y(self.t_margin)

    def footer(self) -> None:  # noqa: D401 - fpdf hook
        self.set_draw_color(*_LINE)
        self.set_line_width(0.2)
        self.line(_MARGIN, self.h - 10.5, self.w - _MARGIN, self.h - 10.5)
        self.set_font("Roboto", "", 7.5)
        self.set_text_color(*_FAINT)
        self.set_xy(_MARGIN, self.h - 9.0)
        self.cell(0, 4, f"{self.data.project.name} · Timetable report")
        self.set_xy(_MARGIN, self.h - 9.0)
        self.cell(_CONTENT_W, 4, f"Page {self.page_no()} of {{nb}}", align="R")

    def _subtitle(self) -> str:
        parts = [
            f"{len(self.data.project.days)} days × {self.slots} periods/day",
            f"{len(self.class_names)} classes",
            f"{len({e.teacher_name for e in self.response.entries})} teachers",
            f"{len(self.codes)} subjects",
        ]
        if self.breaks:
            breaks = ", ".join(str(slot) for slot in sorted(self.breaks))
            parts.append(f"break period{'s' if len(self.breaks) > 1 else ''} {breaks}")
        return "  ·  ".join(parts)

    # -- drawing primitives ---------------------------------------------

    def _tile(
        self,
        x: float,
        y: float,
        w: float,
        h: float,
        fill: tuple[int, int, int],
        *,
        text: str = "",
        text_color: tuple[int, int, int] = _INK,
        style: str = "",
        size: float = 8.0,
    ) -> None:
        self.set_fill_color(*fill)
        self.rect(x, y, w, h, style="F", round_corners=True, corner_radius=1.1)
        if text:
            self.set_text_color(*text_color)
            self.set_font("Roboto", style, size)
            self.set_xy(x, y)
            self.cell(w, h, text, align="C")

    def _section_title(self, title: str, note: str = "") -> None:
        y = self.y
        self.set_fill_color(*_ACCENT)
        self.rect(_MARGIN, y + 0.7, 2.2, 5.4, style="F", round_corners=True, corner_radius=1.0)
        self.set_text_color(*_NAVY)
        self.set_font("Roboto", "B", 12.5)
        self.set_xy(_MARGIN + 5, y)
        self.cell(160, 7, title)
        if note:
            self.set_font("Roboto", "", 8.0)
            self.set_text_color(*_MUTED)
            self.set_xy(_MARGIN, y)
            self.cell(_CONTENT_W, 7, note, align="R")
        self.set_y(y + 8.0)

    # -- sections --------------------------------------------------------

    def cover_intro(self) -> None:
        if not self.class_names:
            self.set_font("Roboto", "", 11)
            self.set_text_color(*_MUTED)
            self.set_xy(_MARGIN, 40)
            self.cell(_CONTENT_W, 10, "No timetable entries to report.", align="C")
            return
        for index, class_name in enumerate(self.class_names):
            if index:
                self.add_page()
            self._class_block(class_name)
        self._violation_note()

    def _class_block(self, class_name: str) -> None:
        entries = [e for e in self.response.entries if e.class_name == class_name]
        # Concurrent batches share a period on the class timetable.
        periods = len({(entry.day, entry.slot) for entry in entries})
        room_name = self._home_room(class_name)
        meta = f"{room_name}  ·  {periods} periods/week" if room_name else f"{periods} periods/week"

        days = self.day_names
        detail_rows = _class_detail_rows(entries, self.codes, self.teacher_codes)
        grid_h = 8.0 + _HEAD_H + _TILE_GAP + len(days) * (_TILE_H + _TILE_GAP) + 4.5
        legend_h = 6.0 + (len(detail_rows) + 1) * 6.4 + 4.0 if detail_rows else 0.0
        self._ensure_space(grid_h + legend_h)

        self._section_title(class_name, meta)
        y = self.y

        slots = self.slots
        col_w = min(30.0, (_CONTENT_W - _DAY_COL - 1.5) / slots - _GRID_GAP)
        grid_w = _DAY_COL + 1.5 + slots * (col_w + _GRID_GAP) - _GRID_GAP
        x0 = _MARGIN + max(0.0, (_CONTENT_W - grid_w) / 2)

        def slot_x(slot: int) -> float:
            return x0 + _DAY_COL + 1.5 + (slot - 1) * (col_w + _GRID_GAP)

        # Header row
        self._tile(x0, y, _DAY_COL, _HEAD_H, _NAVY, text="Day", text_color=_WHITE, style="B", size=7.2)
        for slot in range(1, slots + 1):
            if slot in self.breaks:
                self._tile(
                    slot_x(slot), y, col_w, _HEAD_H, _NAVY_SOFT,
                    text="Break", text_color=_SOFT_WHITE, style="", size=5.8,
                )
            else:
                self._tile(
                    slot_x(slot), y, col_w, _HEAD_H, _NAVY,
                    text=str(slot), text_color=_WHITE, style="B", size=7.2,
                )
        y += _HEAD_H + _TILE_GAP

        for day in days:
            self.set_text_color(*_INK)
            self.set_font("Roboto", "B", 8.2)
            self.set_xy(x0 + 1.0, y)
            self.cell(_DAY_COL - 1.0, _TILE_H, day.value, align="L")

            runs_by_start = {
                run.start_slot: run
                for run in day_grid_runs(entries, day, slots, self.codes)
            }
            slot = 1
            while slot <= slots:
                x = slot_x(slot)
                if slot in self.breaks:
                    self._tile(x, y, col_w, _TILE_H, _TILE_BREAK)
                    slot += 1
                    continue
                run = runs_by_start.get(slot)
                if run is not None:
                    span = run.span
                    width = span * col_w + (span - 1) * _GRID_GAP
                    self._entry_tile(x, y, width, run.entries)
                    slot += span
                else:
                    self._tile(x, y, col_w, _TILE_H, _TILE_EMPTY)
                    slot += 1
            y += _TILE_H + _TILE_GAP

        self.set_y(y + 3.5)

        if detail_rows:
            self._legend_heading()
            self._draw_table(
                ("Subject Code", "Subject", "Teacher Code", "Teacher"),
                detail_rows,
                (34, 108, 36, 95),
                ("CENTER", "LEFT", "CENTER", "LEFT"),
            )
        else:
            self.set_y(y + 7.0)

    def _legend_heading(self) -> None:
        y = self.y
        self.set_text_color(*_NAVY)
        self.set_font("Roboto", "B", 9.5)
        self.set_xy(_MARGIN, y)
        self.cell(90, 5.0, "Subject & Teacher Codes")
        self.set_font("Roboto", "", 7.8)
        self.set_text_color(*_MUTED)
        self.set_xy(_MARGIN, y)
        self.cell(_CONTENT_W, 5.0, "Slot labels show Subject Code · Teacher Code", align="R")
        self.set_y(y + 6.0)

    def _entry_tile(
        self, x: float, y: float, w: float, entries: Sequence[TimeTableEntryOutput]
    ) -> None:
        bg, fg = self._style_for(entries[0].subject_name)
        self.set_fill_color(*bg)
        self.rect(x, y, w, _TILE_H, style="F", round_corners=True, corner_radius=1.1)

        labels = slot_labels(entries, self.codes, self.teacher_codes)
        width = max(3.0, w - 1.6)
        base = 8.0 if len(labels) == 1 else 6.6 if len(labels) == 2 else 5.6
        size = min(self._fit_size("B", label, width, base, 4.5) for label in labels)
        line_h = size * 0.352778 * 1.22
        total_h = line_h * len(labels)
        text_y = y + max(0.4, (_TILE_H - total_h) / 2)

        self.set_text_color(*fg)
        self.set_font("Roboto", "B", size)
        for index, label in enumerate(labels):
            self.set_xy(x, text_y + index * line_h)
            self.cell(w, line_h, label, align="C")

    def _home_room(self, class_name: str) -> str:
        rooms = {room.id: room.name for room in self.data.rooms}
        for class_ in self.data.classes:
            if class_.name == class_name:
                return rooms.get(class_.room_id, "")
        return ""

    def _violation_note(self) -> None:
        if not self.response.violations:
            return
        count = len(self.response.violations)
        self._ensure_space(13)
        y = self.y + 1
        self.set_fill_color(*_WARN_BG)
        self.rect(_MARGIN, y, _CONTENT_W, 10, style="F", round_corners=True, corner_radius=1.5)
        self.set_text_color(*_WARN_FG)
        self.set_font("Roboto", "B", 8.2)
        self.set_xy(_MARGIN + 4, y)
        self.cell(
            _CONTENT_W - 8,
            10,
            f"Note: this timetable has {count} reported constraint "
            f"violation{'s' if count != 1 else ''}. See the solver report for details.",
        )
        self.set_y(y + 13)

    def _draw_table(
        self,
        headers: Sequence[str],
        rows: Sequence[Sequence[str]],
        widths: Sequence[float],
        aligns: Sequence[str],
    ) -> None:
        self.set_draw_color(*_LINE)
        self.set_line_width(0.2)
        self.set_text_color(*_INK)
        self.set_fill_color(*_WHITE)
        self.set_font("Roboto", "", 8.0)
        headings = FontFace(
            family="Roboto", emphasis="BOLD", size_pt=8.0, color=_WHITE, fill_color=_NAVY
        )
        with self.table(
            col_widths=widths,
            text_align=aligns,
            line_height=4.1,
            padding=1.15,
            first_row_as_headings=True,
            headings_style=headings,
            cell_fill_color=_ROW_TINT,
            cell_fill_mode=TableCellFillMode.EVEN_ROWS,
            borders_layout=TableBordersLayout.HORIZONTAL_LINES,
            width=_CONTENT_W,
        ) as table:
            for values in (headers, *rows):
                row = table.row()
                for value in values:
                    row.cell(str(value))
        self.ln(4.0)


def build_pdf(
    data: TimeTableGenerationInput, response: GeneratedResponse
) -> bytes:
    """Render a designed PDF report and return its bytes."""
    pdf = _ReportPDF(data, response)
    pdf.add_page()
    pdf.cover_intro()
    return bytes(pdf.output())
