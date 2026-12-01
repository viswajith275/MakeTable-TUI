import re
import unittest

from maketable import TimeTableGenerationInput, generate
from testing.mock_data_generator import generate as gen_mock


def _actual_violation_keys(data, resp):
    keys = set()
    days = [d.value for d in data.project.days]
    entries = resp.entries

    def slots_of(pred):
        return {(e.day.value, e.slot) for e in entries if pred(e)}

    for teacher in data.teachers:
        c = teacher.constraints
        all_slots = slots_of(lambda e, t=teacher: e.teacher_name == t.name)
        if len(all_slots) > c.max_per_week:
            keys.add(("tweek", teacher.name))
        for day in days:
            ds = {s for d, s in all_slots if d == day}
            if len(ds) > c.max_per_day:
                keys.add(("tday", teacher.name))
            run = best = 0
            prev = None
            for s in sorted(ds):
                run = run + 1 if prev is not None and s == prev + 1 else 1
                best = max(best, run)
                prev = s
            if best > c.max_consecutive:
                keys.add(("tcons", teacher.name))
        if c.max_days_per_week is not None and len({d for d, _ in all_slots}) > c.max_days_per_week:
            keys.add(("tdays", teacher.name))
        for u in c.avoid_slots:
            if (u.day.value, u.slot) in all_slots:
                keys.add(("tavoid", teacher.name, u.day.value, u.slot))

    pairs = {(a.class_id, a.subject_id) for a in data.teacher_assignments}
    for cls in data.classes:
        for subj in data.subjects:
            if (cls.id, subj.id) not in pairs:
                continue
            sc = subj.constraints
            sub_slots = slots_of(
                lambda e, c=cls, s=subj: e.class_name == c.name and e.subject_name == s.name
            )
            if len(sub_slots) > sc.max_per_week:
                keys.add(("sweekmax", cls.name, subj.name))
            if len(sub_slots) < sc.min_per_week:
                keys.add(("sweekmin", cls.name, subj.name))
            for day in days:
                ds = {sl for d, sl in sub_slots if d == day}
                if len(ds) > sc.max_per_day:
                    keys.add(("sdaymax", cls.name, subj.name))
                if len(ds) < sc.min_per_day:
                    keys.add(("sdaymin", cls.name, subj.name))
                run = best = 0
                prev = None
                for sl in sorted(ds):
                    run = run + 1 if prev is not None and sl == prev + 1 else 1
                    best = max(best, run)
                    prev = sl
                if best > sc.max_consecutive:
                    keys.add(("scons", cls.name, subj.name))
            for f in sc.fixed_slots:
                if (f.day.value, f.slot) not in sub_slots:
                    keys.add(("sfixed", cls.name, subj.name))
    return keys


def _reported_violation_keys(resp):
    keys = set()
    for v in resp.violations:
        m = v.error_msg
        if m.startswith("Max daily classes exceeded for "):
            keys.add(("tday", m[len("Max daily classes exceeded for "):].split(" (limit")[0]))
        elif m.startswith("Max weekly classes exceeded for "):
            keys.add(("tweek", m[len("Max weekly classes exceeded for "):].split(" (limit")[0]))
        elif m.startswith("Max consecutive classes exceeded for "):
            keys.add(("tcons", m[len("Max consecutive classes exceeded for "):].split(" (limit")[0]))
        elif m.startswith("Max working days exceeded for "):
            keys.add(("tdays", m[len("Max working days exceeded for "):].split(" (limit")[0]))
        elif ": Assigned during avoided slot (" in m:
            t = m.split(": Assigned")[0]
            ds = re.search(r"\((\w+) Slot (\d+)\)", m)
            keys.add(("tavoid", t, ds.group(1), int(ds.group(2))))
        elif m.startswith("First slot required on "):
            keys.add(("first",))
        elif ": Max daily classes exceeded for " in m:
            c, rest = m.split(": Max daily classes exceeded for ", 1)
            keys.add(("sdaymax", c, rest.split(" (limit")[0]))
        elif ": Min daily classes didn't meet for " in m:
            c, rest = m.split(": Min daily classes didn't meet for ", 1)
            keys.add(("sdaymin", c, rest.split(" (required")[0]))
        elif ": Max weekly classes exceeded for " in m:
            c, rest = m.split(": Max weekly classes exceeded for ", 1)
            keys.add(("sweekmax", c, rest.split(" (limit")[0]))
        elif ": Min weekly classes didn't meet for " in m:
            c, rest = m.split(": Min weekly classes didn't meet for ", 1)
            keys.add(("sweekmin", c, rest.split(" (required")[0]))
        elif ": Max consecutive classes exceeded for " in m:
            c, rest = m.split(": Max consecutive classes exceeded for ", 1)
            keys.add(("scons", c, rest.split(" (limit")[0]))
        elif ": Fixed slot " in m:
            c, rest = m.split(": Fixed slot ", 1)
            subj = rest.split(" for ", 1)[1]
            keys.add(("sfixed", c, subj))
        else:
            keys.add(("unknown", m))
    return keys


class ViolationReportTests(unittest.TestCase):
    def test_reported_violations_match_actual_timetable(self):
        # Budgets are hard caps, not targets: a single worker stops on patience once
        # it has a timetable. The college cases fall back to the soft model, which
        # needs a while to find a legal packing on a slow machine, so they get
        # several times the local solve time. The school case succeeds in the hard
        # phase within a second and only needs a budget to optimize against.
        for preset, n, seed, budget in [
            ("college", 12, 1, 45),
            ("college", 20, 1, 90),
            ("school", 10, 2, 10),
        ]:
            with self.subTest(preset=preset, n=n, seed=seed):
                data = TimeTableGenerationInput(**gen_mock(num_classes=n, preset=preset, seed=seed))
                resp = generate(data, time_limit_sec=budget, workers=1, patience=5)
                self.assertTrue(resp.success, resp.violations)
                actual = _actual_violation_keys(data, resp)
                reported = _reported_violation_keys(resp)
                self.assertEqual(actual - {("first",)}, reported - {("first",)})


if __name__ == "__main__":
    unittest.main()
