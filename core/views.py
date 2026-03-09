import json
import math
from datetime import date as date_cls, timedelta, time as time_cls
from itertools import groupby

from django.db.models import Count

from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth import login, logout, authenticate
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.contrib import messages
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.http import require_POST

from .models import FixedTask, FlexibleTask, PomodoroSession, UserProfile
from .forms import RegisterForm, FixedTaskForm, FlexibleTaskForm, PomodoroSessionForm
from .scheduler import (
    MindCraftScheduler,
    flexible_task_to_scheduler_task,
    fixed_tasks_to_blocked_windows,
)


# ─── Terms of Service ────────────────────────────────────────────────────────

def terms(request):
    """Public terms of service / data usage page."""
    return render(request, 'core/terms.html')


# ─── Auth ────────────────────────────────────────────────────────────────────

def register_view(request):
    if request.user.is_authenticated:
        return redirect('dashboard')
    if request.method == 'POST':
        form = RegisterForm(request.POST)
        if form.is_valid():
            user = form.save()
            UserProfile.objects.create(user=user)
            login(request, user)
            messages.success(request, 'Account created successfully. Welcome!')
            return redirect('dashboard')
    else:
        form = RegisterForm()
    return render(request, 'registration/register.html', {'form': form})


def login_view(request):
    if request.user.is_authenticated:
        return redirect('dashboard')
    if request.method == 'POST':
        username = request.POST.get('username')
        password = request.POST.get('password')
        user = authenticate(request, username=username, password=password)
        if user:
            login(request, user)
            return redirect('dashboard')
        else:
            messages.error(request, 'Invalid username or password.')
    return render(request, 'registration/login.html')


def logout_view(request):
    logout(request)
    return redirect('login')


# ─── Dashboard ───────────────────────────────────────────────────────────────

@login_required
def dashboard(request):
    today = timezone.localdate()
    weekday_code = ['mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun'][today.weekday()]

    profile, _ = UserProfile.objects.get_or_create(user=request.user)

    # ── Today's scheduled Pomodoro sessions ──────────────────────────────────
    today_sessions = (
        PomodoroSession.objects
        .filter(user=request.user, date=today)
        .select_related('task')
        .order_by('start_time')
    )

    # Group by task so each task appears as one card on the dashboard
    task_groups = {}
    for s in today_sessions:
        key = s.task_id  # None for free sessions
        if key not in task_groups:
            task_groups[key] = {
                'task': s.task,
                'sessions': [],
                'total': 0,
                'done': 0,
            }
        task_groups[key]['sessions'].append(s)
        task_groups[key]['total'] += 1
        if s.completed:
            task_groups[key]['done'] += 1

    today_task_groups = list(task_groups.values())

    # ── Today's fixed tasks (filter by weekday) ──────────────────────────────
    all_fixed = FixedTask.objects.filter(user=request.user)
    today_fixed = [ft for ft in all_fixed if weekday_code in ft.get_weekdays_list()]

    # ── Summary numbers ───────────────────────────────────────────────────────
    total_today     = today_sessions.count()
    completed_today = today_sessions.filter(completed=True).count()
    remaining_today = total_today - completed_today

    context = {
        'profile': profile,
        'today': today,
        'today_task_groups': today_task_groups,
        'today_fixed': today_fixed,
        'total_today': total_today,
        'completed_today': completed_today,
        'remaining_today': remaining_today,
    }
    return render(request, 'core/dashboard.html', context)


# ─── Fixed Tasks ─────────────────────────────────────────────────────────────

@login_required
def fixed_tasks(request):
    if request.method == 'POST':
        form = FixedTaskForm(request.POST)
        if form.is_valid():
            task = form.save(commit=False)
            task.user = request.user
            task.save()
            messages.success(request, 'Fixed task added.')
            return redirect('fixed_tasks')
    else:
        form = FixedTaskForm()
    tasks = FixedTask.objects.filter(user=request.user)
    return render(request, 'core/fixed_tasks.html', {'tasks': tasks, 'form': form})


@login_required
def fixed_task_delete(request, pk):
    task = get_object_or_404(FixedTask, pk=pk, user=request.user)
    task.delete()
    messages.success(request, 'Task deleted.')
    return redirect('fixed_tasks')


# ─── Flexible Tasks ───────────────────────────────────────────────────────────

def _build_and_save_sessions(task):
    """
    Compute total_hours from daily_cap × available days, run the scheduler,
    and persist the resulting PomodoroSessions.  Returns (new_count, warnings).
    Deletes any existing sessions for the task first.
    """
    start = task.start_date or date_cls.today()
    if not task.start_date:
        task.start_date = start

    days = max((task.deadline - start).days + 1, 1)
    sessions_per_day = max(1, math.floor(float(task.daily_cap_hours) * 60 / 25))
    task.total_hours = round(sessions_per_day * days * 25 / 60, 1)
    task.save()

    PomodoroSession.objects.filter(task=task, user=task.user).delete()

    blocked = fixed_tasks_to_blocked_windows(FixedTask.objects.filter(user=task.user))
    sched_task = flexible_task_to_scheduler_task(task)
    result = MindCraftScheduler(tasks=[sched_task], blocked_windows=blocked).generate()

    PomodoroSession.objects.bulk_create([
        PomodoroSession(
            user=task.user,
            task=task,
            date=s.date,
            start_time=s.start_time,
            end_time=s.end_time,
            session_index=s.session_index,
            completed=False,
        )
        for s in result.sessions
    ])
    return len(result.sessions), result.warnings


@login_required
def flexible_tasks(request):
    if request.method == 'POST':
        form = FlexibleTaskForm(request.POST)
        if form.is_valid():
            task = form.save(commit=False)
            task.user = request.user
            task.save()

            if task.deadline:
                count, warnings = _build_and_save_sessions(task)
                if count:
                    messages.success(request, f'"{task.title}" added — {count} sessions scheduled.')
                else:
                    messages.warning(request, f'"{task.title}" added but no sessions could fit. Try a longer date range or larger daily cap.')
                for w in warnings:
                    messages.warning(request, w)
            else:
                messages.success(request, f'"{task.title}" added. Set a deadline to generate a schedule.')

            return redirect('schedule')
    else:
        form = FlexibleTaskForm()
    tasks = FlexibleTask.objects.filter(user=request.user)

    # Annotate each task with session count and auto-computed schedule info
    for task in tasks:
        task.session_count = PomodoroSession.objects.filter(task=task).count()
        start = task.start_date or date_cls.today()
        if task.deadline:
            days = max((task.deadline - start).days + 1, 1)
            task.auto_days = days
            spd = max(1, math.floor(float(task.daily_cap_hours) * 60 / 25))
            task.auto_total = round(spd * days * 25 / 60, 1)
        else:
            task.auto_days = None
            task.auto_total = None

    return render(request, 'core/flexible_tasks.html', {'tasks': tasks, 'form': form})


@login_required
def flexible_task_delete(request, pk):
    task = get_object_or_404(FlexibleTask, pk=pk, user=request.user)
    task.delete()
    messages.success(request, 'Task deleted.')
    return redirect('flexible_tasks')


@login_required
def flexible_task_update_status(request, pk):
    task = get_object_or_404(FlexibleTask, pk=pk, user=request.user)
    if request.method == 'POST':
        new_status = request.POST.get('status')
        if new_status in ['pending', 'in_progress', 'done']:
            task.status = new_status
            if new_status == 'done':
                task.completed = True
                profile, _ = UserProfile.objects.get_or_create(user=request.user)
                profile.add_xp(10)
            task.save()
    return redirect('flexible_tasks')


# ─── Scheduling ──────────────────────────────────────────────────────────────

@login_required
def generate_schedule(request, pk):
    """Regenerate schedule for an existing task (replaces all existing sessions)."""
    if request.method != 'POST':
        return redirect('flexible_tasks')

    task = get_object_or_404(FlexibleTask, pk=pk, user=request.user)

    if not task.deadline:
        messages.error(request, f'"{task.title}" needs a deadline first.')
        return redirect('flexible_tasks')

    start = task.start_date or date_cls.today()
    if start > task.deadline:
        messages.error(request, f'"{task.title}": start date is after the deadline.')
        return redirect('flexible_tasks')

    old_count = PomodoroSession.objects.filter(task=task, user=request.user).count()
    new_count, warnings = _build_and_save_sessions(task)

    if new_count == 0:
        messages.error(request, f'No sessions could be scheduled for "{task.title}". Try a longer date range or larger daily cap.')
    elif old_count:
        messages.success(request, f'"{task.title}" regenerated: {new_count} sessions ({old_count} replaced).')
    else:
        messages.success(request, f'"{task.title}": {new_count} sessions scheduled.')

    for w in warnings:
        messages.warning(request, w)

    return redirect('schedule')


@login_required
def schedule(request):
    """Show all PomodoroSessions for the current user, grouped by date."""
    all_sessions = (
        PomodoroSession.objects
        .filter(user=request.user)
        .select_related('task')
        .order_by('date', 'start_time')
    )

    # Group by date for the template
    grouped = [
        (d, list(group))
        for d, group in groupby(all_sessions, key=lambda s: s.date)
    ]

    total_scheduled = all_sessions.count()
    total_done      = all_sessions.filter(completed=True).count()

    return render(request, 'core/schedule.html', {
        'grouped_sessions': grouped,
        'total_scheduled': total_scheduled,
        'total_done': total_done,
        'total_remaining': total_scheduled - total_done,
    })


@login_required
def mark_session_done(request, pk):
    """Mark a single PomodoroSession as completed and award XP."""
    if request.method != 'POST':
        return redirect('schedule')
    session = get_object_or_404(PomodoroSession, pk=pk, user=request.user)
    if not session.completed:
        session.completed = True
        session.save()
        profile, _ = UserProfile.objects.get_or_create(user=request.user)
        profile.total_pomodoro_minutes += session.duration_minutes()
        profile.add_xp(10)
        profile.update_streak(session.date)
    return redirect('schedule')


# ─── Calendar ─────────────────────────────────────────────────────────────────

@login_required
def calendar(request):
    """Render the FullCalendar page. Events are loaded via calendar_events_api."""
    return render(request, 'core/calendar.html')


@login_required
def calendar_events_api(request):
    """
    Return FullCalendar-compatible JSON for the current user's events.

    FullCalendar passes ?start=<ISO date>&end=<ISO date> (end is exclusive).
    We return two types of events:
      - Fixed tasks: generated once per occurrence day in the visible range.
      - Pomodoro sessions: one event per DB record.
    """
    start_str = request.GET.get('start', '')
    end_str   = request.GET.get('end', '')

    try:
        range_start = date_cls.fromisoformat(start_str[:10])
        range_end   = date_cls.fromisoformat(end_str[:10])
    except (ValueError, TypeError):
        return JsonResponse([], safe=False)

    events = []
    weekday_codes = ['mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun']

    # ── Fixed tasks — one event per matching weekday in range ─────────────────
    fixed_qs = FixedTask.objects.filter(user=request.user)
    current = range_start
    while current < range_end:
        day_code = weekday_codes[current.weekday()]
        for ft in fixed_qs:
            if day_code in ft.get_weekdays_list():
                events.append({
                    'id':              f'fixed-{ft.pk}-{current}',
                    'title':           ft.title,
                    'start':           f'{current}T{ft.start_time.strftime("%H:%M:%S")}',
                    'end':             f'{current}T{ft.end_time.strftime("%H:%M:%S")}',
                    'backgroundColor': '#6c757d',
                    'borderColor':     '#6c757d',
                    'extendedProps': {
                        'type':        'fixed',
                        'description': ft.description,
                        'timeRange':   (
                            ft.start_time.strftime('%H:%M') + ' – ' +
                            ft.end_time.strftime('%H:%M')
                        ),
                    },
                })
        current += timedelta(days=1)

    # ── Flexible tasks — deadline marker (all-day event) ─────────────────────
    # Shown even if no sessions have been generated yet.
    urgency_colors = {'high': '#dc3545', 'medium': '#fd7e14', 'low': '#ffc107'}
    flex_qs = FlexibleTask.objects.filter(
        user=request.user,
        completed=False,
        deadline__range=(range_start, range_end),
    )
    for ft in flex_qs:
        color = urgency_colors.get(ft.urgency, '#fd7e14')
        events.append({
            'id':              f'flex-{ft.pk}',
            'title':           f'⏰ {ft.title}',
            'start':           str(ft.deadline),
            'allDay':          True,
            'backgroundColor': color,
            'borderColor':     color,
            'extendedProps': {
                'type':        'flexible',
                'urgency':     ft.get_urgency_display(),
                'description': ft.description,
                'totalHours':  str(ft.total_hours),
            },
        })

    # ── Pomodoro sessions ─────────────────────────────────────────────────────
    sessions_qs = (
        PomodoroSession.objects
        .filter(user=request.user, date__range=(range_start, range_end))
        .select_related('task')
    )
    for s in sessions_qs:
        color = '#198754' if s.completed else '#0d6efd'
        title = s.task.title if s.task else 'Free session'
        end_iso = (
            f'{s.date}T{s.end_time.strftime("%H:%M:%S")}' if s.end_time else None
        )
        events.append({
            'id':              f'session-{s.pk}',
            'title':           title,
            'start':           f'{s.date}T{s.start_time.strftime("%H:%M:%S")}',
            'end':             end_iso,
            'backgroundColor': color,
            'borderColor':     color,
            'extendedProps': {
                'type':      'session',
                'completed': s.completed,
                'timeRange': (
                    s.start_time.strftime('%H:%M') + ' – ' +
                    (s.end_time.strftime('%H:%M') if s.end_time else '?')
                ),
            },
        })

    return JsonResponse(events, safe=False)


# ─── Timer ────────────────────────────────────────────────────────────────────

@login_required
def timer(request):
    profile, _ = UserProfile.objects.get_or_create(user=request.user)
    today = timezone.localdate()

    # Manual log form (POST) — kept for ad-hoc session logging
    if request.method == 'POST':
        form = PomodoroSessionForm(request.user, request.POST)
        if form.is_valid():
            session = form.save(commit=False)
            session.user = request.user
            session.save()
            if session.completed:
                profile.total_pomodoro_minutes += session.duration_minutes()
                profile.add_xp(5)
            return redirect('timer')
    else:
        # Pre-select task from ?task=<pk> (dashboard/calendar Start buttons)
        selected_task = None
        task_pk = request.GET.get('task')
        if task_pk:
            try:
                selected_task = FlexibleTask.objects.get(pk=task_pk, user=request.user)
            except FlexibleTask.DoesNotExist:
                pass
        initial = {'task': task_pk} if task_pk else {}
        form = PomodoroSessionForm(request.user, initial=initial)

    # Today's scheduled sessions for the selected task (for JS progress tracking)
    scheduled_today = []
    if selected_task:
        qs = PomodoroSession.objects.filter(
            user=request.user, task=selected_task, date=today
        ).order_by('start_time')
        scheduled_today = [
            {'pk': s.pk, 'completed': s.completed}
            for s in qs
        ]

    # All completed sessions today (for the session log panel)
    done_today = (
        PomodoroSession.objects
        .filter(user=request.user, date=today, completed=True)
        .select_related('task')
        .order_by('start_time')
    )

    return render(request, 'core/timer.html', {
        'form': form,
        'profile': profile,
        'selected_task': selected_task,
        'scheduled_today_json': json.dumps(scheduled_today),
        'done_today': done_today,
    })


@login_required
@require_POST
def complete_session_api(request):
    """
    Called by the timer JS via fetch when a work session finishes.
    Marks an existing PomodoroSession as complete, or creates a new one
    for free (unscheduled) timer sessions.
    Returns JSON with updated XP and level.
    """
    try:
        data = json.loads(request.body)
    except (json.JSONDecodeError, ValueError):
        return JsonResponse({'ok': False, 'error': 'Invalid JSON'}, status=400)

    session_pk    = data.get('session_pk')
    task_pk       = data.get('task_pk')
    start_str     = data.get('start_time', '')
    end_str       = data.get('end_time', '')
    session_index = int(data.get('session_index', 1))

    profile, _ = UserProfile.objects.get_or_create(user=request.user)

    def parse_time(s):
        """Parse 'HH:MM' string to time object, return midnight on failure."""
        try:
            h, m = map(int, s.split(':'))
            return time_cls(h, m)
        except (ValueError, AttributeError):
            return time_cls(0, 0)

    if session_pk:
        # Mark an existing scheduled PomodoroSession as complete
        try:
            session = PomodoroSession.objects.get(pk=session_pk, user=request.user)
        except PomodoroSession.DoesNotExist:
            return JsonResponse({'ok': False, 'error': 'Session not found'}, status=404)

        if not session.completed:
            if start_str:
                session.start_time = parse_time(start_str)
            if end_str:
                session.end_time = parse_time(end_str)
            session.completed = True
            session.save()
            profile.total_pomodoro_minutes += session.duration_minutes()
            profile.add_xp(10)
            profile.update_streak(session.date)

    else:
        # Free timer — create a new record
        task = None
        if task_pk:
            try:
                task = FlexibleTask.objects.get(pk=task_pk, user=request.user)
            except FlexibleTask.DoesNotExist:
                pass

        today_date = date_cls.today()
        session = PomodoroSession.objects.create(
            user=request.user,
            task=task,
            date=today_date,
            start_time=parse_time(start_str),
            end_time=parse_time(end_str),
            session_index=session_index,
            completed=True,
        )
        profile.total_pomodoro_minutes += session.duration_minutes()
        profile.add_xp(10)
        profile.update_streak(today_date)

    return JsonResponse({
        'ok': True,
        'xp': profile.xp,
        'level': profile.level,
        'total_minutes': profile.total_pomodoro_minutes,
    })


# ─── Leaderboard ──────────────────────────────────────────────────────────────

@login_required
def leaderboard(request):
    profiles = UserProfile.objects.select_related('user').filter(
        user__is_superuser=False,
        user__is_staff=False,
    ).order_by('-total_pomodoro_minutes', '-xp')[:20]
    return render(request, 'core/leaderboard.html', {'profiles': profiles})


# ─── Profile ──────────────────────────────────────────────────────────────────

@login_required
def profile(request):
    from .translations import EN, KK
    profile, _ = UserProfile.objects.get_or_create(user=request.user)
    if request.method == 'POST':
        profile.bio = request.POST.get('bio', '')
        new_lang = request.POST.get('language', '')
        if new_lang in ('en', 'kk'):
            profile.language = new_lang
        profile.save()
        T = KK if profile.language == 'kk' else EN
        messages.success(request, T['prof_saved'])
        return redirect('profile')

    completed_tasks = FlexibleTask.objects.filter(
        user=request.user, completed=True
    ).count()
    total_sessions = PomodoroSession.objects.filter(
        user=request.user, completed=True
    ).count()

    # XP progress within current level for the progress bar
    level = profile.level
    xp_current_level = UserProfile.xp_for_level(level)
    xp_next_level    = UserProfile.xp_for_level(level + 1)
    xp_in_level      = profile.xp - xp_current_level
    xp_to_next       = xp_next_level - xp_current_level
    progress_pct     = int(xp_in_level / xp_to_next * 100) if xp_to_next > 0 else 100

    # Build a small level reference table (levels 1–10) for the profile page
    level_table = []
    for lv in range(1, 11):
        xp_req = UserProfile.xp_for_level(lv)
        level_table.append({
            'level': lv,
            'xp_required': xp_req,
            'sessions': f'{xp_req // 10}+' if xp_req > 0 else '—',
        })

    return render(request, 'core/profile.html', {
        'profile': profile,
        'completed_tasks': completed_tasks,
        'total_sessions': total_sessions,
        'xp_next_level': xp_next_level,
        'progress_pct': progress_pct,
        'level_table': level_table,
    })


# ─── Analytics ────────────────────────────────────────────────────────────────

@login_required
def analytics(request):
    """
    Prepare data for two Chart.js charts:
      1. Completed Pomodoro sessions per day (last 30 days).
      2. Total focus minutes per task (top 10).
    """
    today = date_cls.today()
    thirty_days_ago = today - timedelta(days=29)

    # ── Chart 1: sessions per day ─────────────────────────────────────────────
    # Get DB counts grouped by date
    counts_by_date = {
        row['date']: row['cnt']
        for row in PomodoroSession.objects
            .filter(user=request.user, completed=True, date__gte=thirty_days_ago)
            .values('date')
            .annotate(cnt=Count('id'))
    }

    # Fill all 30 days, defaulting to 0 so the chart has a continuous x-axis
    day_labels = []
    day_values = []
    for i in range(30):
        d = thirty_days_ago + timedelta(days=i)
        day_labels.append(d.strftime('%d.%m'))
        day_values.append(counts_by_date.get(d, 0))

    # ── Chart 2: minutes per task ─────────────────────────────────────────────
    task_minutes: dict[str, int] = {}
    for s in (PomodoroSession.objects
              .filter(user=request.user, completed=True, task__isnull=False)
              .select_related('task')):
        title = s.task.title
        task_minutes[title] = task_minutes.get(title, 0) + s.duration_minutes()

    # Sort descending, limit to top 10
    top_tasks = sorted(task_minutes.items(), key=lambda x: x[1], reverse=True)[:10]
    task_labels = [t[0] for t in top_tasks]
    task_values = [t[1] for t in top_tasks]

    return render(request, 'core/analytics.html', {
        'day_labels':  json.dumps(day_labels),
        'day_values':  json.dumps(day_values),
        'task_labels': json.dumps(task_labels),
        'task_values': json.dumps(task_values),
    })
