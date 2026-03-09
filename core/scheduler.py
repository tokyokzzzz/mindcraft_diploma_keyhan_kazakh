"""
MindCraft — Intelligent Task Scheduling Core
============================================
Priority-Weighted Greedy Constraint-Satisfied Scheduler.

Mathematical model:
  T  = set of tasks {t1, t2, ..., tn}
  di = duration of task ti (total hours)
  pi = priority/urgency weight of task ti
  Di = deadline of task ti
  si = computed start time of each Pomodoro session
  P  = 25 min  (Pomodoro work interval)
  R  = 5  min  (short break)
  LB = 20 min  (long break after every 4 Pomodoros)

Scoring function:
  Score(slot) = α·TimePreference(slot)
              + β·UrgencyWeight(task)
              + γ·LoadBalance(day)
              + δ·DeadlineProximity(task)

Weights:
  α = 0.30  β = 0.30  γ = 0.20  δ = 0.20
"""

from dataclasses import dataclass
from datetime import date, time, timedelta
from enum import Enum
from typing import Optional, List, Dict, Tuple
import math


# ─────────────────────────────────────────────
# Constants
# ─────────────────────────────────────────────
POMODORO_MINUTES = 25
SHORT_BREAK = 5
LONG_BREAK = 20
SESSIONS_BEFORE_LB = 4

ALPHA = 0.30
BETA  = 0.30
GAMMA = 0.20
DELTA = 0.20


# ─────────────────────────────────────────────
# Enums
# ─────────────────────────────────────────────
class Urgency(Enum):
    LOW    = "low"
    MEDIUM = "medium"
    HIGH   = "high"


class TimePreference(Enum):
    MORNING   = "morning"    # 06:00–12:00
    AFTERNOON = "afternoon"  # 12:00–18:00
    EVENING   = "evening"    # 18:00–22:00


class DayFilter(Enum):
    ALL      = "all"
    ODD      = "odd"
    EVEN     = "even"
    SPECIFIC = "specific"


# ─────────────────────────────────────────────
# Data classes
# ─────────────────────────────────────────────
@dataclass
class BlockedWindow:
    """
    Recurring time window in which the user is unavailable.
    weekday: 0=Monday … 6=Sunday, None = every day.
    """
    label: str
    weekday: Optional[int]
    start: time
    end: time


@dataclass
class Task:
    """
    One user-defined task/goal.

    Thesis mapping:
      total_hours -> di
      urgency     -> pi
      deadline    -> Di
    """
    id: int
    title: str
    total_hours: float
    urgency: Urgency
    deadline: date
    start_date: date
    day_filter: DayFilter
    allowed_weekdays: List[int]
    preferred: List[TimePreference]
    daily_cap: float

    @property
    def total_sessions(self) -> int:
        return math.ceil((self.total_hours * 60) / POMODORO_MINUTES)

    @property
    def max_sessions_per_day(self) -> int:
        return max(1, math.floor((self.daily_cap * 60) / POMODORO_MINUTES))

    @property
    def urgency_weight(self) -> float:
        return {Urgency.LOW: 0.3, Urgency.MEDIUM: 0.6, Urgency.HIGH: 1.0}[self.urgency]

    @property
    def total_available_days(self) -> int:
        return max((self.deadline - self.start_date).days + 1, 1)


@dataclass
class SchedulerSession:
    """One scheduled work block produced by the algorithm."""
    task_id: int
    task_title: str
    date: date
    start_time: time
    end_time: time
    session_index: int
    is_completed: bool = False


@dataclass
class ScheduleResult:
    sessions: List[SchedulerSession]
    unscheduled_count: int
    warnings: List[str]


# ─────────────────────────────────────────────
# Helper functions
# ─────────────────────────────────────────────
def time_to_minutes(t: time) -> int:
    return t.hour * 60 + t.minute


def minutes_to_time(m: int) -> time:
    return time(m // 60, m % 60)


def overlaps(start1: int, end1: int, start2: int, end2: int) -> bool:
    return start1 < end2 and end1 > start2


def time_preference_score(slot_start: time, preferences: List[TimePreference]) -> float:
    """
    Returns 1.0 if slot is in a preferred window, 0.5 if adjacent, 0.1 if opposite.
    """
    h = slot_start.hour
    window_ranges = [
        (TimePreference.MORNING,   6, 12),
        (TimePreference.AFTERNOON, 12, 18),
        (TimePreference.EVENING,   18, 22),
    ]
    order = [TimePreference.MORNING, TimePreference.AFTERNOON, TimePreference.EVENING]

    slot_window_idx = None
    for i, (_, start_h, end_h) in enumerate(window_ranges):
        if start_h <= h < end_h:
            slot_window_idx = i
            break

    if slot_window_idx is None:
        return 0.0

    best = 0.0
    for pref in preferences:
        pref_idx = order.index(pref)
        distance = abs(slot_window_idx - pref_idx)
        score = {0: 1.0, 1: 0.5, 2: 0.1}[distance]
        best = max(best, score)
    return best


def deadline_proximity_score(task: Task, current_date: date) -> float:
    """Increases as deadline approaches."""
    days_left = (task.deadline - current_date).days
    ratio = days_left / task.total_available_days
    return max(0.0, min(1.0, 1.0 - ratio))


def load_balance_score(sessions_today: int, max_today: int) -> float:
    """Encourages even distribution across days."""
    if max_today <= 0:
        return 0.0
    return max(0.0, 1.0 - (sessions_today / max_today))


def is_blocked(slot_start: int, slot_end: int, blocked: List[BlockedWindow], weekday: int) -> bool:
    """Hard constraint check against recurring blocked windows."""
    for bw in blocked:
        if bw.weekday is not None and bw.weekday != weekday:
            continue
        bw_start = time_to_minutes(bw.start)
        bw_end   = time_to_minutes(bw.end)
        if overlaps(slot_start, slot_end, bw_start, bw_end):
            return True
    return False


def day_is_eligible(d: date, task: Task) -> bool:
    if d < task.start_date or d > task.deadline:
        return False
    if task.day_filter == DayFilter.ALL:
        return True
    if task.day_filter == DayFilter.ODD:
        return d.day % 2 == 1
    if task.day_filter == DayFilter.EVEN:
        return d.day % 2 == 0
    if task.day_filter == DayFilter.SPECIFIC:
        return d.weekday() in task.allowed_weekdays
    return True


# ─────────────────────────────────────────────
# Core Scheduler
# ─────────────────────────────────────────────
class MindCraftScheduler:
    """
    Priority-Weighted Greedy Constraint-Satisfied Scheduler.

    Algorithm:
      1. Sort tasks by urgency DESC then deadline ASC
      2. Split each task into Pomodoro sessions
      3. For each task, scan eligible days from start_date to deadline
      4. Generate valid candidate slots using hard constraints
      5. Score every candidate slot
      6. Greedily assign the highest-scoring slot
      7. Add short/long breaks as blocked intervals
    """

    def __init__(
        self,
        tasks: List[Task],
        blocked_windows: List[BlockedWindow],
        day_start: time = time(6, 0),
        day_end: time = time(22, 0),
        slot_step_minutes: int = 5,
    ):
        self.tasks = tasks
        self.blocked_windows = blocked_windows
        self.day_start_min = time_to_minutes(day_start)
        self.day_end_min   = time_to_minutes(day_end)
        self.slot_step_minutes = slot_step_minutes

        # date -> list[(start_min, end_min, kind)]
        self.day_intervals: Dict[date, List[Tuple[int, int, str]]] = {}
        # date -> {task_id: count}
        self.occupied: Dict[date, Dict[int, int]] = {}
        # total work sessions on each day (across all tasks)
        self.day_session_count: Dict[date, int] = {}

    def generate(self) -> ScheduleResult:
        sessions: List[SchedulerSession] = []
        warnings: List[str] = []
        unscheduled = 0

        sorted_tasks = sorted(self.tasks, key=lambda t: (-t.urgency_weight, t.deadline))

        for task in sorted_tasks:
            placed   = 0
            needed   = task.total_sessions
            cur_date = task.start_date

            while placed < needed and cur_date <= task.deadline:
                if not day_is_eligible(cur_date, task):
                    cur_date += timedelta(days=1)
                    continue

                day_task_count = self.occupied.get(cur_date, {}).get(task.id, 0)
                if day_task_count >= task.max_sessions_per_day:
                    cur_date += timedelta(days=1)
                    continue

                candidates = self._get_candidate_slots(cur_date, task)
                if not candidates:
                    cur_date += timedelta(days=1)
                    continue

                best_slot = max(
                    candidates,
                    key=lambda s: self._score(s, task, cur_date, day_task_count),
                )

                work_start = best_slot
                work_end   = best_slot + POMODORO_MINUTES
                session_index = self.day_session_count.get(cur_date, 0) + 1

                sessions.append(SchedulerSession(
                    task_id=task.id,
                    task_title=task.title,
                    date=cur_date,
                    start_time=minutes_to_time(work_start),
                    end_time=minutes_to_time(work_end),
                    session_index=session_index,
                ))

                self._add_interval(cur_date, work_start, work_end, "session")

                if cur_date not in self.occupied:
                    self.occupied[cur_date] = {}
                self.occupied[cur_date][task.id] = day_task_count + 1
                self.day_session_count[cur_date] = session_index

                # Add break as a blocked interval
                break_duration = (
                    LONG_BREAK if session_index % SESSIONS_BEFORE_LB == 0 else SHORT_BREAK
                )
                break_end = work_end + break_duration
                if break_end <= self.day_end_min:
                    self._add_interval(cur_date, work_end, break_end, "break")

                placed += 1

                if self.occupied[cur_date][task.id] >= task.max_sessions_per_day:
                    cur_date += timedelta(days=1)

            if placed < needed:
                shortfall = needed - placed
                unscheduled += shortfall
                warnings.append(
                    f"'{task.title}': scheduled {placed}/{needed} sessions "
                    f"before deadline {task.deadline}. "
                    f"{shortfall} session(s) could not be placed."
                )

        sessions.sort(key=lambda s: (s.date, s.start_time))
        return ScheduleResult(sessions=sessions, unscheduled_count=unscheduled, warnings=warnings)

    def _add_interval(self, d: date, start: int, end: int, kind: str) -> None:
        if d not in self.day_intervals:
            self.day_intervals[d] = []
        self.day_intervals[d].append((start, end, kind))
        self.day_intervals[d].sort(key=lambda x: x[0])

    def _is_occupied(self, d: date, start: int, end: int) -> bool:
        for s, e, _ in self.day_intervals.get(d, []):
            if overlaps(start, end, s, e):
                return True
        return False

    def _get_candidate_slots(self, d: date, task: Task) -> List[int]:
        candidates: List[int] = []
        weekday = d.weekday()
        minute  = self.day_start_min

        while minute + POMODORO_MINUTES <= self.day_end_min:
            slot_end = minute + POMODORO_MINUTES
            if not is_blocked(minute, slot_end, self.blocked_windows, weekday):
                if not self._is_occupied(d, minute, slot_end):
                    candidates.append(minute)
            minute += self.slot_step_minutes

        return candidates

    def _score(self, slot_start: int, task: Task, d: date, sessions_today: int) -> float:
        """Score = α·TP + β·UW + γ·LB + δ·DP"""
        slot_time = minutes_to_time(slot_start)
        tp = time_preference_score(slot_time, task.preferred)
        uw = task.urgency_weight
        lb = load_balance_score(sessions_today, task.max_sessions_per_day)
        dp = deadline_proximity_score(task, d)
        return (ALPHA * tp) + (BETA * uw) + (GAMMA * lb) + (DELTA * dp)


# ─────────────────────────────────────────────
# MindCraft adapter functions
# ─────────────────────────────────────────────

# Map our day codes to Python weekday integers (Monday=0 … Sunday=6)
DAY_CODE_TO_INT = {
    'mon': 0, 'tue': 1, 'wed': 2, 'thu': 3,
    'fri': 4, 'sat': 5, 'sun': 6,
}


def flexible_task_to_scheduler_task(db_task) -> Task:
    """
    Convert a FlexibleTask Django model instance into a scheduler Task.

    Field mapping:
      preferred_times (str: 'any'|'morning'|'afternoon'|'evening')
        → List[TimePreference]
      allowed_weekdays (str: 'mon,wed,fri' or '')
        → DayFilter + List[int]
    """
    from datetime import date as date_cls

    # preferred_times: single string → list
    pref = db_task.preferred_times or 'any'
    if pref == 'any':
        preferred = [TimePreference.MORNING, TimePreference.AFTERNOON, TimePreference.EVENING]
    else:
        try:
            preferred = [TimePreference(pref)]
        except ValueError:
            preferred = [TimePreference.MORNING, TimePreference.AFTERNOON, TimePreference.EVENING]

    # allowed_weekdays: 'mon,wed' → [0, 2], derive day_filter
    raw_days = db_task.allowed_weekdays or ''
    if raw_days.strip():
        allowed_ints = [
            DAY_CODE_TO_INT[d]
            for d in (c.strip() for c in raw_days.split(','))
            if d in DAY_CODE_TO_INT
        ]
        day_filter = DayFilter.SPECIFIC if allowed_ints else DayFilter.ALL
    else:
        allowed_ints = []
        day_filter = DayFilter.ALL

    start = db_task.start_date or date_cls.today()

    return Task(
        id=db_task.id,
        title=db_task.title,
        total_hours=float(db_task.total_hours),
        urgency=Urgency(db_task.urgency),
        deadline=db_task.deadline,
        start_date=start,
        day_filter=day_filter,
        allowed_weekdays=allowed_ints,
        preferred=preferred,
        daily_cap=float(db_task.daily_cap_hours),
    )


def fixed_tasks_to_blocked_windows(fixed_tasks) -> List[BlockedWindow]:
    """
    Convert a FixedTask queryset into a list of BlockedWindow objects.
    Each FixedTask can repeat on multiple weekdays, so one task may
    produce multiple BlockedWindow entries.
    """
    blocked = []
    for ft in fixed_tasks:
        for day_code in ft.get_weekdays_list():
            weekday_int = DAY_CODE_TO_INT.get(day_code)
            if weekday_int is None:
                continue
            blocked.append(BlockedWindow(
                label=ft.title,
                weekday=weekday_int,
                start=ft.start_time,
                end=ft.end_time,
            ))
    return blocked
