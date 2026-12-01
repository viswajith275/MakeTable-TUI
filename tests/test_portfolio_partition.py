import unittest

from maketable import (
    ClassInput,
    GeneratedResponse,
    RoomConstraints,
    RoomInput,
    SubjectConstraints,
    SubjectInput,
    TeacherAssignmentInput,
    TeacherConstraints,
    TeacherInput,
    TimeTableGenerationInput,
    WeekDay,
    generate,
)
from maketable.models import ProjectInput
from maketable.partition import find_independent_partitions, merge_responses
from maketable.solver import TimeTableGenerator


def independent_project():
    room1 = RoomInput(name="R1")
    room2 = RoomInput(name="R2")
    c1 = ClassInput(name="C1", room_id=room1.id)
    c2 = ClassInput(name="C2", room_id=room2.id)
    t1 = TeacherInput(name="T1", constraints=TeacherConstraints(max_per_day=4, max_per_week=8, max_consecutive=2))
    t2 = TeacherInput(name="T2", constraints=TeacherConstraints(max_per_day=4, max_per_week=8, max_consecutive=2))
    s1 = SubjectInput(name="S1", constraints=SubjectConstraints(max_per_day=1, max_per_week=2, min_per_week=2, max_consecutive=1))
    s2 = SubjectInput(name="S2", constraints=SubjectConstraints(max_per_day=1, max_per_week=2, min_per_week=2, max_consecutive=1))
    a1 = TeacherAssignmentInput(class_id=c1.id, teacher_id=t1.id, subject_id=s1.id)
    a2 = TeacherAssignmentInput(class_id=c2.id, teacher_id=t2.id, subject_id=s2.id)
    return TimeTableGenerationInput(
        project=ProjectInput(name="P", slots=4, days=[WeekDay.Mon, WeekDay.Tue]),
        rooms=[room1, room2], classes=[c1, c2], teachers=[t1, t2], subjects=[s1, s2], teacher_assignments=[a1, a2],
    )


def dependent_project():
    data = independent_project()
    # Shared teacher couples components.
    data.teacher_assignments[1].teacher_id = data.teacher_assignments[0].teacher_id
    return data


class PartitionTests(unittest.TestCase):
    def test_independent_components_detected(self):
        parts = find_independent_partitions(independent_project())
        self.assertEqual(len(parts), 2)
        self.assertEqual(sum(len(p.data.teacher_assignments) for p in parts), 2)

    def test_shared_teacher_not_partitioned(self):
        parts = find_independent_partitions(dependent_project())
        self.assertEqual(len(parts), 1)

    def test_portfolio_keeps_eight_workers_per_attempt(self):
        self.assertEqual(TimeTableGenerator._portfolio_specs(4, 1), [(4, 1)])
        self.assertEqual(TimeTableGenerator._portfolio_specs(8, 1), [(8, 1)])
        self.assertEqual(
            TimeTableGenerator._portfolio_specs(16, 1), [(8, 1), (8, 2)]
        )
        self.assertEqual(
            TimeTableGenerator._portfolio_specs(32, 1),
            [(8, 1), (8, 2), (8, 3), (8, 4)],
        )

    def test_portfolio_returns_valid_response(self):
        data = dependent_project()
        resp = generate(data, time_limit_sec=5, workers=2, seed=7, portfolio=True)
        self.assertTrue(resp.success)
        self.assertEqual(len(resp.entries), 4)

    def test_partitioned_solve_merges_and_succeeds(self):
        data = independent_project()
        resp = generate(data, time_limit_sec=5, workers=2, seed=7, portfolio=True)
        self.assertTrue(resp.success)
        self.assertEqual(len(resp.entries), 4)
        classes = {e.class_name for e in resp.entries}
        self.assertEqual(classes, {"C1", "C2"})

    def test_merge_responses_dedupes_violations(self):
        r1 = GeneratedResponse(success=True, entries=[], violations=[{"error_msg": "A", "val": 1}], break_slots=[4])
        r2 = GeneratedResponse(success=False, entries=[], violations=[{"error_msg": "A", "val": 2}, {"error_msg": "B", "val": 1}], break_slots=[4])
        merged = merge_responses([r1, r2], [4])
        self.assertFalse(merged.success)
        vals = sorted((v.error_msg, v.val) for v in merged.violations)
        self.assertEqual(vals, [("A", 3), ("B", 1)])


if __name__ == "__main__":
    unittest.main()
