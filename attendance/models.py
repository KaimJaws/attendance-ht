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
        user.set_password(password)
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

    POSITION_GROUPS = (
        ('Dirección', (
            'Director(a)',
            'Secretaría',
        )),
        ('Área Administrativa y Operativa', (
            'Subdirector(a) Administrativo(a)',
            'Personal Administrativo',
            'Personal Operativo (Obrero)',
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

    # Cargo institucional (Organigrama MPPE y personal obrero)
    position = models.CharField(
        max_length=100,
        choices=POSITION_CHOICES,
        default='Docente',
        verbose_name='Cargo Institucional',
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
