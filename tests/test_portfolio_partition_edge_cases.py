import threading
import unittest
from uuid import uuid4

from maketable import (
    ClassInput,
    DaySlot,
    GeneratedResponse,
    ProjectInput,
    RoomConstraints,
    RoomInput,
    SubjectConstraints,
    SubjectInput,
    TeacherAssignmentConstraint,
    TeacherAssignmentInput,
    TeacherConstraints,
    TeacherInput,
    TimeTableGenerationInput,
    WeekDay,
    generate,
)
from maketable.partition import check_merged_hard_conflicts, find_independent_partitions, merge_responses, response_score
from maketable.solver import TimeTableGenerator
from testing.mock_data_generator import generate as gen_mock


def hard_ok(data, resp):
    if not resp.success:
        return []
    return check_merged_hard_conflicts(data, resp)


def required_slots(data):
    sm = {s.id: s.constraints.min_per_week for s in data.subjects}
    return sum(sm[a.subject_id] for a in data.teacher_assignments)


def make_pair(independent=True, *, shared_room=False, shared_teacher=False, shared_class=False, target_room=False, co_schedule=False):
    r1, r2 = RoomInput(name="R1"), RoomInput(name="R2")
    lab = RoomInput(name="Lab", is_lab=True)
    rooms = [r1, r2, lab]
    c1 = ClassInput(name="C1", room_id=r1.id)
    c2 = ClassInput(name="C2", room_id=r1.id if shared_class else r2.id)
    t1 = TeacherInput(name="T1", constraints=TeacherConstraints(max_per_day=3, max_per_week=6, max_consecutive=2))
    t2 = TeacherInput(name="T2", constraints=TeacherConstraints(max_per_day=3, max_per_week=6, max_consecutive=2))
    if shared_teacher:
        t2 = t1
        teachers = [t1]
    else:
        teachers = [t1, t2]
    s1 = SubjectInput(name="S1", constraints=SubjectConstraints(max_per_day=1, max_per_week=2, min_per_week=2, max_consecutive=1))
    s2 = SubjectInput(name="S2", constraints=SubjectConstraints(max_per_day=1, max_per_week=2, min_per_week=2, max_consecutive=1))
    a1 = TeacherAssignmentInput(class_id=c1.id, teacher_id=t1.id, subject_id=s1.id)
    a2 = TeacherAssignmentInput(class_id=c2.id, teacher_id=t1.id if shared_teacher else t2.id, subject_id=s2.id)
    if shared_room:
        c2.room_id = r1.id
    if target_room:
        a1.target_room_id = lab.id
        a2.target_room_id = lab.id
    if co_schedule:
        a1.constraints.co_schedule_with = [a2.id]
        a2.constraints.co_schedule_with = [a1.id]
    data = TimeTableGenerationInput(
        project=ProjectInput(name="P", slots=4, days=[WeekDay.Mon, WeekDay.Tue, WeekDay.Wed]),
        rooms=rooms, classes=[c1, c2], teachers=teachers, subjects=[s1, s2], teacher_assignments=[a1, a2],
    )
    return data


class PartitionDetectionEdgeCases(unittest.TestCase):
    def test_no_split_shared_teacher(self):
        self.assertEqual(len(find_independent_partitions(make_pair(shared_teacher=True))), 1)

    def test_no_split_shared_class(self):
        # same class means same class resource - impossible to have two assignments? model allows? yes
        data = make_pair(shared_class=True)
        self.assertEqual(len(find_independent_partitions(data)), 1)

    def test_no_split_shared_home_room(self):
        self.assertEqual(len(find_independent_partitions(make_pair(shared_room=True))), 1)

    def test_no_split_shared_target_room(self):
        self.assertEqual(len(find_independent_partitions(make_pair(target_room=True))), 1)

    def test_no_split_co_schedule(self):
        self.assertEqual(len(find_independent_partitions(make_pair(co_schedule=True))), 1)

    def test_split_when_independent(self):
        parts = find_independent_partitions(make_pair())
        self.assertEqual(len(parts), 2)
        all_ids = set()
        for p in parts:
            all_ids |= set(p.assignment_ids)
            TimeTableGenerationInput.model_validate(p.data.model_dump())
        self.assertEqual(len(all_ids), 2)

    def test_single_assignment(self):
        data = make_pair()
        data.teacher_assignments = [data.teacher_assignments[0]]
        data.classes = [c for c in data.classes if c.id == data.teacher_assignments[0].class_id]
        data.teachers = [t for t in data.teachers if t.id == data.teacher_assignments[0].teacher_id]
        data.subjects = [s for s in data.subjects if s.id == data.teacher_assignments[0].subject_id]
        data.rooms = [r for r in data.rooms if r.id in {data.classes[0].room_id}]
        data = TimeTableGenerationInput.model_validate(data.model_dump())
        self.assertEqual(len(find_independent_partitions(data)), 1)

    def test_empty_assignments(self):
        data = make_pair()
        data.teacher_assignments = []
        data = TimeTableGenerationInput.model_validate(data.model_dump())
        parts = find_independent_partitions(data)
        self.assertEqual(len(parts), 1)
        self.assertEqual(len(parts[0].assignment_ids), 0)


class PortfolioEdgeCases(unittest.TestCase):
    def test_portfolio_single_worker_equals_single(self):
        data = TimeTableGenerationInput(**gen_mock(num_classes=3, preset="school", seed=7))
        a = generate(data, time_limit_sec=6, workers=1, seed=5, portfolio=False)
        b = generate(data, time_limit_sec=6, workers=1, seed=5, portfolio=True)
        self.assertEqual(a.success, b.success)
        self.assertEqual(len(a.entries), len(b.entries))

    def test_portfolio_cancelled(self):
        data = TimeTableGenerationInput(**gen_mock(num_classes=8, preset="college", seed=2))
        ev = threading.Event(); ev.set()
        r = generate(data, time_limit_sec=10, workers=4, seed=1, portfolio=True, cancel_event=ev)
        self.assertFalse(r.success)

    def test_portfolio_does_not_mutate_caller_cancel(self):
        data = TimeTableGenerationInput(**gen_mock(num_classes=2, preset="school", seed=3))
        ev = threading.Event()
        r = generate(data, time_limit_sec=8, workers=4, seed=1, portfolio=True, cancel_event=ev)
        self.assertTrue(r.success)
        self.assertFalse(ev.is_set())

    def test_portfolio_no_worse_than_non_portfolio_on_feasible(self):
        for seed in range(1, 6):
            data = TimeTableGenerationInput(**gen_mock(num_classes=3, preset="school", seed=seed))
            a = generate(data, time_limit_sec=8, workers=2, seed=seed, portfolio=False)
            b = generate(data, time_limit_sec=8, workers=4, seed=seed, portfolio=True)
            self.assertTrue(a.success)
            self.assertTrue(b.success)
            self.assertEqual(hard_ok(data, a), [])
            self.assertEqual(hard_ok(data, b), [])
            # Portfolio should not produce worse violation weight on same feasible problem.
            wa = sum(v.val for v in a.violations)
            wb = sum(v.val for v in b.violations)
            self.assertLessEqual(wb, wa + 0)  # allow equal; better is fine

    def test_fast_ignores_portfolio(self):
        data = TimeTableGenerationInput(**gen_mock(num_classes=3, preset="school", seed=4))
        r = generate(data, fast=True, workers=4, seed=1, portfolio=True)
        self.assertIsInstance(r.success, bool)
        self.assertEqual(hard_ok(data, r), [])


class PartitionSolveEdgeCases(unittest.TestCase):
    def test_partitioned_feasible_no_hard_conflicts(self):
        data = make_pair()
        r = generate(data, time_limit_sec=8, workers=2, seed=1, portfolio=True)
        self.assertTrue(r.success)
        self.assertEqual(len(r.entries), required_slots(data))
        self.assertEqual(hard_ok(data, r), [])

    def test_partitioned_soft_infeasible_component_reports_violation(self):
        # C2 cannot meet min_per_week=3 in 4 total slots; solver returns best-effort with violations.
        r1, r2 = RoomInput(name="R1"), RoomInput(name="R2")
        c1 = ClassInput(name="C1", room_id=r1.id)
        c2 = ClassInput(name="C2", room_id=r2.id)
        t1 = TeacherInput(name="T1", constraints=TeacherConstraints(max_per_day=2, max_per_week=4, max_consecutive=2))
        t2 = TeacherInput(name="T2", constraints=TeacherConstraints(max_per_day=2, max_per_week=4, max_consecutive=2))
        s1 = SubjectInput(name="S1", constraints=SubjectConstraints(max_per_day=1, max_per_week=1, min_per_week=1, max_consecutive=1))
        s2 = SubjectInput(name="S2", constraints=SubjectConstraints(max_per_day=1, max_per_week=3, min_per_week=3, max_consecutive=1))
        a1 = TeacherAssignmentInput(class_id=c1.id, teacher_id=t1.id, subject_id=s1.id)
        a2 = TeacherAssignmentInput(class_id=c2.id, teacher_id=t2.id, subject_id=s2.id)
        data = TimeTableGenerationInput(
            project=ProjectInput(name="P", slots=2, days=[WeekDay.Mon, WeekDay.Tue]),
            rooms=[r1, r2], classes=[c1, c2], teachers=[t1, t2], subjects=[s1, s2], teacher_assignments=[a1, a2],
        )
        self.assertEqual(len(find_independent_partitions(data)), 2)
        r = generate(data, time_limit_sec=8, workers=2, seed=1, portfolio=False)
        self.assertTrue(r.success)
        self.assertTrue(any("Min weekly classes" in v.error_msg for v in r.violations))
        self.assertEqual(hard_ok(data, r), [])

    def test_partition_budget_not_starved(self):
        # 4 independent components, tight-ish budget; should still solve.
        rooms=[]; classes=[]; teachers=[]; subjects=[]; assignments=[]
        for i in range(4):
            r = RoomInput(name=f"R{i}")
            c = ClassInput(name=f"C{i}", room_id=r.id)
            t = TeacherInput(name=f"T{i}", constraints=TeacherConstraints(max_per_day=3, max_per_week=6, max_consecutive=2))
            s = SubjectInput(name=f"S{i}", constraints=SubjectConstraints(max_per_day=1, max_per_week=2, min_per_week=2, max_consecutive=1))
            a = TeacherAssignmentInput(class_id=c.id, teacher_id=t.id, subject_id=s.id)
            rooms.append(r); classes.append(c); teachers.append(t); subjects.append(s); assignments.append(a)
        data = TimeTableGenerationInput(
            project=ProjectInput(name="P", slots=4, days=[WeekDay.Mon, WeekDay.Tue, WeekDay.Wed]),
            rooms=rooms, classes=classes, teachers=teachers, subjects=subjects, teacher_assignments=assignments,
        )
        self.assertEqual(len(find_independent_partitions(data)), 4)
        r = generate(data, time_limit_sec=8, workers=4, seed=1, portfolio=True)
        self.assertTrue(r.success, r.violations)
        self.assertEqual(len(r.entries), 8)
        self.assertEqual(hard_ok(data, r), [])

    def test_partitioned_same_feasibility_as_single(self):
        data = make_pair()
        a = generate(data, time_limit_sec=8, workers=1, seed=3, portfolio=False)
        b = generate(data, time_limit_sec=8, workers=2, seed=3, portfolio=True)
        self.assertEqual(a.success, b.success)
        self.assertEqual(len(a.entries), len(b.entries))

    def test_merge_dedupes_violations(self):
        r1 = GeneratedResponse(success=True, entries=[], violations=[{"error_msg":"A","val":1}], break_slots=[])
        r2 = GeneratedResponse(success=True, entries=[], violations=[{"error_msg":"A","val":2},{"error_msg":"B","val":1}], break_slots=[])
        m = merge_responses([r1,r2], [])
        self.assertEqual(sorted((v.error_msg, v.val) for v in m.violations), [("A",3),("B",1)])

    def test_response_score_order(self):
        ok = GeneratedResponse(success=True, entries=[{"class_name":"C","subject_name":"S","teacher_name":"T","room_name":"R","day":"Mon","slot":1,"assignment_id":str(uuid4()),"period_length":1,"tag":None}], violations=[], break_slots=[])
        ok_v = GeneratedResponse(success=True, entries=list(ok.entries), violations=[{"error_msg":"v","val":2}], break_slots=[])
        bad = GeneratedResponse(success=False, entries=[], violations=[{"error_msg":"x","val":1}], break_slots=[])
        self.assertLess(response_score(ok), response_score(ok_v))
        self.assertLess(response_score(ok_v), response_score(bad))


class GlobalValidationEdgeCases(unittest.TestCase):
    def test_check_merged_hard_conflicts_catches_teacher(self):
        data = make_pair(shared_teacher=True)
        # fabricate conflicting entries
        aid = data.teacher_assignments[0].id
        resp = GeneratedResponse(success=True, entries=[
            {"class_name":"C1","subject_name":"S1","teacher_name":"T1","room_name":"R1","day":"Mon","slot":1,"assignment_id":str(aid),"period_length":1,"tag":None},
            {"class_name":"C2","subject_name":"S2","teacher_name":"T1","room_name":"R2","day":"Mon","slot":1,"assignment_id":str(data.teacher_assignments[1].id),"period_length":1,"tag":None},
        ], violations=[], break_slots=[])
        errs = check_merged_hard_conflicts(data, resp)
        self.assertTrue(any("teacher conflict" in e for e in errs))

    def test_check_merged_hard_conflicts_catches_room_capacity(self):
        r = RoomInput(name="R", constraints=RoomConstraints(capacity=1))
        c1, c2 = ClassInput(name="C1", room_id=r.id), ClassInput(name="C2", room_id=r.id)
        t1 = TeacherInput(name="T1", constraints=TeacherConstraints(max_per_day=1,max_per_week=1,max_consecutive=1))
        t2 = TeacherInput(name="T2", constraints=TeacherConstraints(max_per_day=1,max_per_week=1,max_consecutive=1))
        s = SubjectInput(name="S", constraints=SubjectConstraints(max_per_day=1,max_per_week=1,min_per_week=1,max_consecutive=1))
        a1 = TeacherAssignmentInput(class_id=c1.id, teacher_id=t1.id, subject_id=s.id)
        a2 = TeacherAssignmentInput(class_id=c2.id, teacher_id=t2.id, subject_id=s.id)
        data = TimeTableGenerationInput(project=ProjectInput(name="P", slots=1, days=[WeekDay.Mon]), rooms=[r], classes=[c1,c2], teachers=[t1,t2], subjects=[s], teacher_assignments=[a1,a2])
        resp = GeneratedResponse(success=True, entries=[
            {"class_name":"C1","subject_name":"S","teacher_name":"T1","room_name":"R","day":"Mon","slot":1,"assignment_id":str(a1.id),"period_length":1,"tag":None},
            {"class_name":"C2","subject_name":"S","teacher_name":"T2","room_name":"R","day":"Mon","slot":1,"assignment_id":str(a2.id),"period_length":1,"tag":None},
        ], violations=[], break_slots=[])
        errs = check_merged_hard_conflicts(data, resp)
        self.assertTrue(any("room capacity" in e for e in errs))


if __name__ == "__main__":
    unittest.main()


class HintAndMergeEdgeCases(unittest.TestCase):
    def test_partitioned_solve_respects_hint(self):
        data = make_pair()
        base = generate(data, time_limit_sec=8, workers=1, seed=1, portfolio=False)
        self.assertTrue(base.success)
        hinted = generate(data, time_limit_sec=8, workers=1, seed=2, portfolio=True, hint=base)
        self.assertTrue(hinted.success)
        self.assertEqual(hard_ok(data, hinted), [])

    def test_merge_empty(self):
        m = merge_responses([], [4])
        self.assertTrue(m.success)
        self.assertEqual(m.entries, [])
        self.assertEqual(m.break_slots, [4])

    def test_check_merged_ignores_unsuccessful(self):
        data = make_pair()
        resp = GeneratedResponse(success=False, entries=[], violations=[{"error_msg":"x","val":1}], break_slots=[])
        self.assertEqual(check_merged_hard_conflicts(data, resp), [])
