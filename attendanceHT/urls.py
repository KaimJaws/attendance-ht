"""
Configuración de rutas principales para attendanceHT.
"""
from django.contrib import admin
from django.urls import path, include

from .health import healthz

urlpatterns = [
    path('healthz/', healthz, name='healthz'),
    path('admin/', admin.site.urls),
    path('', include('attendance.urls')),
]
