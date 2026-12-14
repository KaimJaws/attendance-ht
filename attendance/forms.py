import datetime

from django import forms
from django.utils import timezone
from .models import Attendance, CustomUser, SystemConfig, WorkerPermission, WorkerPermissionDay

INPUT_CSS = (
    'w-full px-4 py-2.5 border rounded-xl focus:outline-none focus:ring-2 '
    'focus:ring-ui-sky bg-slate-50 border-slate-300 text-slate-800 transition duration-150'
)
CHECKBOX_CSS = 'rounded text-ui-skyDark focus:ring-ui-sky h-5 w-5 border-slate-300'


POSITION_OPTGROUPS = tuple(
    (group_name, tuple((pos, pos) for pos in positions))
    for group_name, positions in CustomUser.POSITION_GROUPS
)


class CustomUserForm(forms.ModelForm):
    position = forms.ChoiceField(
        label='Cargo Institucional',
        choices=POSITION_OPTGROUPS,
        required=False,
        widget=forms.Select(attrs={
            'class': INPUT_CSS,
            'id': 'id_position',
        }),
    )
    use_custom_position = forms.BooleanField(
        label='Ingresar cargo personalizado',
        required=False,
        widget=forms.CheckboxInput(attrs={
            'class': 'sr-only peer',
            'id': 'id_use_custom_position',
        }),
    )
    custom_position = forms.CharField(
        label='Nombre del Cargo Personalizado',
        max_length=100,
        required=False,
        widget=forms.TextInput(attrs={
            'class': INPUT_CSS,
            'placeholder': 'Ej: Auxiliar de Biblioteca, Promotor(a) Cultural...',
            'id': 'id_custom_position',
        }),
    )
    password = forms.CharField(
        label='Contraseña (solo Administradores)',
        widget=forms.PasswordInput(attrs={
            'class': INPUT_CSS,
            'placeholder': 'Dejar en blanco para mantener la actual (al editar)',
            'id': 'id_password',
        }),
        required=False,
    )

    class Meta:
        model = CustomUser
        fields = [
            'email', 'identity_card', 'full_name', 'phone_number',
            'position', 'work_schedule', 'role', 'registers_attendance',
            'address', 'academic_background', 'is_studying', 'current_study_program',
            'is_active',
        ]
        labels = {
            'email': 'Correo Electrónico',
            'identity_card': 'Cédula de Identidad (1 a 8 dígitos)',
            'full_name': 'Nombre Completo',
            'phone_number': 'Número de Teléfono',
            'position': 'Cargo Institucional',
            'work_schedule': 'Horario / Turno',
            'role': 'Rol de Acceso al Sistema',
            'registers_attendance': '¿Registra Asistencia en el Reloj?',
            'address': 'Dirección de Habitación',
            'academic_background': 'Formación Académica / Profesional',
            'is_studying': '¿Está cursando estudios actualmente?',
            'current_study_program': 'Programa / Estudio en Curso',
            'is_active': 'Trabajador Activo',
        }
        widgets = {
            'email': forms.EmailInput(attrs={
                'class': INPUT_CSS,
                'placeholder': 'trabajador@ebhumbertotejera.edu.ve',
            }),
            'identity_card': forms.TextInput(attrs={
                'class': INPUT_CSS,
                'placeholder': '12345678',
                'maxlength': '8',
            }),
            'full_name': forms.TextInput(attrs={
                'class': INPUT_CSS,
                'placeholder': 'Ej: María Elena Dugarte',
            }),
            'phone_number': forms.TextInput(attrs={
                'class': INPUT_CSS,
                'placeholder': '+584140000000',
            }),
            'work_schedule': forms.Select(attrs={
                'class': INPUT_CSS,
                'id': 'id_work_schedule',
            }),
            'role': forms.Select(attrs={
                'class': INPUT_CSS,
                'id': 'id_role',
            }),
            'registers_attendance': forms.CheckboxInput(attrs={
                'class': 'sr-only peer',
                'id': 'id_registers_attendance',
            }),
            'address': forms.Textarea(attrs={
                'class': INPUT_CSS,
                'rows': 2,
                'placeholder': 'Dirección completa del trabajador',
            }),
            'academic_background': forms.Textarea(attrs={
                'class': INPUT_CSS,
                'rows': 2,
                'placeholder': 'Ej: Licenciado(a) en Educación Integral, TSU en Administración...',
            }),
            'is_studying': forms.CheckboxInput(attrs={
                'class': 'sr-only peer',
                'id': 'id_is_studying',
            }),
            'current_study_program': forms.TextInput(attrs={
                'class': INPUT_CSS,
                'placeholder': 'Ej: Maestría en Gerencia Educativa (ULA)',
                'id': 'id_current_study_program',
            }),
            'is_active': forms.CheckboxInput(attrs={
                'class': CHECKBOX_CSS,
                'id': 'id_is_active',
            }),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        predefined_positions = dict(CustomUser.POSITION_CHOICES)
        if self.instance and self.instance.pk and self.instance.position:
            if self.instance.position not in predefined_positions:
                self.initial['use_custom_position'] = True
                self.initial['custom_position'] = self.instance.position
                self.initial['position'] = 'Docente'

    def clean(self):
        cleaned_data = super().clean() or {}
        password = cleaned_data.get('password')
        role = cleaned_data.get('role')
        use_custom = cleaned_data.get('use_custom_position')
        custom_position = (cleaned_data.get('custom_position') or '').strip()
        selected_position = (cleaned_data.get('position') or '').strip()

        if use_custom:
            if not custom_position:
                self.add_error('custom_position', 'Debe ingresar el nombre del cargo personalizado.')
            else:
                cleaned_data['position'] = custom_position
        else:
            if not selected_position:
                self.add_error('position', 'Debe seleccionar un cargo institucional.')
            else:
                cleaned_data['position'] = selected_position

        if role == 'admin':
            if not self.instance.pk and not password:
                self.add_error('password', 'La contraseña es obligatoria para registrar un nuevo administrador.')
        else:
            cleaned_data['password'] = ''
            cleaned_data['registers_attendance'] = True

        is_studying = cleaned_data.get('is_studying')
        if not is_studying:
            cleaned_data['current_study_program'] = None

        return cleaned_data

    def save(self, commit=True):
        user = super().save(commit=False)
        password = self.cleaned_data.get('password')

        if user.role == 'admin':
            user.is_staff = True
            user.is_superuser = True
            if password:
                user.set_password(password)
        else:
            user.is_staff = False
            user.is_superuser = False
            user.registers_attendance = True
            user.set_unusable_password()

        if commit:
            user.save()
        return user


class SystemConfigForm(forms.ModelForm):
    max_checkout_time = forms.TimeField(
        required=False,
        label='Hora Máxima de Salida (Cierre Automático)',
        widget=forms.TimeInput(attrs={
            'type': 'time',
            'class': INPUT_CSS,
        }),
    )

    class Meta:
        model = SystemConfig
        fields = ['max_checkout_time', 'idle_timeout_minutes']
        labels = {
            'idle_timeout_minutes': 'Tiempo de Suspensión por Inactividad (Minutos, Máx. 60 min)',
        }
        widgets = {
            'idle_timeout_minutes': forms.NumberInput(attrs={
                'class': INPUT_CSS,
                'min': 1,
                'max': 60,
                'required': True,
                'placeholder': '30',
            }),
        }

    def clean(self):
        cleaned_data = super().clean() or {}
        max_checkout_time = cleaned_data.get('max_checkout_time')
        if not max_checkout_time and self.instance and self.instance.pk and self.instance.max_checkout_time:
            cleaned_data['max_checkout_time'] = self.instance.max_checkout_time
        return cleaned_data

    def clean_idle_timeout_minutes(self):
        val = self.cleaned_data.get('idle_timeout_minutes')
        if val is None:
            raise forms.ValidationError('El tiempo de suspensión por inactividad es obligatorio.')
        if val < 1 or val > 60:
            raise forms.ValidationError('El tiempo de suspensión debe estar entre 1 y 60 minutos (máximo 1 hora).')
        return val


TIME_INPUT_FORMATS_12_24 = ['%I:%M %p', '%I:%M%p', '%H:%M', '%H:%M:%S']


class AttendanceForm(forms.ModelForm):
    check_in = forms.TimeField(
        label='Hora de Entrada',
        required=False,
        input_formats=TIME_INPUT_FORMATS_12_24,
        widget=forms.TimeInput(format='%I:%M %p', attrs={
            'type': 'text',
            'class': f'{INPUT_CSS} font-mono uppercase time-12h-input',
            'id': 'id_check_in',
            'placeholder': 'hh:mm AM/PM (Ej: 07:45 AM)',
            'maxlength': '8',
            'autocomplete': 'off',
        }),
    )
    check_out = forms.TimeField(
        label='Hora de Salida',
        required=False,
        input_formats=TIME_INPUT_FORMATS_12_24,
        widget=forms.TimeInput(format='%I:%M %p', attrs={
            'type': 'text',
            'class': f'{INPUT_CSS} font-mono uppercase time-12h-input',
            'id': 'id_check_out',
            'placeholder': 'hh:mm AM/PM (Ej: 01:30 PM)',
            'maxlength': '8',
            'autocomplete': 'off',
        }),
    )
    reason = forms.CharField(
        widget=forms.Textarea(attrs={
            'rows': 2,
            'class': INPUT_CSS,
            'placeholder': 'Describa detalladamente el motivo de este cambio o creación manual',
        }),
        label='Motivo del Cambio',
        required=True,
    )

    class Meta:
        model = Attendance
        fields = ['check_in', 'check_out', 'status']
        labels = {
            'check_in': 'Hora de Entrada',
            'check_out': 'Hora de Salida',
            'status': 'Estado de la Asistencia',
        }
        widgets = {
            'status': forms.Select(attrs={
                'class': INPUT_CSS,
            }),
        }

    def clean(self):
        cleaned_data = super().clean() or {}
        check_in = cleaned_data.get('check_in')
        check_out = cleaned_data.get('check_out')
        status = cleaned_data.get('status')

        # 1. Coherencia temporal básica
        if not check_in and check_out:
            self.add_error('check_out', 'No se puede registrar una hora de salida sin una hora de entrada previa.')

        if check_in and check_out and check_out < check_in:
            self.add_error('check_out', 'La hora de salida no puede ser anterior a la hora de entrada.')

        # 2. Restricción de 'ABS' y 'JUS'
        if (check_in or check_out) and status == 'ABS':
            self.add_error('status', 'No se puede marcar el estado como Ausente (ABS) si existen registros de entrada o salida.')

        if (check_in or check_out) and status == 'JUS':
            self.add_error('status', 'El estado Justificado (JUS) no permite ingresar hora de entrada ni de salida.')

        # 3. Restricción de 'NCO'
        if status == 'NCO' and check_out:
            self.add_error('status', 'El estado Sin Salida (NCO) solo es válido si la hora de salida está vacía.')

        user = self.instance.user if hasattr(self.instance, 'user') and self.instance.user else None
        date = self.instance.date if hasattr(self.instance, 'date') and self.instance.date else None
        today = timezone.localdate()

        # 4. Si solo hay entrada en una fecha distinta a hoy y estado está en CI o vacío -> NCO
        if check_in and not check_out and date and date != today:
            if status == 'CI' or not status:
                cleaned_data['status'] = 'NCO'
                status = 'NCO'

        # 5. Validación de solapamientos y consistencia NCO respecto a bloques del mismo día
        if user and date:
            day_records = list(Attendance.objects.filter(user=user, date=date).order_by('check_in', 'id'))
            if self.instance.pk:
                day_records = [r for r in day_records if r.pk != self.instance.pk]

            if check_in:
                # Prohibir solapamiento con bloques previos
                prev_records = [r for r in day_records if r.check_in and r.check_in <= check_in]
                if prev_records:
                    last_prev = prev_records[-1]
                    if last_prev.check_in == check_in:
                        self.add_error(
                            'check_in',
                            f'Ya existe otra marca registrada con la misma hora de entrada ({check_in.strftime("%I:%M %p")}).',
                        )
                    elif last_prev.check_out and check_in < last_prev.check_out:
                        self.add_error(
                            'check_in',
                            f'La hora de entrada ({check_in.strftime("%I:%M %p")}) no puede ser anterior a la hora de salida de la marca previa ({last_prev.check_out.strftime("%I:%M %p")}).',
                        )

                # Prohibir solapamiento hacia adelante si hay bloques posteriores
                if check_out:
                    next_records = [r for r in day_records if r.check_in and r.check_in > check_in]
                    if next_records:
                        first_next = next_records[0]
                        if check_out > first_next.check_in:
                            self.add_error(
                                'check_out',
                                f'La hora de salida ({check_out.strftime("%I:%M %p")}) se solapa con la entrada de la marca siguiente ({first_next.check_in.strftime("%I:%M %p")}).',
                            )

            # Reglas alrededor de registros NCO existentes
            nco_records = [r for r in day_records if r.status == 'NCO']
            for nco_rec in nco_records:
                if nco_rec.check_in:
                    if check_in and check_in >= nco_rec.check_in:
                        self.add_error(
                            'check_in',
                            f'No se puede añadir/modificar una marca posterior a un registro Sin Salida (NCO) a las {nco_rec.check_in.strftime("%I:%M %p")}. Solo se permiten marcas completas con horario anterior a esa hora.',
                        )
                    elif check_out and check_out >= nco_rec.check_in:
                        self.add_error(
                            'check_out',
                            f'La hora de salida debe ser estrictamente menor a la hora de entrada del registro NCO ({nco_rec.check_in.strftime("%I:%M %p")}).',
                        )
                    elif check_in and not check_out and check_in < nco_rec.check_in:
                        self.add_error(
                            'check_out',
                            f'Para añadir una marca anterior a un registro NCO ({nco_rec.check_in.strftime("%I:%M %p")}), debe ingresar tanto la hora de entrada como la hora de salida.',
                        )

            # NCO solo puede asignarse en el primer o último bloque del día
            if status == 'NCO':
                temp_records = list(day_records)
                if check_in:
                    inserted = False
                    for idx, r in enumerate(temp_records):
                        if r.check_in and r.check_in > check_in:
                            temp_records.insert(idx, self.instance)
                            inserted = True
                            break
                    if not inserted:
                        temp_records.append(self.instance)
                else:
                    temp_records.append(self.instance)

                is_first = (temp_records[0] == self.instance) if temp_records else True
                is_last = (temp_records[-1] == self.instance) if temp_records else True

                if not (is_first or is_last):
                    self.add_error(
                        'status',
                        'El estado Sin Salida (NCO) solo se puede asignar en el primer o último bloque del día.',
                    )

        # 6. Deducción coherente de estado final
        status = cleaned_data.get('status')
        if status == 'JUS':
            cleaned_data['check_in'] = None
            cleaned_data['check_out'] = None
            cleaned_data['status'] = 'JUS'
        elif check_in and not check_out:
            if status not in ['CI', 'NCO']:
                cleaned_data['status'] = 'CI'
        elif check_in and check_out:
            cleaned_data['status'] = 'CO'
        elif not check_in and not check_out:
            cleaned_data['status'] = 'ABS'

        return cleaned_data


class WorkerPermissionForm(forms.ModelForm):
    single_date = forms.DateField(
        label='Fecha del Permiso / Vacación',
        required=False,
        widget=forms.DateInput(attrs={
            'type': 'date',
            'class': INPUT_CSS,
            'id': 'id_single_date',
        }),
    )
    specific_dates = forms.CharField(
        label='Días Específicos Seleccionados',
        required=False,
        widget=forms.HiddenInput(attrs={'id': 'id_specific_dates'}),
    )

    class Meta:
        model = WorkerPermission
        fields = ['user', 'leave_type', 'date_mode', 'start_date', 'end_date', 'reason']
        labels = {
            'user': 'Trabajador',
            'leave_type': 'Tipo',
            'date_mode': 'Modalidad de Fechas',
            'start_date': 'Fecha de Inicio',
            'end_date': 'Fecha de Fin',
            'reason': 'Motivo / Observación',
        }
        widgets = {
            'user': forms.Select(attrs={
                'class': INPUT_CSS,
                'id': 'id_perm_user',
            }),
            'leave_type': forms.Select(attrs={
                'class': INPUT_CSS,
                'id': 'id_leave_type',
            }),
            'date_mode': forms.Select(attrs={
                'class': INPUT_CSS,
                'id': 'id_date_mode',
            }),
            'start_date': forms.DateInput(attrs={
                'type': 'date',
                'class': INPUT_CSS,
                'id': 'id_start_date',
            }),
            'end_date': forms.DateInput(attrs={
                'type': 'date',
                'class': INPUT_CSS,
                'id': 'id_end_date',
            }),
            'reason': forms.Textarea(attrs={
                'class': INPUT_CSS,
                'rows': 3,
                'placeholder': 'Describa el motivo del permiso o periodo vacacional',
            }),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['user'].queryset = CustomUser.objects.all().order_by('full_name')
        self.fields['start_date'].required = False
        self.fields['end_date'].required = False

        if self.instance and self.instance.pk:
            dates = self.instance.get_dates_list()
            if self.instance.date_mode == 'single' and dates:
                self.initial['single_date'] = dates[0].strftime('%Y-%m-%d')
            elif self.instance.date_mode == 'range' and dates:
                self.initial['start_date'] = dates[0].strftime('%Y-%m-%d')
                self.initial['end_date'] = dates[-1].strftime('%Y-%m-%d')
            elif self.instance.date_mode == 'multiple' and dates:
                self.initial['specific_dates'] = ','.join(d.strftime('%Y-%m-%d') for d in dates)

    def clean(self):
        cleaned_data = super().clean() or {}
        user = cleaned_data.get('user')
        date_mode = cleaned_data.get('date_mode')
        single_date = cleaned_data.get('single_date')
        start_date = cleaned_data.get('start_date')
        end_date = cleaned_data.get('end_date')
        specific_raw = (cleaned_data.get('specific_dates') or '').strip()

        resolved_dates = []
        if date_mode == 'single':
            if not single_date:
                self.add_error('single_date', 'Debe seleccionar la fecha.')
            else:
                resolved_dates = [single_date]
        elif date_mode == 'range':
            if not start_date:
                self.add_error('start_date', 'Debe seleccionar la fecha de inicio.')
            if not end_date:
                self.add_error('end_date', 'Debe seleccionar la fecha de fin.')
            if start_date and end_date:
                if end_date < start_date:
                    self.add_error('end_date', 'La fecha de fin no puede ser anterior a la fecha de inicio.')
                elif (end_date - start_date).days > 366:
                    self.add_error('end_date', 'El periodo no puede exceder 366 días.')
                else:
                    delta = (end_date - start_date).days
                    resolved_dates = [start_date + datetime.timedelta(days=i) for i in range(delta + 1)]
        elif date_mode == 'multiple':
            tokens = [t.strip() for t in specific_raw.split(',') if t.strip()]
            if not tokens:
                self.add_error('specific_dates', 'Debe agregar al menos un día específico.')
            else:
                parsed = []
                for token in tokens:
                    try:
                        parsed.append(datetime.datetime.strptime(token, '%Y-%m-%d').date())
                    except ValueError:
                        self.add_error('specific_dates', f'Fecha inválida detectada: {token}')
                        break
                resolved_dates = sorted(set(parsed))

        if user and resolved_dates and not self.errors:
            conflicts = WorkerPermissionDay.objects.filter(user=user, date__in=resolved_dates)
            if self.instance and self.instance.pk:
                conflicts = conflicts.exclude(permission=self.instance)
            conflict_dates = list(conflicts.values_list('date', flat=True).order_by('date')[:5])
            if conflict_dates:
                formatted = ', '.join(d.strftime('%d/%m/%Y') for d in conflict_dates)
                self.add_error(
                    None,
                    f'El trabajador ya tiene un permiso o vacación asignado en las fechas: {formatted}.',
                )

        cleaned_data['resolved_dates'] = resolved_dates
        return cleaned_data

    def save(self, commit=True, created_by=None):
        perm = super().save(commit=False)
        resolved_dates = self.cleaned_data.get('resolved_dates', [])
        if resolved_dates:
            perm.start_date = resolved_dates[0]
            perm.end_date = resolved_dates[-1]
        if created_by and not perm.pk:
            perm.created_by = created_by
        if commit:
            perm.save()
            perm.sync_days(resolved_dates)
        return perm
