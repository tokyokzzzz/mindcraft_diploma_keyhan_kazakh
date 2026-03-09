import csv

from django.contrib import admin
from django.http import HttpResponse

from .models import UserProfile, FixedTask, FlexibleTask, PomodoroSession


# ─── Admin action: CSV export ─────────────────────────────────────────────────

def export_sessions_csv(modeladmin, request, queryset):
    """Export selected Pomodoro sessions as a CSV dataset."""
    response = HttpResponse(content_type='text/csv')
    response['Content-Disposition'] = 'attachment; filename="pomodoro_sessions.csv"'

    writer = csv.writer(response)
    writer.writerow([
        'username',
        'task_title',
        'date',
        'start_time',
        'end_time',
        'completed',
        'urgency',
        'preferred_time',
        'deadline',
        'created_at',
    ])

    for s in queryset.select_related('user', 'task'):
        task = s.task
        writer.writerow([
            s.user.username,
            task.title if task else '',
            s.date,
            s.start_time,
            s.end_time if s.end_time else '',
            s.completed,
            task.urgency if task else '',
            task.preferred_times if task else '',
            task.deadline if task else '',
            s.created_at.strftime('%Y-%m-%d %H:%M:%S'),
        ])

    return response

export_sessions_csv.short_description = 'Export selected sessions as CSV'


# ─── Admin registrations ──────────────────────────────────────────────────────

@admin.register(UserProfile)
class UserProfileAdmin(admin.ModelAdmin):
    list_display = ('user', 'level', 'xp', 'streak', 'total_pomodoro_minutes')
    search_fields = ('user__username',)


@admin.register(FixedTask)
class FixedTaskAdmin(admin.ModelAdmin):
    list_display = ('title', 'user', 'weekdays', 'start_time', 'end_time')
    list_filter = ('user',)
    search_fields = ('title',)


@admin.register(FlexibleTask)
class FlexibleTaskAdmin(admin.ModelAdmin):
    list_display = ('title', 'user', 'urgency', 'status', 'deadline', 'completed')
    list_filter = ('urgency', 'status', 'completed')
    search_fields = ('title',)


@admin.register(PomodoroSession)
class PomodoroSessionAdmin(admin.ModelAdmin):
    list_display = ('user', 'task', 'date', 'start_time', 'end_time', 'session_index', 'completed')
    list_filter = ('completed', 'date')
    search_fields = ('user__username',)
    actions = [export_sessions_csv]
