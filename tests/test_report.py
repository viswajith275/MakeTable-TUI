"""Tests for the designed PDF timetable report."""

import unittest
from unittest.mock import patch
from uuid import uuid4

from maketable import (
    ClassInput,
    GeneratedResponse,
    ProjectInput,
    RoomInput,
    SubjectConstraints,
    SubjectInput,
    TeacherAssignmentInput,
    TeacherConstraints,
    TeacherInput,
    TimeTableEntryOutput,
    TimeTableGenerationInput,
    WeekDay,
)
from maketable.report import (
    _ReportPDF,
    _class_detail_rows,
    build_pdf,
    day_grid_runs,
    slot_labels,
    subject_codes,
    teacher_codes,
)


def _entry(
    *,
    assignment_id,
    class_name="C1",
    subject_name="Mathematics",
    teacher_name="T1",
    room_name="R1",
    day=WeekDay.Mon,
    slot=1,
    period_length=1,
    tag=None,
):
    return TimeTableEntryOutput(
        assignment_id=assignment_id,
        class_name=class_name,
        room_name=room_name,
        subject_name=subject_name,
        teacher_name=teacher_name,
        day=day,
        slot=slot,
        period_length=period_length,
        tag=tag,
    )


def _project() -> TimeTableGenerationInput:
    room = RoomInput(name="Room 101")
    class_ = ClassInput(name="CSE-A", room_id=room.id)
    teacher = TeacherInput(
        name="Asha Rao",
        constraints=TeacherConstraints(max_per_day=4, max_per_week=8, max_consecutive=2),
    )
    subject = SubjectInput(
        name="Computer Science",
        constraints=SubjectConstraints(
            max_per_day=2,
            max_per_week=4,
            min_per_week=1,
            max_consecutive=2,
        ),
    )
    assignment = TeacherAssignmentInput(
        class_id=class_.id, teacher_id=teacher.id, subject_id=subject.id
    )
    return TimeTableGenerationInput(
        project=ProjectInput(
            name="Design School",
            slots=5,
            days=[WeekDay.Mon, WeekDay.Tue],
            break_slots=[3],
        ),
        rooms=[room],
        classes=[class_],
        teachers=[teacher],
        subjects=[subject],
        teacher_assignments=[assignment],
    )


class ReportHelperTests(unittest.TestCase):
    def test_subject_codes_are_short_unique_and_deterministic(self):
        codes = subject_codes(
            [
                "Computer Science",
                "Communication Skills",
                "Mathematics",
                "Programming Lab",
                "Physics",
            ]
        )
        self.assertEqual(codes["Computer Science"], "CS")
        self.assertEqual(codes["Communication Skills"], "CS2")
        self.assertEqual(codes["Mathematics"], "MAT")
        self.assertEqual(codes["Programming Lab"], "PL")
        self.assertEqual(codes["Physics"], "PHY")
        self.assertEqual(len(set(codes.values())), len(codes))
        self.assertEqual(
            codes,
            subject_codes(
                [
                    "Computer Science",
                    "Communication Skills",
                    "Mathematics",
                    "Programming Lab",
                    "Physics",
                ]
            ),
        )

    def test_day_grid_runs_merges_period_blocks_only(self):
        block_id = uuid4()
        # A two-period block appears in two consecutive slots; adjacent blocks
        # of the same assignment stay separate tiles.
        entries = [
            _entry(assignment_id=block_id, slot=s, period_length=2) for s in (1, 2, 4, 5)
        ]
        runs = day_grid_runs(entries, WeekDay.Mon, 5, {"Mathematics": "MAT"})
        self.assertEqual([(r.start_slot, r.span) for r in runs], [(1, 2), (4, 2)])

        # Single-period periods repeated in adjacent slots never merge.
        singles = [_entry(assignment_id=block_id, slot=s) for s in (1, 2)]
        runs = day_grid_runs(singles, WeekDay.Mon, 4, {"Mathematics": "MAT"})
        self.assertEqual([(r.start_slot, r.span) for r in runs], [(1, 1), (2, 1)])

    def test_day_grid_runs_groups_co_scheduled_batches(self):
        math_id, physics_id = uuid4(), uuid4()
        entries = [
            _entry(
                assignment_id=math_id,
                subject_name="Mathematics",
                teacher_name="T1",
                slot=s,
                period_length=2,
            )
            for s in (1, 2)
        ]
        entries.extend(
            _entry(
                assignment_id=physics_id,
                subject_name="Physics",
                teacher_name="T2",
                slot=s,
                period_length=2,
            )
            for s in (1, 2)
        )
        codes = {"Mathematics": "MAT", "Physics": "PHY"}
        runs = day_grid_runs(entries, WeekDay.Mon, 4, codes)
        self.assertEqual(len(runs), 1)
        self.assertEqual(runs[0].span, 2)
        self.assertEqual(
            sorted(codes[e.subject_name] for e in runs[0].entries), ["MAT", "PHY"]
        )

    def test_teacher_codes_are_short_unique_and_deterministic(self):
        codes = teacher_codes(["Asha Rao", "Anil Rao", "Vinod Rao", "T1", "T2"])
        self.assertEqual(codes["Asha Rao"], "AR")
        self.assertEqual(codes["Anil Rao"], "AR2")
        self.assertEqual(codes["Vinod Rao"], "VR")
        self.assertEqual(codes["T1"], "T")
        self.assertEqual(codes["T2"], "T2")
        self.assertEqual(len(set(codes.values())), len(codes))

    def test_slot_labels_pair_subject_and_teacher_codes(self):
        math_id, physics_id = uuid4(), uuid4()
        math = _entry(
            assignment_id=math_id,
            subject_name="Mathematics",
            teacher_name="T1",
            slot=1,
        )
        physics = _entry(
            assignment_id=physics_id,
            subject_name="Physics",
            teacher_name="Vinod Rao",
            slot=1,
        )
        codes = subject_codes(["Mathematics", "Physics"])
        teachers = teacher_codes(["T1", "Vinod Rao"])
        self.assertEqual(
            slot_labels([math, physics], codes, teachers),
            ["MAT·T", "PHY·VR"],
        )
        # Odd periods of the same class/subject/teacher can share a slot.
        self.assertEqual(
            slot_labels([math, math], codes, teachers), ["MAT·T"]
        )

    def test_class_detail_rows_map_only_codes_used_in_that_class(self):
        math_id, physics_id = uuid4(), uuid4()
        entries = [
            _entry(assignment_id=math_id, slot=1),
            _entry(
                assignment_id=physics_id,
                class_name="CSE-B",
                subject_name="Physics",
                teacher_name="Vinod Rao",
                slot=1,
                period_length=2,
                tag="Batch A",
            ),
            _entry(
                assignment_id=physics_id,
                class_name="CSE-B",
                subject_name="Physics",
                teacher_name="Vinod Rao",
                slot=2,
                period_length=2,
                tag="Batch A",
            ),
        ]
        codes = subject_codes(["Mathematics", "Physics"])
        teachers = teacher_codes(["T1", "Vinod Rao"])
        self.assertEqual(
            _class_detail_rows(entries[:1], codes, teachers),
            [("MAT", "Mathematics", "T", "T1")],
        )
        self.assertEqual(
            _class_detail_rows(entries[1:], codes, teachers),
            [("PHY", "Physics · Batch A", "VR", "Vinod Rao")],
        )


class ReportPdfTests(unittest.TestCase):
    def test_last_double_period_does_not_add_a_column(self):
        data = _project()
        block = data.teacher_assignments[0].id
        entries = [_entry(assignment_id=block, slot=s, period_length=2) for s in (4, 5)]
        response = GeneratedResponse(success=True, entries=entries, violations=[])
        pdf = _ReportPDF(data, response)
        self.assertEqual(pdf.slots, 5)
        self.assertIn("5 periods/day", pdf._subtitle())

        # An actual outlying slot must still be shown, including in the heading.
        response.entries.append(_entry(assignment_id=uuid4(), slot=7))
        pdf = _ReportPDF(data, response)
        self.assertEqual(pdf.slots, 7)
        self.assertIn("7 periods/day", pdf._subtitle())

    def test_concurrent_batches_share_a_class_period_but_different_days_do_not(self):
        entries = [
            _entry(assignment_id=uuid4(), tag="Batch A"),
            _entry(assignment_id=uuid4(), tag="Batch B", teacher_name="T2", room_name="R2"),
            _entry(assignment_id=uuid4(), day=WeekDay.Tue),
        ]
        pdf = _ReportPDF(_project(), GeneratedResponse(success=True, entries=entries, violations=[]))
        pdf.add_page()
        with patch.object(pdf, "_section_title", wraps=pdf._section_title) as title:
            pdf.cover_intro()
        title.assert_called_once_with("C1", "2 periods/week")

    def test_build_pdf_produces_report_bytes(self):
        data = _project()
        assignment_id = data.teacher_assignments[0].id
        entries = [
            _entry(assignment_id=assignment_id, slot=slot, period_length=2, tag="Batch A")
            for slot in (1, 2)
        ] + [
            _entry(
                assignment_id=assignment_id,
                subject_name="Mathematics",
                slot=4,
                day=WeekDay.Tue,
            )
        ]
        response = GeneratedResponse(
            success=True, entries=entries, violations=[], break_slots=[3]
        )
        pdf = build_pdf(data, response)
        self.assertTrue(pdf.startswith(b"%PDF-"))
        self.assertIn(b"%%EOF", pdf[-16:])
        self.assertGreater(len(pdf), 1000)

    def test_build_pdf_handles_empty_response(self):
        pdf = build_pdf(
            _project(), GeneratedResponse(success=True, entries=[], violations=[])
        )
        self.assertTrue(pdf.startswith(b"%PDF-"))
        self.assertIn(b"%%EOF", pdf[-16:])


if __name__ == "__main__":
    unittest.main()
