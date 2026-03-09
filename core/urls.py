from django.urls import path
from . import views

urlpatterns = [
    path('', views.dashboard, name='home'),
    path('login/', views.login_view, name='login'),
    path('logout/', views.logout_view, name='logout'),
    path('register/', views.register_view, name='register'),
    path('dashboard/', views.dashboard, name='dashboard'),

    path('fixed-tasks/', views.fixed_tasks, name='fixed_tasks'),
    path('fixed-tasks/delete/<int:pk>/', views.fixed_task_delete, name='fixed_task_delete'),

    path('flexible-tasks/', views.flexible_tasks, name='flexible_tasks'),
    path('flexible-tasks/delete/<int:pk>/', views.flexible_task_delete, name='flexible_task_delete'),
    path('flexible-tasks/status/<int:pk>/', views.flexible_task_update_status, name='flexible_task_update_status'),

    path('flexible-tasks/generate/<int:pk>/', views.generate_schedule, name='generate_schedule'),

    path('schedule/', views.schedule, name='schedule'),
    path('schedule/done/<int:pk>/', views.mark_session_done, name='mark_session_done'),
    path('calendar/', views.calendar, name='calendar'),
    path('calendar/events/', views.calendar_events_api, name='calendar_events_api'),
    path('timer/', views.timer, name='timer'),
    path('timer/complete/', views.complete_session_api, name='complete_session_api'),
    path('leaderboard/', views.leaderboard, name='leaderboard'),
    path('analytics/', views.analytics, name='analytics'),
    path('profile/', views.profile, name='profile'),
    path('terms/', views.terms, name='terms'),
]
