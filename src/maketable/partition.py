"""Partitioning and portfolio helpers for timetable solving.

Independent components are detected from real resource coupling edges only:
shared teacher, shared class, shared effective room, or co-scheduling.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from uuid import UUID

from .models import GeneratedResponse, TimeTableGenerationInput, ViolationOut


@dataclass(frozen=True)
class Partition:
    data: TimeTableGenerationInput
    assignment_ids: frozenset[UUID]


class _DSU:
    def __init__(self, items: list[UUID]) -> None:
        self.parent = {i: i for i in items}
        self.rank = {i: 0 for i in items}

    def find(self, x: UUID) -> UUID:
        p = self.parent[x]
        while p != self.parent[p]:
            self.parent[p] = self.parent[self.parent[p]]
            p = self.parent[p]
        if self.parent[x] != p:
            self.parent[x] = p
        return p

    def union(self, a: UUID, b: UUID) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra == rb:
            return
        if self.rank[ra] < self.rank[rb]:
            ra, rb = rb, ra
        self.parent[rb] = ra
        if self.rank[ra] == self.rank[rb]:
            self.rank[ra] += 1


def find_independent_partitions(data: TimeTableGenerationInput) -> list[Partition]:
    """Split input into independent subproblems when no coupling edge crosses."""
    assignments = data.teacher_assignments
    if len(assignments) <= 1:
        return [Partition(data=data, assignment_ids=frozenset(a.id for a in assignments))]

    ids = [a.id for a in assignments]
    dsu = _DSU(ids)
    by_id = {a.id: a for a in assignments}
    class_room = {c.id: c.room_id for c in data.classes}

    # Co-schedule groups are explicit coupling.
    for a in assignments:
        for other in a.constraints.co_schedule_with:
            if other in by_id:
                dsu.union(a.id, other)

    # Shared teacher, class, or effective room couples assignments.
    by_teacher: dict[UUID, list[UUID]] = defaultdict(list)
    by_class: dict[UUID, list[UUID]] = defaultdict(list)
    by_room: dict[UUID, list[UUID]] = defaultdict(list)
    for a in assignments:
        by_teacher[a.teacher_id].append(a.id)
        by_class[a.class_id].append(a.id)
        room_id = a.target_room_id or class_room.get(a.class_id)
        if room_id is not None:
            by_room[room_id].append(a.id)

    for groups in (by_teacher, by_class, by_room):
        for group in groups.values():
            first = group[0]
            for other in group[1:]:
                dsu.union(first, other)

    components: dict[UUID, list[UUID]] = defaultdict(list)
    for aid in ids:
        components[dsu.find(aid)].append(aid)

    if len(components) == 1:
        return [Partition(data=data, assignment_ids=frozenset(ids))]

    # Preserve deterministic order by first assignment appearance.
    ordered_roots = []
    seen = set()
    for aid in ids:
        root = dsu.find(aid)
        if root not in seen:
            seen.add(root)
            ordered_roots.append(root)

    partitions: list[Partition] = []
    for root in ordered_roots:
        comp_ids = set(components[root])
        comp_assignments = [a for a in assignments if a.id in comp_ids]
        class_ids = {a.class_id for a in comp_assignments}
        teacher_ids = {a.teacher_id for a in comp_assignments}
        subject_ids = {a.subject_id for a in comp_assignments}
        room_ids = {
            (a.target_room_id or class_room[cid])
            for a in comp_assignments
            for cid in [a.class_id]
            if (a.target_room_id or class_room.get(cid)) is not None
        }
        # Include home rooms of selected classes even if no assignment targets them directly.
        for c in data.classes:
            if c.id in class_ids:
                room_ids.add(c.room_id)

        sub = TimeTableGenerationInput(
            project=data.project.model_copy(deep=True),
            rooms=[r.model_copy(deep=True) for r in data.rooms if r.id in room_ids],
            classes=[c.model_copy(deep=True) for c in data.classes if c.id in class_ids],
            teachers=[t.model_copy(deep=True) for t in data.teachers if t.id in teacher_ids],
            subjects=[s.model_copy(deep=True) for s in data.subjects if s.id in subject_ids],
            teacher_assignments=[a.model_copy(deep=True) for a in comp_assignments],
        )
        partitions.append(Partition(data=sub, assignment_ids=frozenset(comp_ids)))
    return partitions


def response_score(resp: GeneratedResponse) -> tuple:
    """Lower is better. Success dominates; then violation weight, then fewer entries as tie-breaker."""
    violation_weight = sum(v.val for v in resp.violations)
    # Prefer successful, lower violations, more scheduled entries.
    return (0 if resp.success else 1, violation_weight, -len(resp.entries))


def merge_responses(responses: list[GeneratedResponse], break_slots: list[int]) -> GeneratedResponse:
    if not responses:
        return GeneratedResponse(success=True, entries=[], violations=[], break_slots=break_slots)
    entries = []
    violations = []
    success = True
    for r in responses:
        entries.extend(r.entries)
        violations.extend(r.violations)
        success = success and r.success
    # Deduplicate identical violation messages by summing values.
    merged: dict[str, ViolationOut] = {}
    for v in violations:
        existing = merged.get(v.error_msg)
        if existing is None:
            merged[v.error_msg] = ViolationOut(error_msg=v.error_msg, val=v.val)
        else:
            existing.val += v.val
    return GeneratedResponse(
        success=success,
        entries=entries,
        violations=list(merged.values()),
        break_slots=break_slots,
    )


def check_merged_hard_conflicts(data: TimeTableGenerationInput, resp: GeneratedResponse) -> list[str]:
    """Global sanity check for merged partition results."""
    errors: list[str] = []
    if not resp.success:
        return errors
    breaks = set(data.project.break_slots)
    class_room = {c.id: c.room_id for c in data.classes}
    cap = {r.name: r.constraints.capacity for r in data.rooms}
    teacher_unavail = {t.name: {(u.day.value, u.slot) for u in t.constraints.unavailable_slots} for t in data.teachers}
    # co-schedule groups by assignment id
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

    seen_teacher: dict[tuple[str, str, int], UUID] = {}
    seen_class: dict[tuple[str, str, int], tuple[UUID, set[UUID]]] = {}
    seen_room: dict[tuple[str, str, int], set[str]] = {}
    for e in resp.entries:
        if e.slot in breaks or not (1 <= e.slot <= data.project.slots):
            errors.append(f"invalid/break slot: {e.class_name} {e.day.value}:{e.slot}")
        if (e.day.value, e.slot) in teacher_unavail.get(e.teacher_name, set()):
            errors.append(f"teacher unavailable: {e.teacher_name} {e.day.value}:{e.slot}")
        gid = ag.get(e.assignment_id, e.assignment_id)
        tk = (e.teacher_name, e.day.value, e.slot)
        ck = (e.class_name, e.day.value, e.slot)
        rk = (e.room_name, e.day.value, e.slot)
        if tk in seen_teacher:
            if seen_teacher[tk] != gid:
                errors.append(f"teacher conflict: {e.teacher_name} {e.day.value}:{e.slot}")
        else:
            seen_teacher[tk] = gid
        if ck in seen_class:
            prev_gid, prev_aids = seen_class[ck]
            if prev_gid != gid or e.assignment_id in prev_aids:
                errors.append(f"class conflict: {e.class_name} {e.day.value}:{e.slot}")
            prev_aids.add(e.assignment_id)
        else:
            seen_class[ck] = (gid, {e.assignment_id})
        seen_room.setdefault(rk, set()).add(e.class_name)
    for rk, classes in seen_room.items():
        if len(classes) > cap.get(rk[0], 1):
            errors.append(f"room capacity: {rk[0]} {rk[1]}:{rk[2]}")
    return errors
