from django.contrib import admin
from .models import Attendance, AttendanceChangeLog, CustomUser, SystemConfig


class CustomUserAdmin(admin.ModelAdmin):
    list_display = ('full_name', 'identity_card', 'position', 'email', 'role', 'registers_attendance', 'is_active', 'is_deleted')
    list_filter = ('role', 'position', 'registers_attendance', 'is_active', 'is_deleted')
    search_fields = ('full_name', 'identity_card', 'email', 'position')
    ordering = ('full_name',)

    def get_queryset(self, request):
        return CustomUser.all_users.all()


class AttendanceAdmin(admin.ModelAdmin):
    list_display = ('user', 'date', 'check_in', 'check_out', 'status')
    list_filter = ('status', 'date')
    search_fields = ('user__full_name', 'user__identity_card')
    ordering = ('-date', '-id')


class AttendanceChangeLogAdmin(admin.ModelAdmin):
    list_display = ('attendance', 'admin_user', 'field_modified', 'timestamp')
    list_filter = ('field_modified', 'timestamp')
    search_fields = ('attendance__user__full_name', 'admin_user__full_name', 'reason')
    ordering = ('-timestamp',)


admin.site.register(CustomUser, CustomUserAdmin)
admin.site.register(SystemConfig)
admin.site.register(Attendance, AttendanceAdmin)
admin.site.register(AttendanceChangeLog, AttendanceChangeLogAdmin)
