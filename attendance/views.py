import calendar
import datetime
import json
from collections import defaultdict
from functools import wraps

from django.contrib import messages
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone

from .email_utils import send_user_qr_email, send_user_welcome_email
from .forms import AttendanceForm, CustomUserForm, SystemConfigForm, WorkerPermissionForm
from .models import (
    Attendance,
    AttendanceChangeLog,
    CustomUser,
    SystemConfig,
    WorkerPermission,
    WorkerPermissionDay,
)


# --- DECORADOR PARA VISTAS ADMINISTRATIVAS ---
def admin_required(view_func):
    """
    Restringe el acceso únicamente a usuarios autenticados con rol 'admin'.
    """
    @wraps(view_func)
    def _wrapped_view(request, *args, **kwargs):
        if not request.user.is_authenticated:
            messages.error(request, 'Por favor, inicia sesión para acceder al panel administrativo.')
            return redirect('login')
        if request.user.role != 'admin':
            messages.error(request, 'Acceso denegado. No tienes permisos de administrador.')
            return redirect('index')
        return view_func(request, *args, **kwargs)
    return _wrapped_view


# --- VISTAS PÚBLICAS ---

def index(request):
    """
    Reloj público de marcación de asistencia de la E.B. 'Humberto Tejera'.
    Implementa la lógica de Marcación Dual Continua (múltiples bloques por día).
    """
    if request.method == 'POST':
        identity_card = request.POST.get('identity_card', '').strip()

        if not identity_card:
            messages.error(request, 'Por favor, ingresa tu cédula de identidad.')
            return redirect('index')

        try:
            user = CustomUser.all_users.get(identity_card=identity_card)
        except CustomUser.DoesNotExist:
            messages.error(request, 'Trabajador no encontrado en el sistema.')
            return redirect('index')

        if user.is_deleted:
            messages.error(request, 'Este trabajador ha sido retirado del sistema. Contacte al administrador.')
            return redirect('index')

        if not user.is_active:
            messages.error(request, 'Este trabajador se encuentra inactivo en el sistema. Contacte a Dirección.')
            return redirect('index')

        if user.role == 'admin' and not user.registers_attendance:
            messages.error(request, 'Este usuario Administrador no está habilitado para registrar asistencia.')
            return redirect('index')

        server_now = timezone.localtime(timezone.now())
        today = server_now.date()
        current_time = server_now.time()

        last_record = Attendance.get_last_record_for_date(user, today)

        if last_record is None:
            Attendance.objects.create(
                user=user,
                date=today,
                check_in=current_time,
                status='CI',
            )
            messages.success(request, f'¡Entrada registrada exitosamente! Bienvenido(a), {user.full_name}.')
        elif last_record.status == 'CI' and last_record.check_in and not last_record.check_out:
            last_record.check_out = current_time
            last_record.status = 'CO'
            last_record.save()
            messages.success(request, f'¡Salida registrada exitosamente! Hasta luego, {user.full_name}.')
        else:
            Attendance.objects.create(
                user=user,
                date=today,
                check_in=current_time,
                status='CI',
            )
            if last_record.check_in and last_record.check_out:
                messages.success(
                    request,
                    f'¡Re-entrada registrada exitosamente! Bienvenido(a) de nuevo, {user.full_name}.',
                )
            else:
                messages.success(request, f'¡Entrada registrada exitosamente! Bienvenido(a), {user.full_name}.')

        return redirect('index')

    return render(request, 'attendance/index.html')


def search_user(request, identity_card):
    """
    Consulta AJAX en vivo por cédula. Retorna Nombre Completo, Cédula y Cargo
    antes de registrar la marca, o un mensaje claro si no existe, fue retirado o no registra asistencia.
    """
    try:
        user = CustomUser.all_users.get(identity_card=identity_card)
        if user.is_deleted:
            return JsonResponse({
                'exists': False,
                'message': 'Este trabajador ha sido retirado del sistema.',
            })
        if not user.is_active:
            return JsonResponse({
                'exists': False,
                'message': 'Este trabajador se encuentra inactivo en el sistema.',
            })
        if user.role == 'admin' and not user.registers_attendance:
            return JsonResponse({
                'exists': False,
                'message': 'Este usuario Administrador no está habilitado para registrar asistencia.',
            })
        return JsonResponse({
            'exists': True,
            'full_name': user.full_name,
            'identity_card': user.identity_card,
            'position': user.get_position_display(),
        })
    except CustomUser.DoesNotExist:
        return JsonResponse({
            'exists': False,
            'message': 'Trabajador no encontrado.',
        })


# --- AUTENTICACIÓN ---

def admin_login(request):
    """Inicio de sesión exclusivo para administradores."""
    if request.user.is_authenticated and request.user.role == 'admin':
        return redirect('admin_dashboard')

    if request.method == 'POST':
        email = request.POST.get('email', '').strip()
        password = request.POST.get('password', '')

        if not email or not password:
            messages.error(request, 'Por favor, completa todos los campos.')
            return render(request, 'attendance/login.html')

        user = authenticate(request, username=email, password=password)

        if user is not None:
            if user.role == 'admin' and not user.is_deleted and user.is_active:
                login(request, user)
                request.session['just_logged_in'] = True
                messages.success(request, f'¡Bienvenido(a), {user.full_name}!')
                return redirect('admin_dashboard')
            else:
                messages.error(request, 'Acceso restringido solo para administradores activos.')
        else:
            messages.error(request, 'Credenciales incorrectas o usuario no registrado.')

    return render(request, 'attendance/login.html')


@login_required
def admin_logout(request):
    """Cierra la sesión del administrador."""
    logout(request)
    messages.success(request, 'Sesión cerrada correctamente.')
    return redirect('index')


# --- DASHBOARD ADMINISTRATIVO ---

@admin_required
def admin_dashboard(request):
    """
    Dashboard principal del personal directivo/administrativo.
    Ejecuta el autocierre de asistencias incompletas y muestra métricas en tiempo real.
    """
    config = SystemConfig.objects.first()
    if not config:
        config = SystemConfig.objects.create()

    if request.method == 'POST' and 'update_idle_timeout' in request.POST:
        config_form = SystemConfigForm(request.POST, instance=config)
        if config_form.is_valid():
            config_form.save()
            messages.success(request, 'Tiempo de suspensión por inactividad actualizado exitosamente.')
            return redirect('admin_dashboard')
        else:
            errors_str = ' '.join([f'{f}: {e[0]}' for f, e in config_form.errors.items()])
            messages.error(request, f'Error al actualizar la configuración: {errors_str}')
    else:
        config_form = SystemConfigForm(instance=config)

    closed_count = Attendance.close_incomplete_attendances()
    if closed_count > 0:
        messages.info(
            request,
            f'Proceso automático: Se cerraron {closed_count} asistencias incompletas como Sin Salida (NCO).',
        )

    server_now = timezone.localtime(timezone.now())
    today = server_now.date()

    worker_filter = Q(role='worker') | Q(role='admin', registers_attendance=True)

    total_users = CustomUser.objects.filter(worker_filter).count()

    attended_today = Attendance.objects.filter(
        date=today,
        status__in=['CO', 'CI'],
        user__in=CustomUser.objects.filter(worker_filter),
    ).values('user').distinct().count()

    checked_out_today = 0
    no_checkout_today = 0
    tardy_today = 0
    workers_with_attendance = CustomUser.objects.filter(
        worker_filter,
        attendances__date=today,
    ).distinct()

    today_leave_user_ids = set(
        WorkerPermissionDay.objects.filter(
            user__in=workers_with_attendance,
            date=today,
        ).values_list('user_id', flat=True)
    )

    for worker in workers_with_attendance:
        day_records = list(Attendance.objects.filter(user=worker, date=today).order_by('check_in', 'id'))
        last = Attendance.objects.filter(user=worker, date=today).order_by('-id').first()
        if last:
            if last.status == 'CO':
                checked_out_today += 1
            elif last.status in ['CI', 'NCO']:
                no_checkout_today += 1
        is_tardy, _ = Attendance.evaluate_day_tardiness(
            worker,
            day_records,
            has_leave=(worker.id in today_leave_user_ids),
        )
        if is_tardy:
            tardy_today += 1

    recent_attendances = Attendance.objects.filter(date=today).select_related('user').order_by('-id')[:6]

    response = render(request, 'attendance/dashboard.html', {
        'total_users': total_users,
        'attended_today': attended_today,
        'checked_out_today': checked_out_today,
        'no_checkout_today': no_checkout_today,
        'tardy_today': tardy_today,
        'recent_attendances': recent_attendances,
        'today': today,
        'config_form': config_form,
        'config': config,
    })
    if 'just_logged_in' in request.session:
        del request.session['just_logged_in']
    return response


# --- GESTIÓN INTEGRAL DE PERSONAL ---

def _filter_workers_queryset(queryset, search_query, position_filter):
    if search_query:
        queryset = queryset.filter(
            Q(full_name__icontains=search_query)
            | Q(identity_card__icontains=search_query)
            | Q(email__icontains=search_query)
            | Q(position__icontains=search_query)
        )
    if position_filter:
        queryset = queryset.filter(position=position_filter)
    return queryset


def _get_custom_positions(queryset):
    predefined = set(dict(CustomUser.POSITION_CHOICES).keys())
    positions = queryset.values_list('position', flat=True).distinct().order_by('position')
    return [pos for pos in positions if pos and pos not in predefined]


@admin_required
def user_list(request):
    """Listado de trabajadores activos con búsqueda y filtro por cargo."""
    search_query = request.GET.get('q', '').strip()
    position_filter = request.GET.get('position', '').strip()

    base_users = CustomUser.objects.all().order_by('full_name')
    custom_positions = _get_custom_positions(base_users)
    users = _filter_workers_queryset(base_users, search_query, position_filter)

    return render(request, 'attendance/user_list.html', {
        'users': users,
        'showing_deleted': False,
        'search_query': search_query,
        'position_filter': position_filter,
        'position_groups': CustomUser.POSITION_GROUPS,
        'custom_positions': custom_positions,
    })


@admin_required
def user_list_deleted(request):
    """Listado de personal retirado lógicamente (is_deleted=True)."""
    search_query = request.GET.get('q', '').strip()
    position_filter = request.GET.get('position', '').strip()

    base_users = CustomUser.all_users.filter(is_deleted=True).order_by('full_name')
    custom_positions = _get_custom_positions(base_users)
    users = _filter_workers_queryset(base_users, search_query, position_filter)

    return render(request, 'attendance/user_list.html', {
        'users': users,
        'showing_deleted': True,
        'search_query': search_query,
        'position_filter': position_filter,
        'position_groups': CustomUser.POSITION_GROUPS,
        'custom_positions': custom_positions,
    })


@admin_required
def user_create(request):
    """Registra un nuevo trabajador o administrador institucional y envía su QR/credenciales."""
    if request.method == 'POST':
        form = CustomUserForm(request.POST)
        if form.is_valid():
            raw_password = form.cleaned_data.get('password')
            user = form.save()
            login_url = request.build_absolute_uri(reverse('login'))
            try:
                send_user_welcome_email(
                    user,
                    raw_password=raw_password if user.role == 'admin' else None,
                    login_url=login_url,
                )
                if user.role == 'admin':
                    messages.success(
                        request,
                        f"Administrador '{user.full_name}' registrado. Se enviaron sus credenciales y código QR a {user.email}.",
                    )
                else:
                    messages.success(
                        request,
                        f"Trabajador '{user.full_name}' registrado. Se envió su código QR digital a {user.email}.",
                    )
            except Exception as exc:
                messages.warning(
                    request,
                    f"Usuario '{user.full_name}' registrado, pero falló el envío del correo ({exc}).",
                )
            return redirect('user_list')
        else:
            messages.error(request, 'Por favor, corrige los errores señalados en el formulario.')
    else:
        form = CustomUserForm()

    return render(request, 'attendance/user_form.html', {
        'form': form,
        'title': 'Registrar Nuevo Trabajador',
        'editing': False,
    })


@admin_required
def user_send_qr(request, user_id):
    """Reenvía por correo electrónico el código QR digital del trabajador seleccionado."""
    if request.method != 'POST':
        return redirect('user_list')

    user = get_object_or_404(CustomUser, pk=user_id)
    try:
        send_user_qr_email(user)
        messages.success(
            request,
            f"Código QR reenviado exitosamente al correo {user.email} ({user.full_name}).",
        )
    except Exception as exc:
        messages.error(
            request,
            f"No se pudo reenviar el correo con el QR a {user.email}: {exc}",
        )
    return redirect('user_list')


@admin_required
def user_edit(request, user_id):
    """Edita la ficha institucional de un trabajador activo."""
    user = get_object_or_404(CustomUser, pk=user_id)
    if request.method == 'POST':
        form = CustomUserForm(request.POST, instance=user)
        if form.is_valid():
            form.save()
            messages.success(request, f"Datos de '{user.full_name}' actualizados exitosamente.")
            return redirect('user_list')
        else:
            messages.error(request, 'Por favor, corrige los errores señalados en el formulario.')
    else:
        form = CustomUserForm(instance=user)

    return render(request, 'attendance/user_form.html', {
        'form': form,
        'title': f'Editar Trabajador: {user.full_name}',
        'editing': True,
    })


@admin_required
def user_delete(request, user_id):
    """Confirmación y ejecución de retiro lógico (Soft Delete)."""
    user = get_object_or_404(CustomUser, pk=user_id)
    if request.method == 'POST':
        name = user.full_name
        user.soft_delete()
        messages.success(request, f"El trabajador '{name}' ha sido retirado exitosamente del sistema.")
        return redirect('user_list')
    return render(request, 'attendance/user_confirm_delete.html', {'worker': user})


@admin_required
def user_restore(request, user_id):
    """Restaura un trabajador previamente retirado."""
    user = get_object_or_404(CustomUser.all_users, pk=user_id)
    if request.method == 'POST':
        user.is_deleted = False
        user.is_active = True
        user.save()
        messages.success(request, f"El trabajador '{user.full_name}' ha sido restaurado exitosamente.")
    return redirect('user_list_deleted')


# --- GESTIÓN DE ASISTENCIAS Y MÉTRICAS ---

def _compute_user_metrics(user, start_date=None, end_date=None):
    """
    Calcula métricas individuales de un trabajador en un rango de fechas,
    incluyendo días asistidos, horas completadas y total de retardos.
    """
    qs = Attendance.objects.filter(user=user)
    perm_qs = WorkerPermissionDay.objects.filter(user=user)
    if start_date:
        qs = qs.filter(date__gte=start_date)
        perm_qs = perm_qs.filter(date__gte=start_date)
    if end_date:
        qs = qs.filter(date__lte=end_date)
        perm_qs = perm_qs.filter(date__lte=end_date)

    perm_dates = set(perm_qs.values_list('date', flat=True))
    all_records = qs.order_by('date', 'check_in')

    records_by_date = defaultdict(list)
    for record in all_records:
        records_by_date[record.date].append(record)

    total_days_attended = 0
    total_tardies = 0
    for day, records in records_by_date.items():
        if records[-1].status not in ('ABS', 'JUS'):
            total_days_attended += 1
        is_tardy, _ = Attendance.evaluate_day_tardiness(
            user,
            records,
            has_leave=(day in perm_dates),
        )
        if is_tardy:
            total_tardies += 1

    total_seconds = 0
    for record in all_records:
        if record.check_in and record.check_out:
            dt_in = datetime.datetime.combine(record.date, record.check_in)
            dt_out = datetime.datetime.combine(record.date, record.check_out)
            delta = (dt_out - dt_in).total_seconds()
            if delta > 0:
                total_seconds += delta

    total_hours = total_seconds / 3600.0

    last_attendance = None
    last_attendance_date = None
    for date in sorted(records_by_date.keys(), reverse=True):
        records = records_by_date[date]
        last_record = records[-1]
        if last_record.status not in ['NCO', 'ABS', 'JUS']:
            last_attendance_date = date
            if last_record.check_out:
                last_attendance = datetime.datetime.combine(date, last_record.check_out)
            elif last_record.check_in:
                last_attendance = datetime.datetime.combine(date, last_record.check_in)
            break

    if user.is_deleted:
        status_label = 'No (Retirado)'
    elif user.is_active:
        status_label = 'Sí (Activo)'
    else:
        status_label = 'No (Inactivo)'

    return {
        'total_days_attended': total_days_attended,
        'total_hours': round(total_hours, 2),
        'total_tardies': total_tardies,
        'is_active': user.is_active and not user.is_deleted,
        'status_label': status_label,
        'last_attendance': last_attendance,
        'last_attendance_date': last_attendance_date,
    }


@admin_required
def attendance_management(request):
    """
    Panel principal de gestión de asistencia: hora máxima de salida, matriz de los
    últimos 7 días con paginación dinámica (10, 50, 100) y filtro por cargo.
    """
    config = SystemConfig.objects.first()
    if not config:
        config = SystemConfig.objects.create()

    if request.method == 'POST' and 'update_config' in request.POST:
        config_form = SystemConfigForm(request.POST, instance=config)
        if config_form.is_valid():
            config_form.save()
            messages.success(request, 'Configuración del sistema actualizada exitosamente.')
            return redirect('attendance_management')
        else:
            messages.error(request, 'Error al actualizar la configuración.')
    else:
        config_form = SystemConfigForm(instance=config)

    server_now = timezone.localtime(timezone.now())
    today = server_now.date()
    date_range = [today - datetime.timedelta(days=i) for i in range(6, -1, -1)]

    day_names_es = {0: 'Lun', 1: 'Mar', 2: 'Mié', 3: 'Jue', 4: 'Vie', 5: 'Sáb', 6: 'Dom'}
    month_names_es = {
        1: 'ene', 2: 'feb', 3: 'mar', 4: 'abr', 5: 'may', 6: 'jun',
        7: 'jul', 8: 'ago', 9: 'sep', 10: 'oct', 11: 'nov', 12: 'dic',
    }

    date_headers = [
        {
            'date': day,
            'day_name': day_names_es[day.weekday()],
            'day_number': day.day,
            'month_name': month_names_es[day.month],
            'is_today': day == today,
        }
        for day in date_range
    ]

    search_query = request.GET.get('q', '').strip()
    position_filter = request.GET.get('position', '').strip()

    worker_filter = Q(role='worker') | Q(role='admin', registers_attendance=True)
    base_workers = CustomUser.objects.filter(worker_filter).order_by('full_name')
    custom_positions = _get_custom_positions(base_workers)
    workers = _filter_workers_queryset(base_workers, search_query, position_filter)

    per_page = request.GET.get('per_page', '10')
    try:
        per_page = int(per_page)
        if per_page not in [10, 50, 100]:
            per_page = 10
    except (ValueError, TypeError):
        per_page = 10

    paginator = Paginator(workers, per_page)
    page_number = request.GET.get('page', 1)
    page_obj = paginator.get_page(page_number)

    page_users = list(page_obj)
    perm_days_qs = WorkerPermissionDay.objects.filter(
        user__in=page_users,
        date__gte=date_range[0],
        date__lte=date_range[-1],
    ).select_related('permission')
    perm_map = {(pd.user_id, pd.date): pd.permission for pd in perm_days_qs}

    calendar_data = []
    user_metrics = {}

    for worker in page_users:
        worker_row = {'user': worker, 'cells': []}
        user_metrics[worker.id] = _compute_user_metrics(worker)

        for day in date_range:
            records = list(Attendance.get_all_records_for_date(worker, day))
            perm = perm_map.get((worker.id, day))

            if perm:
                cell_status = perm.leave_type
                is_tardy = False
                tardy_time = ''
                leave_reason = perm.reason
            else:
                last_record = records[-1] if records else None
                cell_status = last_record.status if last_record else 'ABS'
                is_tardy, first_check_in = Attendance.evaluate_day_tardiness(worker, records, has_leave=False)
                tardy_time = first_check_in.strftime('%I:%M %p') if first_check_in else ''
                leave_reason = ''

            blocks = [
                {
                    'check_in': rec.check_in,
                    'check_out': rec.check_out,
                    'status': rec.status,
                    'id': rec.id,
                }
                for rec in records
            ]

            worker_row['cells'].append({
                'date': day,
                'status': cell_status,
                'is_tardy': is_tardy,
                'tardy_time': tardy_time,
                'leave_reason': leave_reason,
                'blocks': blocks,
                'total_blocks': len(blocks),
                'has_overflow': len(blocks) > 3,
                'visible_blocks': blocks[:3],
            })

        calendar_data.append(worker_row)

    all_calendar_data_dict = {}
    for row in calendar_data:
        uid = str(row['user'].id)
        all_calendar_data_dict[uid] = {}
        for cell in row['cells']:
            date_str = cell['date'].strftime('%Y-%m-%d')
            all_calendar_data_dict[uid][date_str] = [
                {
                    'check_in': b['check_in'].strftime('%I:%M %p') if b['check_in'] else '--',
                    'check_out': b['check_out'].strftime('%I:%M %p') if b['check_out'] else '--',
                    'status': b['status'],
                }
                for b in cell['blocks']
            ]

    return render(request, 'attendance/attendance_management.html', {
        'config_form': config_form,
        'date_range': date_range,
        'date_headers': date_headers,
        'calendar_data': calendar_data,
        'config': config,
        'page_obj': page_obj,
        'per_page': per_page,
        'today': today,
        'user_metrics': user_metrics,
        'all_calendar_data_dict': all_calendar_data_dict,
        'search_query': search_query,
        'position_filter': position_filter,
        'position_groups': CustomUser.POSITION_GROUPS,
        'custom_positions': custom_positions,
    })


@admin_required
def user_metrics_api(request, user_id):
    """Endpoint AJAX para métricas individuales de un trabajador."""
    user = get_object_or_404(CustomUser.all_users, pk=user_id)

    filter_type = request.GET.get('filter_type', 'all')
    start_date_str = request.GET.get('start_date')
    end_date_str = request.GET.get('end_date')

    today = timezone.localtime(timezone.now()).date()
    start_date = None
    end_date = today
    title = 'Toda la historia'

    if filter_type == 'today':
        start_date = today
        title = 'Resumen de Hoy'
    elif filter_type == 'last_week':
        start_date = today - datetime.timedelta(days=7)
        title = 'Resumen de Última semana'
    elif filter_type == 'last_month':
        start_date = today - datetime.timedelta(days=30)
        title = 'Resumen de Último mes'
    elif filter_type == 'last_3_months':
        start_date = today - datetime.timedelta(days=90)
        title = 'Resumen de Últimos 3 meses'
    elif filter_type == 'last_6_months':
        start_date = today - datetime.timedelta(days=180)
        title = 'Resumen de Últimos 6 meses'
    elif filter_type == 'last_year':
        start_date = today - datetime.timedelta(days=365)
        title = 'Resumen de Último año'
    elif filter_type == 'custom' and start_date_str and end_date_str:
        try:
            start_date = datetime.datetime.strptime(start_date_str, '%Y-%m-%d').date()
            end_date = datetime.datetime.strptime(end_date_str, '%Y-%m-%d').date()
            title = f"Resumen desde {start_date.strftime('%d/%m/%Y')} hasta {end_date.strftime('%d/%m/%Y')}"
        except ValueError:
            pass

    metrics = _compute_user_metrics(user, start_date=start_date, end_date=end_date)

    return JsonResponse({
        'full_name': user.full_name,
        'identity_card': user.identity_card,
        'position': user.get_position_display(),
        'work_schedule': user.get_work_schedule_display(),
        'title': title,
        'total_days_attended': metrics['total_days_attended'],
        'total_hours': metrics['total_hours'],
        'total_tardies': metrics['total_tardies'],
        'is_active': metrics['is_active'],
        'status_label': metrics['status_label'],
        'last_attendance': (
            metrics['last_attendance'].strftime('%d/%m/%Y a las %I:%M:%S %p')
            if metrics['last_attendance']
            else 'Sin registros válidos'
        ),
    })


@admin_required
def attendance_edit(request, user_id, date_str):
    """
    Edición, creación y eliminación manual de bloques de asistencia con auditoría obligatoria.
    """
    user = get_object_or_404(CustomUser.all_users, pk=user_id)
    try:
        target_date = datetime.datetime.strptime(date_str, '%Y-%m-%d').date()
    except ValueError:
        messages.error(request, 'Formato de fecha inválido.')
        return redirect('attendance_management')

    delete_id = request.GET.get('delete_record_id')
    if delete_id:
        record_to_delete = get_object_or_404(Attendance, pk=delete_id, user=user, date=target_date)
        record_to_delete.delete()
        messages.success(request, 'Marca de asistencia eliminada exitosamente.')
        return redirect('attendance_edit', user_id=user.id, date_str=date_str)

    records = list(Attendance.objects.filter(user=user, date=target_date).order_by('check_in', 'id'))

    record_id = request.GET.get('record_id')
    attendance = None
    if record_id:
        attendance = get_object_or_404(Attendance, pk=record_id, user=user, date=target_date)

    if request.method == 'POST':
        if attendance:
            old_check_in = attendance.check_in.strftime('%I:%M %p') if attendance.check_in else ''
            old_check_out = attendance.check_out.strftime('%I:%M %p') if attendance.check_out else ''
            old_status = attendance.status
            is_new = False
            form = AttendanceForm(request.POST, instance=attendance)
        else:
            old_check_in = ''
            old_check_out = ''
            old_status = ''
            is_new = True
            attendance = Attendance(user=user, date=target_date)
            form = AttendanceForm(request.POST, instance=attendance)

        if form.is_valid():
            reason = form.cleaned_data.get('reason')
            manual_attendance = form.save(commit=False)
            manual_attendance.user = user
            manual_attendance.date = target_date
            manual_attendance.save()

            new_check_in = manual_attendance.check_in.strftime('%I:%M %p') if manual_attendance.check_in else ''
            new_check_out = manual_attendance.check_out.strftime('%I:%M %p') if manual_attendance.check_out else ''
            new_status = manual_attendance.status

            if is_new:
                AttendanceChangeLog.objects.create(
                    attendance=manual_attendance,
                    admin_user=request.user,
                    field_modified='creation',
                    old_value='-',
                    new_value=f"E: {new_check_in or '-'} | S: {new_check_out or '-'} | Est: {new_status}",
                    reason=reason,
                )
            else:
                if old_check_in != new_check_in:
                    AttendanceChangeLog.objects.create(
                        attendance=manual_attendance,
                        admin_user=request.user,
                        field_modified='check_in',
                        old_value=old_check_in or '-',
                        new_value=new_check_in or '-',
                        reason=reason,
                    )
                if old_check_out != new_check_out:
                    AttendanceChangeLog.objects.create(
                        attendance=manual_attendance,
                        admin_user=request.user,
                        field_modified='check_out',
                        old_value=old_check_out or '-',
                        new_value=new_check_out or '-',
                        reason=reason,
                    )
                if old_status != new_status:
                    AttendanceChangeLog.objects.create(
                        attendance=manual_attendance,
                        admin_user=request.user,
                        field_modified='status',
                        old_value=old_status,
                        new_value=new_status,
                        reason=reason,
                    )

            messages.success(
                request,
                f"Registro de asistencia de {user.full_name} para el {target_date.strftime('%d/%m/%Y')} guardado exitosamente.",
            )
            return redirect('attendance_edit', user_id=user.id, date_str=date_str)
        else:
            messages.error(request, 'Por favor, corrige los errores en el formulario de asistencia.')
    else:
        if attendance:
            form = AttendanceForm(instance=attendance)
        else:
            form = AttendanceForm(initial={'status': 'CI'})

    return render(request, 'attendance/attendance_form.html', {
        'form': form,
        'employee': user,
        'target_date': target_date,
        'attendance': attendance,
        'all_records': records,
        'editing_record_id': record_id,
    })


@admin_required
def user_history_calendar(request, user_id):
    """Calendario histórico mensual navegable por mes y año."""
    user = get_object_or_404(CustomUser.all_users, pk=user_id)

    now = timezone.localtime(timezone.now()).date()
    try:
        year = int(request.GET.get('year', now.year))
        month = int(request.GET.get('month', now.month))
    except ValueError:
        year = now.year
        month = now.month

    if month < 1:
        month = 12
        year -= 1
    elif month > 12:
        month = 1
        year += 1

    cal = calendar.monthcalendar(year, month)
    start_date = datetime.date(year, month, 1)
    _, last_day = calendar.monthrange(year, month)
    end_date = datetime.date(year, month, last_day)

    records = list(
        Attendance.objects.filter(user=user, date__gte=start_date, date__lte=end_date).order_by('date', 'check_in')
    )
    perm_days = WorkerPermissionDay.objects.filter(
        user=user,
        date__gte=start_date,
        date__lte=end_date,
    ).select_related('permission')
    perm_map = {pd.date: pd.permission for pd in perm_days}

    records_by_date = defaultdict(list)
    for record in records:
        records_by_date[record.date].append(record)

    calendar_days = []
    for week in cal:
        week_days = []
        for day in week:
            if day == 0:
                week_days.append(None)
            else:
                date_obj = datetime.date(year, month, day)
                day_records = records_by_date.get(date_obj, [])
                perm = perm_map.get(date_obj)
                if perm:
                    status = perm.leave_type
                    is_tardy = False
                else:
                    last_record = day_records[-1] if day_records else None
                    status = last_record.status if last_record else 'ABS'
                    is_tardy, _ = Attendance.evaluate_day_tardiness(user, day_records, has_leave=False)
                week_days.append({
                    'day': day,
                    'date': date_obj,
                    'status': status,
                    'is_tardy': is_tardy,
                    'has_records': bool(day_records),
                    'is_today': date_obj == now,
                })
        calendar_days.append(week_days)

    prev_month = month - 1 if month > 1 else 12
    prev_year = year if month > 1 else year - 1
    next_month = month + 1 if month < 12 else 1
    next_year = year if month < 12 else year + 1

    month_name = [
        '', 'Enero', 'Febrero', 'Marzo', 'Abril', 'Mayo', 'Junio',
        'Julio', 'Agosto', 'Septiembre', 'Octubre', 'Noviembre', 'Diciembre',
    ][month]

    return render(request, 'attendance/user_history.html', {
        'employee': user,
        'year': year,
        'month': month,
        'month_name': month_name,
        'calendar_days': calendar_days,
        'prev_month': prev_month,
        'prev_year': prev_year,
        'next_month': next_month,
        'next_year': next_year,
    })


@admin_required
def admin_changelogs(request):
    """Auditoría paginada (20 por página) de cambios manuales."""
    changelogs_list = (
        AttendanceChangeLog.objects.select_related('attendance__user', 'admin_user')
        .all()
        .order_by('-timestamp')
    )
    paginator = Paginator(changelogs_list, 20)
    page_number = request.GET.get('page', 1)
    page_obj = paginator.get_page(page_number)

    return render(request, 'attendance/changelogs_list.html', {'page_obj': page_obj})


# --- EXPORTACIÓN MULTIFORMATO ---

def _parse_period_dates(period, start_date_str=None, end_date_str=None):
    now = timezone.localtime(timezone.now()).date()
    start_date = None
    end_date = now

    if period == 'today':
        start_date = now
        period_name = f"Hoy ({now.strftime('%d/%m/%Y')})"
    elif period in ('last_week', 'week'):
        start_date = now - datetime.timedelta(days=7)
        period_name = f"Última semana ({start_date.strftime('%d/%m/%Y')} - {end_date.strftime('%d/%m/%Y')})"
    elif period in ('last_month', 'month'):
        start_date = now - datetime.timedelta(days=30)
        period_name = f"Último mes ({start_date.strftime('%d/%m/%Y')} - {end_date.strftime('%d/%m/%Y')})"
    elif period == 'last_3_months':
        start_date = now - datetime.timedelta(days=90)
        period_name = f"Últimos 3 meses ({start_date.strftime('%d/%m/%Y')} - {end_date.strftime('%d/%m/%Y')})"
    elif period == 'last_6_months':
        start_date = now - datetime.timedelta(days=180)
        period_name = f"Últimos 6 meses ({start_date.strftime('%d/%m/%Y')} - {end_date.strftime('%d/%m/%Y')})"
    elif period == 'last_year':
        start_date = now - datetime.timedelta(days=365)
        period_name = f"Último año ({start_date.strftime('%d/%m/%Y')} - {end_date.strftime('%d/%m/%Y')})"
    elif period == 'custom' and start_date_str and end_date_str:
        try:
            start_date = datetime.datetime.strptime(start_date_str, '%Y-%m-%d').date()
            end_date = datetime.datetime.strptime(end_date_str, '%Y-%m-%d').date()
            period_name = f"Personalizado ({start_date.strftime('%d/%m/%Y')} - {end_date.strftime('%d/%m/%Y')})"
        except ValueError:
            start_date = now - datetime.timedelta(days=7)
            period_name = f"Última semana ({start_date.strftime('%d/%m/%Y')} - {end_date.strftime('%d/%m/%Y')})"
    else:
        period_name = 'Historial Completo'

    return start_date, end_date, period_name


def _generate_csv(filename, headers, rows):
    import csv
    response = HttpResponse(content_type='text/csv; charset=utf-8-sig')
    response['Content-Disposition'] = f'attachment; filename="{filename}.csv"'
    writer = csv.writer(response)
    writer.writerow(headers)
    for row in rows:
        writer.writerow(row)
    return response


def _generate_excel_ods(filename, headers, rows, is_ods=False):
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.title = 'Asistencias'
    ws.append(headers)
    for row in rows:
        ws.append(row)

    content_type = (
        'application/vnd.oasis.opendocument.spreadsheet'
        if is_ods
        else 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    )
    ext = 'ods' if is_ods else 'xlsx'
    response = HttpResponse(content_type=content_type)
    response['Content-Disposition'] = f'attachment; filename="{filename}.{ext}"'
    wb.save(response)
    return response


def _generate_pdf(filename, title, subtitle, headers, rows):
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import letter
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    response = HttpResponse(content_type='application/pdf')
    response['Content-Disposition'] = f'attachment; filename="{filename}.pdf"'

    doc = SimpleDocTemplate(
        response,
        pagesize=letter,
        rightMargin=36,
        leftMargin=36,
        topMargin=36,
        bottomMargin=36,
    )
    story = []
    styles = getSampleStyleSheet()

    institution_style = ParagraphStyle(
        'InstitutionStyle',
        parent=styles['Normal'],
        fontName='Helvetica-Bold',
        fontSize=9,
        leading=12,
        textColor=colors.HexColor('#D32F2F'),
        spaceAfter=2,
    )
    title_style = ParagraphStyle(
        'TitleStyle',
        parent=styles['Heading1'],
        fontName='Helvetica-Bold',
        fontSize=16,
        leading=20,
        textColor=colors.HexColor('#1D4ED8'),
        spaceAfter=6,
    )
    subtitle_style = ParagraphStyle(
        'SubtitleStyle',
        parent=styles['Normal'],
        fontName='Helvetica',
        fontSize=9,
        leading=13,
        textColor=colors.HexColor('#475569'),
        spaceAfter=16,
    )

    story.append(
        Paragraph(
            'Ministerio del Poder Popular para la Educación · Escuela Bolivariana "Humberto Tejera" — Mérida',
            institution_style,
        )
    )
    story.append(Paragraph(title, title_style))
    story.append(Paragraph(subtitle.replace('\n', '<br/>'), subtitle_style))

    cell_style = ParagraphStyle(
        'CellStyle',
        parent=styles['Normal'],
        fontName='Helvetica',
        fontSize=8,
        leading=10,
        textColor=colors.HexColor('#1E293B'),
    )
    header_cell_style = ParagraphStyle(
        'HeaderCellStyle',
        parent=styles['Normal'],
        fontName='Helvetica-Bold',
        fontSize=8.5,
        leading=11,
        textColor=colors.HexColor('#FFFFFF'),
    )

    table_data = [[Paragraph(str(col), header_cell_style) for col in headers]]
    for row in rows:
        table_data.append([Paragraph(str(col), cell_style) for col in row])

    t = Table(table_data, hAlign='LEFT', repeatRows=1)
    t.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#1D4ED8')),
        ('BOTTOMPADDING', (0, 0), (-1, 0), 8),
        ('TOPPADDING', (0, 0), (-1, 0), 8),
        ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#CBD5E1')),
        ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor('#F8FAFC')]),
        ('BOTTOMPADDING', (0, 1), (-1, -1), 6),
        ('TOPPADDING', (0, 1), (-1, -1), 6),
    ]))

    story.append(t)
    story.append(Spacer(1, 12))
    doc.build(story)
    return response


@admin_required
def export_global(request):
    """Exportación global de personal activo que registra asistencia."""
    format_type = request.GET.get('format', 'csv').lower()
    period = request.GET.get('period', 'week')
    start_date_str = request.GET.get('start_date')
    end_date_str = request.GET.get('end_date')

    start_date, end_date, period_name = _parse_period_dates(period, start_date_str, end_date_str)
    worker_filter = Q(role='worker') | Q(role='admin', registers_attendance=True)
    users = CustomUser.objects.filter(worker_filter, is_deleted=False).order_by('full_name')

    headers = ['Cédula', 'Nombre Completo', 'Cargo', 'Horario', 'Días Asistidos', 'Horas Completadas', 'Retardos', 'Estado']
    rows = []

    for u in users:
        metrics = _compute_user_metrics(u, start_date=start_date, end_date=end_date)
        rows.append([
            f'V-{u.identity_card}',
            u.full_name,
            u.get_position_display(),
            u.get_work_schedule_display(),
            str(metrics['total_days_attended']),
            f"{metrics['total_hours']} hs",
            str(metrics['total_tardies']),
            metrics['status_label'],
        ])

    filename = f"reporte_global_eb_humberto_tejera_{timezone.localdate().strftime('%Y%m%d')}"
    title = 'Reporte Global de Asistencia del Personal'
    subtitle = (
        f"Institución: Escuela Bolivariana \"Humberto Tejera\" — Mérida\n"
        f"Periodo: {period_name} | Generado el {timezone.localtime(timezone.now()).strftime('%d/%m/%Y %I:%M:%S %p')}"
    )

    if format_type == 'pdf':
        return _generate_pdf(filename, title, subtitle, headers, rows)
    if format_type == 'xlsx':
        return _generate_excel_ods(filename, headers, rows, is_ods=False)
    if format_type == 'ods':
        return _generate_excel_ods(filename, headers, rows, is_ods=True)
    return _generate_csv(filename, headers, rows)


@admin_required
def export_individual(request, user_id):
    """Exportación individual de asistencias de un trabajador."""
    user = get_object_or_404(CustomUser.all_users, pk=user_id)
    format_type = request.GET.get('format', 'csv').lower()
    period = request.GET.get('period', 'week')
    start_date_str = request.GET.get('start_date')
    end_date_str = request.GET.get('end_date')

    start_date, end_date, period_name = _parse_period_dates(period, start_date_str, end_date_str)

    qs = Attendance.objects.filter(user=user)
    perm_qs = WorkerPermissionDay.objects.filter(user=user)
    if start_date:
        qs = qs.filter(date__gte=start_date)
        perm_qs = perm_qs.filter(date__gte=start_date)
    if end_date:
        qs = qs.filter(date__lte=end_date)
        perm_qs = perm_qs.filter(date__lte=end_date)

    perm_dates = set(perm_qs.values_list('date', flat=True))
    records = list(qs.order_by('date', 'check_in'))

    # Determinar el primer bloque con entrada válida por día para etiquetar el retardo
    records_by_date = defaultdict(list)
    for r in records:
        records_by_date[r.date].append(r)

    tardy_record_ids = set()
    punctual_record_ids = set()
    for day, day_recs in records_by_date.items():
        valid_recs = [r for r in day_recs if r.check_in is not None and r.status not in ('ABS', 'JUS')]
        if not valid_recs:
            continue
        first_rec = min(valid_recs, key=lambda rec: rec.check_in)
        is_tardy, _ = Attendance.evaluate_day_tardiness(user, day_recs, has_leave=(day in perm_dates))
        if is_tardy:
            tardy_record_ids.add(first_rec.id)
        elif day not in perm_dates:
            punctual_record_ids.add(first_rec.id)

    metrics = _compute_user_metrics(user, start_date=start_date, end_date=end_date)

    headers = ['Fecha', 'Hora Entrada', 'Hora Salida', 'Estado', 'Retardo']
    rows = []
    for r in records:
        if r.id in tardy_record_ids:
            tardy_label = 'Sí (Retardo)'
        elif r.id in punctual_record_ids:
            tardy_label = 'No'
        else:
            tardy_label = '-'
        rows.append([
            r.date.strftime('%d/%m/%Y'),
            r.check_in.strftime('%I:%M %p') if r.check_in else '--:--',
            r.check_out.strftime('%I:%M %p') if r.check_out else '--:--',
            r.get_status_display(),
            tardy_label,
        ])

    filename = f"reporte_asistencia_{user.identity_card}_{timezone.localdate().strftime('%Y%m%d')}"
    title = f'Reporte Individual de Asistencia: {user.full_name}'
    subtitle = (
        f"Cédula: V-{user.identity_card} | Cargo: {user.get_position_display()} | "
        f"Horario: {user.get_work_schedule_display()}\n"
        f"Periodo: {period_name} | Días Asistidos: {metrics['total_days_attended']} | "
        f"Horas Completadas: {metrics['total_hours']} hs | Retardos: {metrics['total_tardies']}"
    )

    if format_type == 'pdf':
        return _generate_pdf(filename, title, subtitle, headers, rows)
    if format_type == 'xlsx':
        return _generate_excel_ods(filename, headers, rows, is_ods=False)
    if format_type == 'ods':
        return _generate_excel_ods(filename, headers, rows, is_ods=True)
    return _generate_csv(filename, headers, rows)


# --- MÓDULO DE PERMISOS Y VACACIONES ---

@admin_required
def permission_list(request):
    """Listado de permisos y vacaciones asignados al personal."""
    search_query = request.GET.get('q', '').strip()
    leave_type = request.GET.get('leave_type', '').strip()

    qs = WorkerPermission.objects.select_related('user', 'created_by').prefetch_related('days').all()
    if search_query:
        qs = qs.filter(
            Q(user__full_name__icontains=search_query)
            | Q(user__identity_card__icontains=search_query)
            | Q(reason__icontains=search_query)
        )
    if leave_type in ('PER', 'VAC'):
        qs = qs.filter(leave_type=leave_type)

    paginator = Paginator(qs, 15)
    page_obj = paginator.get_page(request.GET.get('page', 1))

    return render(request, 'attendance/permission_list.html', {
        'page_obj': page_obj,
        'search_query': search_query,
        'leave_type': leave_type,
    })


@admin_required
def permission_create(request):
    """Asigna un permiso o periodo de vacaciones a un trabajador."""
    if request.method == 'POST':
        form = WorkerPermissionForm(request.POST)
        if form.is_valid():
            perm = form.save(created_by=request.user)
            messages.success(
                request,
                f"{perm.get_leave_type_display()} registrado para '{perm.user.full_name}'.",
            )
            return redirect('permission_list')
        else:
            messages.error(request, 'Por favor, corrige los errores señalados en el formulario.')
    else:
        form = WorkerPermissionForm()

    return render(request, 'attendance/permission_form.html', {
        'form': form,
        'title': 'Asignar Permiso o Vacaciones',
        'editing': False,
    })


@admin_required
def permission_edit(request, permission_id):
    """Edita un permiso o periodo de vacaciones existente."""
    perm = get_object_or_404(WorkerPermission, pk=permission_id)
    if request.method == 'POST':
        form = WorkerPermissionForm(request.POST, instance=perm)
        if form.is_valid():
            perm = form.save()
            messages.success(
                request,
                f"{perm.get_leave_type_display()} de '{perm.user.full_name}' actualizado exitosamente.",
            )
            return redirect('permission_list')
        else:
            messages.error(request, 'Por favor, corrige los errores señalados en el formulario.')
    else:
        form = WorkerPermissionForm(instance=perm)

    return render(request, 'attendance/permission_form.html', {
        'form': form,
        'title': f'Editar {perm.get_leave_type_display()}: {perm.user.full_name}',
        'editing': True,
        'permission_obj': perm,
    })


@admin_required
def permission_delete(request, permission_id):
    """Elimina un permiso o vacación registrado."""
    perm = get_object_or_404(WorkerPermission, pk=permission_id)
    if request.method == 'POST':
        user_name = perm.user.full_name
        leave_label = perm.get_leave_type_display()
        perm.delete()
        messages.success(request, f"{leave_label} de '{user_name}' eliminado exitosamente.")
    return redirect('permission_list')


@login_required
def verify_admin_password(request):
    """Verifica la contraseña del administrador al desbloquear la pantalla de suspensión."""
    if request.method == 'POST':
        if request.user.role != 'admin':
            return JsonResponse({'success': False, 'message': 'No autorizado.'}, status=403)
        try:
            data = json.loads(request.body)
            password = data.get('password', '')
        except Exception:
            password = request.POST.get('password', '')

        if request.user.check_password(password):
            return JsonResponse({'success': True})
        return JsonResponse({'success': False, 'message': 'Contraseña incorrecta.'})
    return JsonResponse({'success': False, 'message': 'Método no permitido.'}, status=405)
