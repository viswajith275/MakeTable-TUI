import threading
import unittest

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
from maketable.partition import (
    check_merged_hard_conflicts,
    find_independent_partitions,
    merge_responses,
    response_score,
)
from testing.mock_data_generator import generate as gen_mock


def check_hard_invariants(data, resp):
    if not resp.success:
        return
    breaks = set(data.project.break_slots)
    t_unavail = {
        t.name: {(u.day.value, u.slot) for u in t.constraints.unavailable_slots}
        for t in data.teachers
    }
    cap = {r.name: r.constraints.capacity for r in data.rooms}

    parent = {a.id: a.id for a in data.teacher_assignments}
    def find(u):
        while parent[u] != u:
            parent[u] = parent[parent[u]]
            u = parent[u]
        return u
    for a in data.teacher_assignments:
        for o in a.constraints.co_schedule_with:
            if o in parent:
                ra, rb = find(a.id), find(o)
                if ra != rb:
                    parent[rb] = ra
    ag = {a.id: find(a.id) for a in data.teacher_assignments}

    teacher = {}
    cls = {}
    room = {}
    for e in resp.entries:
        assert 1 <= e.slot <= data.project.slots
        assert e.slot not in breaks
        assert (e.day.value, e.slot) not in t_unavail.get(e.teacher_name, set())
        gid = ag.get(e.assignment_id, e.assignment_id)
        tk = (e.teacher_name, e.day.value, e.slot)
        ck = (e.class_name, e.day.value, e.slot)
        rk = (e.room_name, e.day.value, e.slot)
        assert teacher.get(tk, gid) == gid, f"teacher conflict {tk}"
        teacher[tk] = gid
        assert cls.get(ck, gid) == gid, f"class conflict {ck}"
        cls[ck] = gid
        room.setdefault(rk, set()).add(e.class_name)
    for rk, names in room.items():
        assert len(names) <= cap.get(rk[0], 1), f"room over cap {rk}"


class PortfolioPartitionPressureTests(unittest.TestCase):
    def test_portfolio_and_non_portfolio_both_feasible_on_easy_inputs(self):
        for seed in range(1, 8):
            data = TimeTableGenerationInput(**gen_mock(num_classes=4, preset="school", seed=seed))
            a = generate(data, time_limit_sec=8, workers=2, seed=seed, portfolio=False)
            b = generate(data, time_limit_sec=8, workers=2, seed=seed, portfolio=True)
            self.assertTrue(a.success)
            self.assertTrue(b.success)
            check_hard_invariants(data, a)
            check_hard_invariants(data, b)
            subject_min = {s.id: s.constraints.min_per_week for s in data.subjects}
            required = sum(subject_min[a.subject_id] for a in data.teacher_assignments)
            self.assertGreaterEqual(len(a.entries), required)
            self.assertGreaterEqual(len(b.entries), required)

    def test_partitioned_independent_matches_nonpartition_feasibility(self):
        # Two disconnected blocks, no shared resources.
        rooms = []; classes = []; teachers = []; subjects = []; assignments = []
        for i in range(3):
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
        parts = find_independent_partitions(data)
        self.assertEqual(len(parts), 3)
        r1 = generate(data, time_limit_sec=6, workers=1, seed=1, portfolio=False)
        r2 = generate(data, time_limit_sec=6, workers=3, seed=1, portfolio=True)
        self.assertTrue(r1.success)
        self.assertTrue(r2.success)
        self.assertEqual(len(r1.entries), len(r2.entries))
        check_hard_invariants(data, r2)
        self.assertEqual(check_merged_hard_conflicts(data, r2), [])

    def test_shared_room_prevents_partition(self):
        r = RoomInput(name="R")
        c1 = ClassInput(name="C1", room_id=r.id)
        c2 = ClassInput(name="C2", room_id=r.id)
        t1 = TeacherInput(name="T1", constraints=TeacherConstraints(max_per_day=2, max_per_week=4, max_consecutive=2))
        t2 = TeacherInput(name="T2", constraints=TeacherConstraints(max_per_day=2, max_per_week=4, max_consecutive=2))
        s = SubjectInput(name="S", constraints=SubjectConstraints(max_per_day=1, max_per_week=1, min_per_week=1, max_consecutive=1))
        a1 = TeacherAssignmentInput(class_id=c1.id, teacher_id=t1.id, subject_id=s.id)
        a2 = TeacherAssignmentInput(class_id=c2.id, teacher_id=t2.id, subject_id=s.id)
        data = TimeTableGenerationInput(project=ProjectInput(name="P", slots=2, days=[WeekDay.Mon, WeekDay.Tue]), rooms=[r], classes=[c1, c2], teachers=[t1, t2], subjects=[s], teacher_assignments=[a1, a2])
        self.assertEqual(len(find_independent_partitions(data)), 1)

    def test_shared_teacher_prevents_partition(self):
        r1, r2 = RoomInput(name="R1"), RoomInput(name="R2")
        c1, c2 = ClassInput(name="C1", room_id=r1.id), ClassInput(name="C2", room_id=r2.id)
        t = TeacherInput(name="T", constraints=TeacherConstraints(max_per_day=2, max_per_week=4, max_consecutive=2))
        s = SubjectInput(name="S", constraints=SubjectConstraints(max_per_day=1, max_per_week=1, min_per_week=1, max_consecutive=1))
        a1 = TeacherAssignmentInput(class_id=c1.id, teacher_id=t.id, subject_id=s.id)
        a2 = TeacherAssignmentInput(class_id=c2.id, teacher_id=t.id, subject_id=s.id)
        data = TimeTableGenerationInput(project=ProjectInput(name="P", slots=2, days=[WeekDay.Mon, WeekDay.Tue]), rooms=[r1, r2], classes=[c1, c2], teachers=[t], subjects=[s], teacher_assignments=[a1, a2])
        self.assertEqual(len(find_independent_partitions(data)), 1)

    def test_target_room_couples_partition(self):
        r1, r2, lab = RoomInput(name="R1"), RoomInput(name="R2"), RoomInput(name="Lab", is_lab=True)
        c1, c2 = ClassInput(name="C1", room_id=r1.id), ClassInput(name="C2", room_id=r2.id)
        t1 = TeacherInput(name="T1", constraints=TeacherConstraints(max_per_day=2, max_per_week=4, max_consecutive=2))
        t2 = TeacherInput(name="T2", constraints=TeacherConstraints(max_per_day=2, max_per_week=4, max_consecutive=2))
        s = SubjectInput(name="S", constraints=SubjectConstraints(max_per_day=1, max_per_week=1, min_per_week=1, max_consecutive=1))
        a1 = TeacherAssignmentInput(class_id=c1.id, teacher_id=t1.id, subject_id=s.id, target_room_id=lab.id)
        a2 = TeacherAssignmentInput(class_id=c2.id, teacher_id=t2.id, subject_id=s.id, target_room_id=lab.id)
        data = TimeTableGenerationInput(project=ProjectInput(name="P", slots=2, days=[WeekDay.Mon, WeekDay.Tue]), rooms=[r1, r2, lab], classes=[c1, c2], teachers=[t1, t2], subjects=[s], teacher_assignments=[a1, a2])
        self.assertEqual(len(find_independent_partitions(data)), 1)

    def test_co_schedule_couples_partition(self):
        r1, r2 = RoomInput(name="R1"), RoomInput(name="R2")
        c1, c2 = ClassInput(name="C1", room_id=r1.id), ClassInput(name="C2", room_id=r2.id)
        t1 = TeacherInput(name="T1", constraints=TeacherConstraints(max_per_day=2, max_per_week=4, max_consecutive=2))
        t2 = TeacherInput(name="T2", constraints=TeacherConstraints(max_per_day=2, max_per_week=4, max_consecutive=2))
        s = SubjectInput(name="S", constraints=SubjectConstraints(max_per_day=1, max_per_week=1, min_per_week=1, max_consecutive=1))
        a1 = TeacherAssignmentInput(class_id=c1.id, teacher_id=t1.id, subject_id=s.id)
        a2 = TeacherAssignmentInput(class_id=c2.id, teacher_id=t2.id, subject_id=s.id, constraints=TeacherAssignmentConstraint(co_schedule_with=[a1.id]))
        a1.constraints.co_schedule_with = [a2.id]
        data = TimeTableGenerationInput(project=ProjectInput(name="P", slots=2, days=[WeekDay.Mon, WeekDay.Tue]), rooms=[r1, r2], classes=[c1, c2], teachers=[t1, t2], subjects=[s], teacher_assignments=[a1, a2])
        self.assertEqual(len(find_independent_partitions(data)), 1)

    def test_portfolio_cancel_event_respected(self):
        data = TimeTableGenerationInput(**gen_mock(num_classes=12, preset="college", seed=1))
        ev = threading.Event()
        ev.set()
        resp = generate(data, time_limit_sec=10, workers=4, seed=1, portfolio=True, cancel_event=ev)
        self.assertFalse(resp.success)

    def test_portfolio_does_not_mutate_caller_cancel_on_early_stop(self):
        data = TimeTableGenerationInput(**gen_mock(num_classes=2, preset="school", seed=1))
        ev = threading.Event()
        resp = generate(data, time_limit_sec=8, workers=4, seed=1, portfolio=True, cancel_event=ev)
        self.assertTrue(resp.success)
        self.assertFalse(ev.is_set())

    def test_fast_mode_no_portfolio_regression(self):
        data = TimeTableGenerationInput(**gen_mock(num_classes=4, preset="school", seed=3))
        resp = generate(data, fast=True, workers=4, seed=1, portfolio=True)
        self.assertIsInstance(resp.success, bool)
        check_hard_invariants(data, resp)

    def test_merge_conflict_detection(self):
        r = RoomInput(name="R")
        c = ClassInput(name="C", room_id=r.id)
        t = TeacherInput(name="T", constraints=TeacherConstraints(max_per_day=2, max_per_week=2, max_consecutive=2))
        s = SubjectInput(name="S", constraints=SubjectConstraints(max_per_day=1, max_per_week=1, min_per_week=1, max_consecutive=1))
        a = TeacherAssignmentInput(class_id=c.id, teacher_id=t.id, subject_id=s.id)
        data = TimeTableGenerationInput(project=ProjectInput(name="P", slots=2, days=[WeekDay.Mon]), rooms=[r], classes=[c], teachers=[t], subjects=[s], teacher_assignments=[a])
        resp = GeneratedResponse(success=True, entries=[
            {"class_name":"C","subject_name":"S","teacher_name":"T","room_name":"R","day":"Mon","slot":1,"assignment_id":str(a.id),"period_length":1,"tag":None},
            {"class_name":"C","subject_name":"S","teacher_name":"T","room_name":"R","day":"Mon","slot":1,"assignment_id":str(a.id),"period_length":1,"tag":None},
        ], violations=[], break_slots=[])
        conflicts = check_merged_hard_conflicts(data, resp)
        self.assertTrue(any("class conflict" in c or "teacher conflict" in c for c in conflicts))

    def test_portfolio_deterministic_single_worker(self):
        data = TimeTableGenerationInput(**gen_mock(num_classes=4, preset="school", seed=2))
        r1 = generate(data, time_limit_sec=5, workers=1, seed=99, portfolio=False)
        r2 = generate(data, time_limit_sec=5, workers=1, seed=99, portfolio=False)
        self.assertEqual([(e.day,e.slot,e.class_name,e.subject_name) for e in r1.entries], [(e.day,e.slot,e.class_name,e.subject_name) for e in r2.entries])

    def test_random_partitioned_no_hard_conflicts(self):
        # Construct explicit independent components from mock generator pieces.
        for seed in range(1, 6):
            a = TimeTableGenerationInput(**gen_mock(num_classes=2, preset="school", seed=seed))
            b = TimeTableGenerationInput(**gen_mock(num_classes=2, preset="school", seed=seed + 100))
            # Remap b IDs/names to avoid collisions
            idmap = {}
            for coll in [b.rooms, b.classes, b.teachers, b.subjects]:
                for obj in coll:
                    old = obj.id
                    obj.id = __import__('uuid').uuid4()
                    idmap[old] = obj.id
                    obj.name = obj.name + "_b"
            for obj in b.teacher_assignments:
                old = obj.id
                obj.id = __import__('uuid').uuid4()
                idmap[old] = obj.id
            for c in b.classes:
                c.room_id = idmap[c.room_id]
            for ta in b.teacher_assignments:
                ta.class_id = idmap[ta.class_id]
                ta.teacher_id = idmap[ta.teacher_id]
                ta.subject_id = idmap[ta.subject_id]
                ta.target_room_id = idmap.get(ta.target_room_id)
                ta.constraints.co_schedule_with = [idmap[x] for x in ta.constraints.co_schedule_with if x in idmap]
            merged = TimeTableGenerationInput(
                project=a.project.model_copy(deep=True),
                rooms=a.rooms + b.rooms,
                classes=a.classes + b.classes,
                teachers=a.teachers + b.teachers,
                subjects=a.subjects + b.subjects,
                teacher_assignments=a.teacher_assignments + b.teacher_assignments,
            )
            parts = find_independent_partitions(merged)
            self.assertGreaterEqual(len(parts), 2)
            resp = generate(merged, time_limit_sec=10, workers=2, seed=seed, portfolio=True)
            check_hard_invariants(merged, resp)
            self.assertEqual(check_merged_hard_conflicts(merged, resp), [])

    def test_response_score_prefers_success(self):
        a = GeneratedResponse(success=False, entries=[], violations=[{"error_msg":"x","val":1}], break_slots=[])
        b = GeneratedResponse(success=True, entries=[], violations=[{"error_msg":"x","val":100}], break_slots=[])
        self.assertLess(response_score(b), response_score(a))


if __name__ == "__main__":
    unittest.main()
