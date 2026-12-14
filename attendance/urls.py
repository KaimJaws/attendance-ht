from django.urls import path
from . import views

urlpatterns = [
    # Ruta pública: Reloj de marcación de asistencia
    path('', views.index, name='index'),
    path('search-user/<str:identity_card>/', views.search_user, name='search_user'),

    # Autenticación administrativa
    path('login/', views.admin_login, name='login'),
    path('logout/', views.admin_logout, name='logout'),

    # Dashboard administrativo
    path('admin-panel/', views.admin_dashboard, name='admin_dashboard'),

    # Gestión integral de personal
    path('admin-panel/users/', views.user_list, name='user_list'),
    path('admin-panel/users/deleted/', views.user_list_deleted, name='user_list_deleted'),
    path('admin-panel/users/new/', views.user_create, name='user_create'),
    path('admin-panel/users/<int:user_id>/edit/', views.user_edit, name='user_edit'),
    path('admin-panel/users/<int:user_id>/delete/', views.user_delete, name='user_delete'),
    path('admin-panel/users/<int:user_id>/restore/', views.user_restore, name='user_restore'),
    path('admin-panel/users/<int:user_id>/send-qr/', views.user_send_qr, name='user_send_qr'),

    # Módulo de permisos y vacaciones
    path('admin-panel/permissions/', views.permission_list, name='permission_list'),
    path('admin-panel/permissions/new/', views.permission_create, name='permission_create'),
    path('admin-panel/permissions/<int:permission_id>/edit/', views.permission_edit, name='permission_edit'),
    path('admin-panel/permissions/<int:permission_id>/delete/', views.permission_delete, name='permission_delete'),

    # Gestión de asistencia, edición manual, auditoría y exportaciones
    path('admin-panel/attendance/', views.attendance_management, name='attendance_management'),
    path('admin-panel/attendance/<int:user_id>/<str:date_str>/edit/', views.attendance_edit, name='attendance_edit'),
    path('admin-panel/changelogs/', views.admin_changelogs, name='admin_changelogs'),
    path('admin-panel/attendance/export-global/', views.export_global, name='export_global'),
    path('admin-panel/attendance/export-individual/<int:user_id>/', views.export_individual, name='export_individual'),

    # Métricas AJAX e histórico mensual
    path('admin-panel/users/<int:user_id>/metrics/', views.user_metrics_api, name='user_metrics_api'),
    path('admin-panel/users/<int:user_id>/history/', views.user_history_calendar, name='user_history_calendar'),

    # Verificación de contraseña para suspensión por inactividad
    path('admin-panel/verify-password/', views.verify_admin_password, name='verify_admin_password'),
]
