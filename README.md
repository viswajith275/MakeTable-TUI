# MakeTable

  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-blue.svg" alt="License: MIT"></a>
  <img src="https://img.shields.io/github/downloads/viswajith275/MakeTable-TUI/total" alt="Downloads">
  <img src="https://img.shields.io/badge/python-3.13%2B-blue" alt="Python 3.13+">
  <img src="https://img.shields.io/badge/contributions-welcome-brightgreen" alt="Contributions welcome">

  <strong>A terminal-native timetable studio, powered by a real constraint solver.</strong>

---

## Install

```bash
# Linux & macOS
curl -fsSL https://raw.githubusercontent.com/viswajith275/MakeTable-TUI/main/scripts/install.sh | bash
```

```powershell
# Windows (PowerShell)
irm https://raw.githubusercontent.com/viswajith275/MakeTable-TUI/main/scripts/install.ps1 | iex
```

Either installer drops a global `timetable` command on your `PATH`. Then run:

```bash
timetable
```

The TUI opens. Everything below — the tour, the CLI, the Python API, the examples — starts there. Uninstall links live at the bottom.

---

## The problem

School and department timetabling is NP-hard dressed in clerical clothing. A few hundred periods, a dozen rooms, thirty teachers with their own limits, lab blocks that must stay contiguous, lectures that merge two sections, one teacher who can't work Wednesday afternoons. Change one cell and the whole grid collapses.

The tools available are mostly bad fits. Enterprise timetabling software costs a budget line, needs an administrator, and exports to a format only it can read. Spreadsheets are where most schools actually live — flexible, editable, and utterly incapable of telling you a schedule is impossible until a human notices the clash. Research scripts solve the mathematics beautifully and hand you nothing you can click. Web SaaS wants your data, your subscription, and a browser tab.

Meanwhile the underlying problem is well understood. It's a constraint satisfaction problem, and modern CP-SAT solvers are very good at it. What's missing is the layer between the solver and the human.

## The solution

MakeTable is that layer. One Python package, three interfaces over a single model:

- **A terminal editor** — seven tabbed panes for Project, Rooms, Classes, Teachers, Subjects, Assignments, and Timetable. A live feasibility check, modal validation guardrails, background solving, and four grid views of the result. Built with Textual, so it's keyboard-first and it doesn't need a browser.
- **A CLI** — validate, generate, and export from a single project file, with options for time limits, seeds, warm starts, and early stopping. Scriptable from a Makefile, a CI job, or a cron.
- **A Python library** — the same solver, embeddable in whatever system already owns your data.

The workflow is deliberately short. Load a project — or the bundled `test_json.json` sample — press `Ctrl+G`, and a conflict-free timetable appears. If it can't be made, you find out *why* before you've spent the solver's time budget.

And when the result isn't perfect, you don't get a failure. You get a report of which limits the solver bent and by how much. That's the difference between *"this doesn't work"* and *"Mathematics is three periods below your morning preference — loosen it or add capacity."*

## Why it's worth your time

- **You see the project while you build it.** A live **Feasibility panel** compares weekly capacity against each class's minimum demand and flags the shortfall before you solve.
- **Validation is a guardrail, not a stack trace.** Modals block bad saves. Cross-reference checks catch dangling teacher, room, and subject IDs. Deleting a referenced row prompts you to cascade the assignments that depend on it.
- **Solving doesn't freeze your terminal.** Generation runs in a background worker. Keep browsing, tweak a setting, re-run.
- **Four ways to read the answer.** Class, Teacher, Room, and All Entries are separate grid views, because *"is Ananya free on Wednesday?"* and *"does Grade 10-A have a gap?"* are different questions.
- **The hard structures are first-class.** Merged lectures, split batches, multi-period lab blocks that never straddle a break, subjects pinned to specific slots — all in the editor, not in a schema you have to reverse-engineer.
- **Answers in five seconds, better answers in five minutes.** `--fast` previews, `--gap-limit` stops at a provable near-optimality, `--previous-hint` warm-starts the next run.
- **Deterministic when you need it.** `-w 1 -s 42` produces the same timetable every time — diffable, reviewable, reproducible.
- **Free, MIT-licensed, no account, no telemetry.**

## Quick start

Requires [uv](https://docs.astral.sh/uv/) and Python 3.13+.

```bash
git clone https://github.com/viswajith275/MakeTable-TUI.git
cd MakeTable-TUI
uv sync
uv run timetable
```

Inside the TUI: open `test_json.json` or build a fresh project, watch the Feasibility panel, press `Ctrl+G`, then flip between the four grid views and export to CSV, JSON, or a designed PDF.

---

## The TUI, in detail

The terminal is the product. Everything below is what you'll actually be using.

```bash
timetable                    # start a new project
timetable tui school.json    # open an existing one
```

Work left to right through the tabs. Each one edits a slice of the project and writes it straight into the in-memory model.

### The seven tabs

| Tab | What you do there |
|---|---|
| **Project** | Project name, `slots` per day (`1..24`), active days, universal `break_slots`. Live **Feasibility** panel showing weekly capacity against minimum demand. |
| **Rooms** | Classrooms and labs. Set `capacity` for halls that host multiple classes at once. |
| **Classes** | Add classes or sections and assign each a default home room. |
| **Teachers** | `max_per_day`, `max_per_week`, `max_consecutive`, optional `max_days_per_week`, hard `unavailable_slots`, soft `avoid_slots`. |
| **Subjects** | `morning_tendency` (`Low` / `Med` / `High`), daily and weekly min/max limits, and `fixed_slots`. |
| **Assignments** | Pair a class, teacher, and subject. Optional batch/elective `tag`, `target_room_id` override, atomic `period_length`, `co_schedule_with` links, `first_slot_days`. |
| **Timetable** | Adjust Time, Seed, Workers, Gap, Patience, Fast, and Hint settings. Generate. Browse the four grid views. Export CSV, JSON, or PDF. |

### The Feasibility panel

On the **Project** tab, MakeTable compares two numbers per class: slots you've made available (days × periods, minus universal breaks), and minimum periods demanded by the class's assignments. If demand exceeds supply, the panel tells you — before you've spent sixty seconds in the solver discovering the same thing.

### The Timetable tab

- **Solve controls** — time limit, seed, worker count, gap limit, patience, fast mode, and a warm-start hint from a previous result.
- **Background solving** — the UI stays responsive while CP-SAT runs.
- **Four grid views** — Class Schedule, Teacher Schedule, Room Schedule, All Entries.
- **Export** — CSV, ready for Excel; JSON, round-trippable as a warm-start hint; or a designed PDF report that gives each class its own page: a timetable grid showing unique subject · teacher codes, followed by a compact key mapping each subject code to its subject name and each teacher code to its teacher.

### Keyboard shortcuts

| Shortcut | Action |
|---|---|
| `Ctrl+S` / `Ctrl+Shift+S` | Save / Save As |
| `Ctrl+O` | Open project JSON |
| `Ctrl+N` | New project |
| `Ctrl+G` | Generate timetable |
| `F5` | Validate project |
| `?` / `F1` | Open help modal |
| `Ctrl+Q` | Quit |
| `a` | Add item in active tab |
| `e` / `Enter` | Edit selected row (or Project settings on the Project tab) |
| `c` | Duplicate selected row |
| `d` / `Delete` | Delete selected row (prompts to cascade assignments when referenced) |

### A worked example, done in the TUI

You're scheduling Grade 10-A and 10-B, five days, eight periods, one universal break at slot 4. Both classes take Mathematics from Ananya Sharma, who can't teach Wednesday afternoons.

1. **Project** — name `Spring 2026`, `slots` = `8`, days `Mon..Fri`, `break_slots` = `Mon:4, Tue:4, Wed:4, Thu:4, Fri:4`.
2. **Rooms** — add `Room 101`, `Room 102`, `Physics Lab`.
3. **Classes** — add `Grade 10 - A` (home room 101), `Grade 10 - B` (home room 102).
4. **Teachers** — add Ananya Sharma with `max_per_day` = `5`, `max_per_week` = `20`, `max_consecutive` = `2`, and `unavailable_slots` = `Wed:6-8`. Add two more teachers for the remaining subjects.
5. **Subjects** — Mathematics with `morning_tendency` = `High`, `min_per_week` = `4`; Physics, Chemistry, English, Computer Science with their own limits.
6. **Assignments** — one row per class/teacher/subject triple. Nine assignments.
7. **Timetable** — press `Ctrl+G`. Inspect. Export.

That's the whole workflow. The equivalent JSON is below if you'd rather read it than click through it.

## The CLI, when you want to automate

The TUI and the CLI share the same project file and the same solver. Everything you set up in the editor is scriptable.

```bash
timetable validate school.json
timetable generate school.json
timetable generate school.json -o spring2026.json -t 120
timetable generate school.json --fast
timetable schema
```

| Option | Description |
|---|---|
| `-o, --output PATH` | Output file (omit to print to stdout) |
| `-f, --format json\|table\|csv\|pdf` | Output format (defaults to the `--output` extension, else `table`) |
| `-t, --time-limit SECONDS` | Maximum solver time in seconds (default `60`) |
| `-s, --seed INT` | Random seed (default `42`) |
| `-w, --workers INT` | Solver threads (default `8`; use `1` for deterministic runs) |
| `--fast` | Quick preview capped at 5 seconds |
| `--gap-limit FLOAT` | Stop once within this relative optimality gap (e.g. `0.02` = 2%) |
| `--patience SECONDS` | Stop after this many seconds without improvement (default `5`; `0` disables) |
| `--previous-hint PATH` | Warm-start from a previous JSON result |
| `--violations` / `--no-violations` | Include or hide the soft-constraint violation report (default on) |

### Recipes

```bash
# Five-second preview
timetable generate school.json --fast

# Deterministic JSON export — diffable, reviewable
timetable generate school.json -w 1 -s 42 -o result.json

# Machine-readable JSON to jq
timetable generate school.json -f json | jq '.entries | length'

# Clean CSV, no violation report
timetable generate school.json -o schedule.csv --no-violations

# Designed PDF report (also inferred from a .pdf --output path)
timetable generate school.json -o timetable.pdf

# Deep search warm-started from a previous result
timetable generate school.json --previous-hint result.json -t 180 --patience 0 -o result_v2.json
```

Soft violations don't fail the run. They show you *how* the solver compromised, so you can loosen one constraint and try again.

## Example 1 — A minimal project file

The same project you'd build in the TUI, as JSON. `timetable schema` prints the authoritative schema with every optional field and default.

```json
{
  "project": {
    "name": "Spring 2026",
    "slots": 8,
    "active_days": ["Mon", "Tue", "Wed", "Thu", "Fri"],
    "break_slots": [4]
  },
  "rooms": [
    { "id": "r1", "name": "Room 101", "capacity": 1 },
    { "id": "r2", "name": "Room 102", "capacity": 1 },
    { "id": "r3", "name": "Physics Lab", "capacity": 1 }
  ],
  "classes": [
    { "id": "c1", "name": "Grade 10 - A", "room_id": "r1" },
    { "id": "c2", "name": "Grade 10 - B", "room_id": "r2" }
  ],
  "teachers": [
    {
      "id": "t1",
      "name": "Ananya Sharma",
      "max_per_day": 5,
      "max_per_week": 20,
      "max_consecutive": 2,
      "max_days_per_week": 5,
      "unavailable_slots": ["Wed:6-8"],
      "avoid_slots": ["Fri:8"]
    },
    { "id": "t2", "name": "Rahul Menon", "max_per_day": 4, "max_per_week": 16 },
    { "id": "t3", "name": "Priya Nair", "max_per_day": 4, "max_per_week": 16 }
  ],
  "subjects": [
    { "id": "s1", "name": "Mathematics", "morning_tendency": "High",
      "min_per_week": 4, "max_per_week": 5, "max_per_day": 2 },
    { "id": "s2", "name": "Physics", "morning_tendency": "Med",
      "min_per_week": 3, "max_per_week": 4 },
    { "id": "s3", "name": "Chemistry", "min_per_week": 3, "max_per_week": 4 },
    { "id": "s4", "name": "English", "min_per_week": 4, "max_per_week": 5 },
    { "id": "s5", "name": "Computer Science", "min_per_week": 2, "max_per_week": 3 }
  ],
  "assignments": [
    { "class_id": "c1", "teacher_id": "t1", "subject_id": "s1" },
    { "class_id": "c2", "teacher_id": "t1", "subject_id": "s1" },
    { "class_id": "c1", "teacher_id": "t2", "subject_id": "s2" },
    { "class_id": "c2", "teacher_id": "t2", "subject_id": "s2" },
    { "class_id": "c1", "teacher_id": "t3", "subject_id": "s3" },
    { "class_id": "c2", "teacher_id": "t3", "subject_id": "s3" },
    { "class_id": "c1", "teacher_id": "t2", "subject_id": "s4" },
    { "class_id": "c2", "teacher_id": "t3", "subject_id": "s4" },
    { "class_id": "c1", "teacher_id": "t3", "subject_id": "s5" }
  ]
}
```

Validate before you burn solver time:

```bash
$ timetable validate school.json
OK — 2 classes, 3 teachers, 5 subjects, 9 assignments
```

## Example 2 — Modeling real school structures

These are the four patterns that usually break naive schedulers. Each is a small fragment you drop into the `assignments` or `subjects` array, and each has a direct equivalent in the TUI's Assignments and Subjects tabs.

### Atomic lab blocks

A two-period lab that lands contiguously and never straddles the break:

```json
{ "class_id": "c1", "teacher_id": "t2", "subject_id": "s2",
  "period_length": 2, "target_room_id": "r3" }
```

Set `period_length` in the assignment row; the solver enforces contiguity.

### Merged lectures across sections

Two classes attend the same lecture, in the same room, at the same time:

```json
[
  { "id": "a1", "class_id": "c1", "teacher_id": "t1", "subject_id": "s1",
    "target_room_id": "r3", "co_schedule_with": ["a2"] },
  { "id": "a2", "class_id": "c2", "teacher_id": "t1", "subject_id": "s1",
    "target_room_id": "r3", "co_schedule_with": ["a1"] }
]
```

The room needs `capacity >= 2`. Linked assignments share a single decision grid, so they cannot drift apart.

### Concurrent split batches within one class

One class, two teachers, two rooms, same time slot:

```json
[
  { "class_id": "c1", "teacher_id": "t2", "subject_id": "s2",
    "tag": "Batch 1", "target_room_id": "r3", "co_schedule_with": ["b2"] },
  { "class_id": "c1", "teacher_id": "t3", "subject_id": "s2",
    "tag": "Batch 2", "target_room_id": "r1", "co_schedule_with": ["b1"] }
]
```

The `tag` field is what distinguishes the two rows in the Assignments tab.

### Subjects pinned to fixed slots

Minor courses that run Tuesday and Thursday afternoons, for every class that takes them:

```json
{ "id": "s6", "name": "Environmental Studies",
  "min_per_week": 4, "max_per_week": 6,
  "fixed_slots": ["Tue:6-8", "Thu:6-8"] }
```

The TUI accepts the same syntax in the **Subjects** tab: `Tue:6-8, Thu:6-8`.

### The DaySlot syntax

Used by `break_slots`, `unavailable_slots`, `avoid_slots`, and `fixed_slots`, in both the JSON and the TUI text fields:

```
Mon:1, Wed:3-4        →  Mon slot 1, Wed slots 3 and 4
```

## The Python library, when timetables need to live inside a larger system

Everything the TUI and CLI do is available as an API.

```python
from pathlib import Path

from maketable import (
    TimeTableGenerationInput,
    TimeTableGenerator,
    format_day_slots,
    generate,
    parse_day_slots,
    validate_project,
)

# Validate from Path, JSON string, dict, or TimeTableGenerationInput
errors = validate_project(Path("school.json"))
if errors:
    raise ValueError("\n".join(errors))

data = TimeTableGenerationInput.model_validate_json(
    Path("school.json").read_text(encoding="utf-8")
)

# One-call solve. fast=True caps at 5s; gap_limit and patience tune early stopping.
response = generate(data, time_limit_sec=60, seed=42, workers=1, patience=5)

if response.success:
    for entry in response.entries:
        print(entry.day, entry.slot, entry.class_name, entry.subject_name)

    for violation in response.violations:
        print("soft violation:", violation.error_msg, violation.val)

# Inspect grids by class, teacher, or room
class_grid   = response.get_class_grid("Grade 10 - A",  total_slots=data.project.slots)
teacher_grid = response.get_teacher_grid("Ananya Sharma", total_slots=data.project.slots)
room_grid    = response.get_room_grid("Room 101",        total_slots=data.project.slots)

# Export CSV
Path("schedule.csv").write_text(response.to_csv(), encoding="utf-8")

# Export the designed PDF timetable report
from maketable.report import build_pdf
Path("timetable.pdf").write_bytes(build_pdf(data, response))

# DaySlot parsing round-trips
slots = parse_day_slots("Mon:1, Wed:2-3")
assert format_day_slots(slots) == "Mon:1, Wed:2, Wed:3"

# Or drive the generator directly with a warm-start hint
generator = TimeTableGenerator(RawData=data, HintData=response)
refined = generator.solve(time_limit_sec=60, seed=42, workers=8)
```

## Architecture

Five focused modules, one model:

| Module | Role |
|---|---|
| `src/maketable/tui.py` | Textual terminal UI — tabbed editors, modal validation guardrails, search filters, background solving, grid views |
| `src/maketable/cli.py` | Typer CLI with Rich-formatted timetable tables, CSV/JSON/PDF output, schema inspection |
| `src/maketable/models.py` | Pydantic v2 data models, cross-reference validators, feasibility calculations, grid builders, CSV export |
| `src/maketable/report.py` | Designed PDF timetable report using fpdf2 with bundled Roboto fonts |
| `src/maketable/solver.py` | OR-Tools CP-SAT constraint model, slack tracking, greedy and warm-start hinting, stagnation-based early stopping |

### Inside the CP-SAT solver

- **Co-scheduled variable sharing** — assignments linked via `co_schedule_with` are grouped with union-find so every member of a group shares a single boolean decision grid.
- **Hard constraints** — room, teacher, and class double-booking, plus break slots and teacher `unavailable_slots`, are fixed to zero.
- **Soft constraints with slack reporting** — teacher limits, subject min/max rules, assignment `first_slot_days`, and subject `fixed_slots` use bounded slack variables weighted in the objective.
- **Quality objectives** — penalize idle gaps, balance daily teacher loads, reward `morning_tendency`, encourage slot variety.
- **Hinting and early stopping** — a lightweight greedy pass seeds conflict-free initial hints; a plateau stopper halts solving once the objective stops improving for `patience` seconds.

## Installation from source

Requires **Python 3.13+**.

```bash
git clone https://github.com/viswajith275/MakeTable-TUI.git
cd MakeTable-TUI
```

With `uv` (recommended):

```bash
uv sync
uv run timetable
```

With `pip`:

```bash
pip install -e .
timetable
```

## Contributing

Contributions are open and welcome — issues, bug reports, feature requests, and pull requests alike.

```bash
uv sync
uv run python -m unittest discover -s tests -v
```

Run the test suite before opening a pull request. If you're changing the solver, a project file that reproduces the behaviour you're targeting is worth more than a long description. If you're changing the TUI, include the keyboard path you took to reach the screen.

## License

MIT © [viswajith275](https://github.com/viswajith275). See [LICENSE](LICENSE) for the full text.

---

## Uninstall

```bash
# Linux & macOS
curl -fsSL https://raw.githubusercontent.com/viswajith275/MakeTable-TUI/main/scripts/uninstall.sh | bash
```

```powershell
# Windows (PowerShell)
irm https://raw.githubusercontent.com/viswajith275/MakeTable-TUI/main/scripts/uninstall.ps1 | iex
```

If you installed from source, `pip uninstall maketable` or `uv pip uninstall maketable` removes it cleanly.
