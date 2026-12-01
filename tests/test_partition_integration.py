import threading
import unittest
from unittest.mock import patch
from uuid import uuid4

from maketable import (
    ClassInput,
    GeneratedResponse,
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


def two_independent_blocks():
    rooms=[]; classes=[]; teachers=[]; subjects=[]; assignments=[]
    for i in range(2):
        r=RoomInput(name=f"R{i}")
        c=ClassInput(name=f"C{i}", room_id=r.id)
        t=TeacherInput(name=f"T{i}", constraints=TeacherConstraints(max_per_day=3,max_per_week=6,max_consecutive=2))
        s=SubjectInput(name=f"S{i}", constraints=SubjectConstraints(max_per_day=1,max_per_week=2,min_per_week=2,max_consecutive=1))
        a=TeacherAssignmentInput(class_id=c.id,teacher_id=t.id,subject_id=s.id)
        rooms+= [r]; classes+= [c]; teachers+= [t]; subjects+= [s]; assignments+= [a]
    return TimeTableGenerationInput(project=ProjectInput(name="P", slots=4, days=[WeekDay.Mon,WeekDay.Tue,WeekDay.Wed]), rooms=rooms, classes=classes, teachers=teachers, subjects=subjects, teacher_assignments=assignments)


class PartitionIntegrationTests(unittest.TestCase):
    def test_independent_blocks_solve(self):
        data=two_independent_blocks()
        resp=generate(data, time_limit_sec=5, workers=2, seed=1, portfolio=True)
        self.assertTrue(resp.success)
        self.assertEqual(len(resp.entries), 4)
        self.assertEqual({e.class_name for e in resp.entries}, {"C0","C1"})

    def test_portfolio_flag_false_still_works(self):
        data=two_independent_blocks()
        resp=generate(data, time_limit_sec=5, workers=2, seed=1, portfolio=False)
        self.assertTrue(resp.success)

    def test_independent_partitions_solve_concurrently(self):
        # A barrier makes sequential execution fail instead of merely being slow.
        data = two_independent_blocks()
        barrier = threading.Barrier(2, timeout=5)

        def fake_solve(self, *args, **kwargs):
            barrier.wait()
            return GeneratedResponse(success=True, entries=[], violations=[], break_slots=[])

        with patch("maketable.solver.TimeTableGenerator._solve_single", fake_solve):
            resp = generate(data, time_limit_sec=2, workers=2, seed=1, portfolio=False)
        self.assertTrue(resp.success)


if __name__ == "__main__":
    unittest.main()
