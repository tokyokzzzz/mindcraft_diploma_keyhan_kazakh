import math
from datetime import datetime, date as date_type, timedelta

from django.db import models
from django.contrib.auth.models import User


WEEKDAY_CHOICES = [
    ('mon', 'Monday'),
    ('tue', 'Tuesday'),
    ('wed', 'Wednesday'),
    ('thu', 'Thursday'),
    ('fri', 'Friday'),
    ('sat', 'Saturday'),
    ('sun', 'Sunday'),
]

# Maps day code → FullCalendar day number (0=Sun … 6=Sat)
WEEKDAY_FC_MAP = {
    'sun': 0, 'mon': 1, 'tue': 2, 'wed': 3,
    'thu': 4, 'fri': 5, 'sat': 6,
}


class UserProfile(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='profile')
    bio = models.TextField(blank=True)
    xp = models.IntegerField(default=0)
    level = models.IntegerField(default=1)
    streak = models.IntegerField(default=0)
    last_session_date = models.DateField(null=True, blank=True)
    total_pomodoro_minutes = models.IntegerField(default=0)
    language = models.CharField(
        max_length=2,
        choices=[('en', 'English'), ('kk', 'Қазақша')],
        default='en',
    )

    # ── Quadratic level thresholds ────────────────────────────────────────────
    # To reach level L you need 100 × (L-1)² total XP.
    # Examples: Lv 1 = 0 XP, Lv 2 = 100, Lv 3 = 400, Lv 4 = 900 …

    @staticmethod
    def xp_for_level(level):
        """Total XP required to reach `level`."""
        return 100 * (level - 1) ** 2

    def add_xp(self, amount):
        """Add XP and recalculate level using the quadratic threshold."""
        self.xp += amount
        # Level = floor(sqrt(xp / 100)) + 1, minimum 1
        self.level = max(1, int(math.isqrt(self.xp // 100)) + 1)
        self.save()

    def update_streak(self, session_date=None):
        """Extend or reset the daily streak based on the completed session date."""
        today = session_date or date_type.today()
        if self.last_session_date is None:
            self.streak = 1
        elif self.last_session_date == today:
            return                                  # already counted today
        elif self.last_session_date == today - timedelta(days=1):
            self.streak += 1                        # consecutive day
        else:
            self.streak = 1                         # gap detected — reset
        self.last_session_date = today
        self.save()

    def __str__(self):
        return f"{self.user.username}'s profile"


class FixedTask(models.Model):
    """A recurring task that occupies the same time slot on chosen weekdays."""

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='fixed_tasks')
    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    # Comma-separated day codes, e.g. "mon,wed,fri"
    weekdays = models.CharField(max_length=27)
    start_time = models.TimeField()
    end_time = models.TimeField()
    created_at = models.DateTimeField(auto_now_add=True)

    def get_weekdays_list(self):
        return [d.strip() for d in self.weekdays.split(',') if d.strip()]

    def get_weekdays_display(self):
        label_map = dict(WEEKDAY_CHOICES)
        return ', '.join(label_map.get(d, d) for d in self.get_weekdays_list())

    def get_fullcalendar_days(self):
        """Return list of FullCalendar day numbers for this task's weekdays."""
        return [WEEKDAY_FC_MAP[d] for d in self.get_weekdays_list() if d in WEEKDAY_FC_MAP]

    def __str__(self):
        return f"{self.title} ({self.weekdays})"

    class Meta:
        ordering = ['start_time']


class FlexibleTask(models.Model):
    """A task with a deadline and flexible scheduling."""

    URGENCY_CHOICES = [
        ('low', 'Low'),
        ('medium', 'Medium'),
        ('high', 'High'),
    ]

    STATUS_CHOICES = [
        ('pending', 'Pending'),
        ('in_progress', 'In Progress'),
        ('done', 'Done'),
    ]

    PREFERRED_TIME_CHOICES = [
        ('any', 'Any time'),
        ('morning', 'Morning (6–12)'),
        ('afternoon', 'Afternoon (12–18)'),
        ('evening', 'Evening (18–22)'),
    ]

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='flexible_tasks')
    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    total_hours = models.DecimalField(max_digits=4, decimal_places=1, default=1.0)
    daily_cap_hours = models.DecimalField(max_digits=3, decimal_places=1, default=2.0)
    urgency = models.CharField(max_length=6, choices=URGENCY_CHOICES, default='medium')
    deadline = models.DateField(null=True, blank=True)
    start_date = models.DateField(null=True, blank=True)
    preferred_times = models.CharField(max_length=9, choices=PREFERRED_TIME_CHOICES, default='any')
    # Comma-separated day codes; empty means all days are allowed
    allowed_weekdays = models.CharField(max_length=27, blank=True)
    status = models.CharField(max_length=11, choices=STATUS_CHOICES, default='pending')
    completed = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    def get_allowed_weekdays_list(self):
        if not self.allowed_weekdays:
            return []
        return [d.strip() for d in self.allowed_weekdays.split(',') if d.strip()]

    def get_allowed_weekdays_display(self):
        days = self.get_allowed_weekdays_list()
        if not days:
            return 'All days'
        label_map = dict(WEEKDAY_CHOICES)
        return ', '.join(label_map.get(d, d) for d in days)

    def __str__(self):
        return self.title

    class Meta:
        ordering = ['-created_at']


class PomodoroSession(models.Model):
    """Records one completed or interrupted Pomodoro work session."""

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='pomodoro_sessions')
    task = models.ForeignKey(
        FlexibleTask, on_delete=models.SET_NULL,
        null=True, blank=True, related_name='sessions'
    )
    date = models.DateField()
    start_time = models.TimeField()
    end_time = models.TimeField(null=True, blank=True)
    session_index = models.PositiveSmallIntegerField(default=1)
    completed = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    def duration_minutes(self):
        if self.start_time and self.end_time:
            start = datetime.combine(date_type.today(), self.start_time)
            end = datetime.combine(date_type.today(), self.end_time)
            delta = int((end - start).total_seconds() / 60)
            return max(delta, 0)
        return 0

    def __str__(self):
        task_name = self.task.title if self.task else 'Free session'
        return f"Session #{self.session_index} – {task_name} ({self.date})"

    class Meta:
        ordering = ['-date', '-created_at']
