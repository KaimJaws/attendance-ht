import datetime
import uuid

from django.contrib.auth.models import AbstractBaseUser, BaseUserManager, PermissionsMixin
from django.core.validators import MaxValueValidator, MinValueValidator, RegexValidator
from django.db import models
from django.utils import timezone


class ActiveUserManager(BaseUserManager):
    """
    Manager por defecto que filtra automáticamente los trabajadores retirados (is_deleted=False).
    """

    def get_queryset(self):
        return super().get_queryset().filter(is_deleted=False)

    def create_user(self, email, identity_card, full_name, password=None, **extra_fields):
        if not email:
            raise ValueError('El correo electrónico es obligatorio.')
        if not identity_card:
            raise ValueError('La cédula de identidad es obligatoria.')
        if not full_name:
            raise ValueError('El nombre completo es obligatorio.')

        email = self.normalize_email(email)
        extra_fields.setdefault('role', 'worker')
        if extra_fields.get('role') == 'worker':
            extra_fields.setdefault('registers_attendance', True)

        user = self.model(
            email=email,
            identity_card=identity_card,
            full_name=full_name,
            **extra_fields,
        )
        if password:
            user.set_password(password)
        else:
            user.set_unusable_password()
        user.save(using=self._db)
        return user

    def create_superuser(self, email, identity_card, full_name, password=None, **extra_fields):
        extra_fields.setdefault('is_staff', True)
        extra_fields.setdefault('is_superuser', True)
        extra_fields.setdefault('role', 'admin')
        extra_fields.setdefault('position', 'Director(a)')

        if extra_fields.get('is_staff') is not True:
            raise ValueError('El superusuario debe tener is_staff=True.')
        if extra_fields.get('is_superuser') is not True:
            raise ValueError('El superusuario debe tener is_superuser=True.')

        return self.create_user(email, identity_card, full_name, password, **extra_fields)


class AllUsersManager(models.Manager):
    """
    Manager sin filtro de retiro lógico para acceder a todo el personal, incluido el retirado.
    """
    pass


class CustomUser(AbstractBaseUser, PermissionsMixin):
    """
    Modelo de usuario personalizado para el personal de la Escuela Bolivariana 'Humberto Tejera'.
    """

    ROLE_CHOICES = (
        ('admin', 'Administrador'),
        ('worker', 'Trabajador'),
    )

    SCHEDULE_CHOICES = (
        ('matutino', 'Matutino'),
        ('vespertino', 'Vespertino'),
    )

    TARDINESS_CUTOFFS = {
        'matutino': datetime.time(7, 45, 0),
        'vespertino': datetime.time(10, 15, 0),
    }

    POSITION_GROUPS = (
        ('Dirección', (
            'Director(a)',
            'Secretaría',
        )),
        ('Área Administrativa y Operativa', (
            'Subdirector(a) Administrativo(a)',
            'Personal Administrativo',
            'Personal Operativo (Obrero)',
            'Cocinera / Personal de Cocina (CNAE)',
            'Vigilante',
        )),
        ('Área Académica y Docente', (
            'Subdirector(a) Académico(a)',
            'Coordinador(a) de Nivel / Modalidad',
            'Coordinador(a) de Control de Estudio y Evaluación',
            'Coordinador(a) de Bienestar y Orientación Estudiantil',
            'Coordinador(a) Seccional',
            'Docente',
            'Especialista',
        )),
        ('Área Técnica', (
            'Subdirector(a) Técnico(a)',
            'Coordinador(a) de Pasantías',
            'Coordinador(a) del Bloque Profesional',
        )),
    )

    POSITION_CHOICES = tuple(
        (pos, pos)
        for _, positions in POSITION_GROUPS
        for pos in positions
    )

    email = models.EmailField(unique=True, null=False, blank=False)
    identity_card = models.CharField(
        max_length=8,
        unique=True,
        validators=[
            RegexValidator(
                regex=r'^\d{1,8}$',
                message='La cédula debe contener solo números y tener entre 1 y 8 dígitos.',
            )
        ],
    )
    full_name = models.CharField(max_length=200, null=False, blank=False)
    phone_number = models.CharField(max_length=15, null=True, blank=True)
    address = models.TextField(null=True, blank=True)

    # Perfil académico / profesional
    academic_background = models.TextField(null=True, blank=True)
    is_studying = models.BooleanField(default=False)
    current_study_program = models.CharField(max_length=250, null=True, blank=True)

    # Cargo institucional (acepta cargos del organigrama MPPE o personalizados)
    position = models.CharField(
        max_length=100,
        default='Docente',
        verbose_name='Cargo Institucional',
    )

    # Turno / horario para control de retardos
    work_schedule = models.CharField(
        max_length=15,
        choices=SCHEDULE_CHOICES,
        default='matutino',
        verbose_name='Horario / Turno',
    )

    # Identificador QR único para lectura futura de asistencia
    qr_token = models.UUIDField(
        default=uuid.uuid4,
        unique=True,
        editable=False,
        verbose_name='Token QR',
    )

    # Acceso y marcación de asistencia
    role = models.CharField(max_length=10, choices=ROLE_CHOICES, default='worker')
    registers_attendance = models.BooleanField(
        default=True,
        verbose_name='¿Registra Asistencia?',
    )

    # Soft Delete
    is_deleted = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(default=False)
    is_superuser = models.BooleanField(default=False)

    objects = ActiveUserManager()
    all_users = AllUsersManager()

    USERNAME_FIELD = 'email'
    REQUIRED_FIELDS = ['identity_card', 'full_name']

    def __str__(self):
        return f"{self.full_name} ({self.identity_card})"

    def get_position_display(self):
        return self.position

    def get_tardiness_cutoff(self):
        """Retorna la hora máxima puntual (ya con 15 min incluidos) según el turno."""
        return self.TARDINESS_CUTOFFS.get(self.work_schedule, datetime.time(7, 45, 0))

    def soft_delete(self):
        """Marca al trabajador como retirado lógicamente sin eliminar su historial."""
        self.is_deleted = True
        self.is_active = False
        self.save()


class SystemConfig(models.Model):
    """
    Configuración global de parámetros de asistencia y seguridad por inactividad.
    """

    max_checkout_time = models.TimeField(default='18:00:00')
    idle_timeout_minutes = models.IntegerField(
        default=30,
        validators=[MinValueValidator(1), MaxValueValidator(60)],
        verbose_name='Tiempo de suspensión por inactividad (minutos)',
    )

    def __str__(self):
        return (
            f"Configuración del Sistema - Hora Máxima: {self.max_checkout_time} - "
            f"Suspensión: {self.idle_timeout_minutes} min"
        )


class Attendance(models.Model):
    """
    Registro de asistencias diarias con soporte multi-marca por trabajador y fecha.
    """

    STATUS_CHOICES = (
        ('CI', 'Firmó entrada (Checked In)'),
        ('CO', 'Asistió completo (Checked Out)'),
        ('NCO', 'No firmó salida (No Checked Out)'),
        ('ABS', 'No asistió (Absent)'),
        ('JUS', 'Falta Justificada (Justificado)'),
    )

    user = models.ForeignKey(CustomUser, on_delete=models.CASCADE, related_name='attendances')
    date = models.DateField(default=timezone.localdate)
    check_in = models.TimeField(null=True, blank=True)
    check_out = models.TimeField(null=True, blank=True)
    status = models.CharField(max_length=3, choices=STATUS_CHOICES, default='CI')

    class Meta:
        ordering = ['date', 'check_in']

    def __str__(self):
        return f"Asistencia de {self.user.full_name} - Fecha: {self.date} - Estado: {self.get_status_display()}"

    @classmethod
    def close_incomplete_attendances(cls):
        """
        Cierra como 'NCO' cualquier registro 'CI' de días anteriores,
        y los del día actual si la hora del servidor supera SystemConfig.max_checkout_time.
        """
        now = timezone.localtime(timezone.now())
        today = now.date()
        current_time = now.time()

        config = SystemConfig.objects.first()
        if not config:
            config = SystemConfig.objects.create()

        limit_time = config.max_checkout_time

        count_yesterday = cls.objects.filter(date__lt=today, status='CI').update(status='NCO')

        count_today = 0
        if current_time > limit_time:
            count_today = cls.objects.filter(date=today, status='CI').update(status='NCO')

        return count_yesterday + count_today

    @classmethod
    def get_last_record_for_date(cls, user, date):
        """Obtiene la última marca registrada para un trabajador en una fecha."""
        return cls.objects.filter(user=user, date=date).order_by('-id').first()

    @classmethod
    def get_all_records_for_date(cls, user, date):
        """Obtiene todas las marcas de un trabajador en una fecha ordenadas por entrada."""
        return cls.objects.filter(user=user, date=date).order_by('check_in')

    @classmethod
    def evaluate_day_tardiness(cls, user, records, has_leave=False):
        """
        Evalúa si el trabajador tuvo retardo en la jornada según su primera entrada
        válida y su horario (Matutino <= 07:45, Vespertino <= 10:15).
        Si tiene permiso/vacaciones activos ese día, no se contabiliza retardo.
        """
        if has_leave:
            return False, None
        valid_check_ins = [
            r.check_in
            for r in records
            if r.check_in is not None and r.status not in ('ABS', 'JUS')
        ]
        if not valid_check_ins:
            return False, None
        first_in = min(valid_check_ins)
        cutoff = user.get_tardiness_cutoff()
        return first_in > cutoff, first_in


class AttendanceChangeLog(models.Model):
    """
    Registro de auditoría para modificaciones y creaciones manuales de asistencia.
    """

    attendance = models.ForeignKey(Attendance, on_delete=models.CASCADE, related_name='change_logs')
    admin_user = models.ForeignKey(CustomUser, on_delete=models.CASCADE, related_name='audit_logs')
    timestamp = models.DateTimeField(auto_now_add=True)
    field_modified = models.CharField(max_length=50)
    old_value = models.CharField(max_length=200, null=True, blank=True)
    new_value = models.CharField(max_length=200, null=True, blank=True)
    reason = models.TextField(null=False, blank=False)

    def __str__(self):
        return f"Log de Cambio #{self.id} - Admin: {self.admin_user.full_name}"


class WorkerPermission(models.Model):
    """
    Registro de permisos y vacaciones asignados al personal institucional.
    """

    LEAVE_TYPE_CHOICES = (
        ('PER', 'De permiso'),
        ('VAC', 'De vacaciones'),
    )
    DATE_MODE_CHOICES = (
        ('single', 'Fecha única'),
        ('range', 'Periodo (Rango de fechas)'),
        ('multiple', 'Días específicos'),
    )

    user = models.ForeignKey(
        CustomUser,
        on_delete=models.CASCADE,
        related_name='permissions',
        verbose_name='Trabajador',
    )
    leave_type = models.CharField(
        max_length=3,
        choices=LEAVE_TYPE_CHOICES,
        default='PER',
        verbose_name='Tipo',
    )
    date_mode = models.CharField(
        max_length=10,
        choices=DATE_MODE_CHOICES,
        default='single',
        verbose_name='Modalidad de Fechas',
    )
    start_date = models.DateField(null=True, blank=True, verbose_name='Fecha de Inicio')
    end_date = models.DateField(null=True, blank=True, verbose_name='Fecha de Fin')
    reason = models.TextField(verbose_name='Motivo / Observación')
    created_by = models.ForeignKey(
        CustomUser,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='created_permissions',
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at', '-id']

    def __str__(self):
        return f"{self.get_leave_type_display()} — {self.user.full_name}"

    def sync_days(self, dates_list):
        """Sincroniza los días normalizados en WorkerPermissionDay."""
        unique_dates = sorted(set(dates_list))
        self.days.all().delete()
        WorkerPermissionDay.objects.bulk_create([
            WorkerPermissionDay(permission=self, user=self.user, date=d)
            for d in unique_dates
        ])
        if unique_dates:
            self.start_date = unique_dates[0]
            self.end_date = unique_dates[-1]
            self.save(update_fields=['start_date', 'end_date'])

    def get_dates_list(self):
        return list(self.days.values_list('date', flat=True).order_by('date'))

    def get_dates_display(self):
        dates = self.get_dates_list()
        if not dates:
            return '-'
        if self.date_mode == 'single' or len(dates) == 1:
            return dates[0].strftime('%d/%m/%Y')
        if self.date_mode == 'range':
            return f"{dates[0].strftime('%d/%m/%Y')} al {dates[-1].strftime('%d/%m/%Y')} ({len(dates)} días)"
        formatted = ', '.join(d.strftime('%d/%m/%Y') for d in dates[:4])
        if len(dates) > 4:
            formatted += f" (+{len(dates) - 4} más)"
        return formatted


class WorkerPermissionDay(models.Model):
    """
    Día individual cubierto por un permiso o vacación para consultas rápidas en matriz y calendario.
    """

    permission = models.ForeignKey(
        WorkerPermission,
        on_delete=models.CASCADE,
        related_name='days',
    )
    user = models.ForeignKey(
        CustomUser,
        on_delete=models.CASCADE,
        related_name='permission_days',
    )
    date = models.DateField(db_index=True)

    class Meta:
        ordering = ['date']
        unique_together = ('permission', 'date')

    def __str__(self):
        return f"{self.user.full_name} — {self.date} ({self.permission.get_leave_type_display()})"
