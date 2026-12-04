from django import forms
from django.utils import timezone
from .models import Attendance, CustomUser, SystemConfig

INPUT_CSS = (
    'w-full px-4 py-2.5 border rounded-xl focus:outline-none focus:ring-2 '
    'focus:ring-eb-blue bg-slate-50 border-slate-300 text-slate-800 transition duration-150'
)
CHECKBOX_CSS = 'rounded text-eb-blue focus:ring-eb-blue h-5 w-5 border-slate-300'


class CustomUserForm(forms.ModelForm):
    password = forms.CharField(
        label='Contraseña',
        widget=forms.PasswordInput(attrs={
            'class': INPUT_CSS,
            'placeholder': 'Dejar en blanco para mantener la actual (al editar)',
        }),
        required=False,
    )

    class Meta:
        model = CustomUser
        fields = [
            'email', 'identity_card', 'full_name', 'phone_number',
            'position', 'role', 'registers_attendance',
            'address', 'academic_background', 'is_studying', 'current_study_program',
            'is_active',
        ]
        labels = {
            'email': 'Correo Electrónico',
            'identity_card': 'Cédula de Identidad (1 a 8 dígitos)',
            'full_name': 'Nombre Completo',
            'phone_number': 'Número de Teléfono',
            'position': 'Cargo Institucional',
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
            'position': forms.Select(attrs={
                'class': INPUT_CSS,
                'id': 'id_position',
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

    def clean(self):
        cleaned_data = super().clean() or {}
        password = cleaned_data.get('password')
        role = cleaned_data.get('role')

        if not self.instance.pk and not password:
            self.add_error('password', 'La contraseña es obligatoria para registrar un nuevo trabajador.')

        is_studying = cleaned_data.get('is_studying')
        if not is_studying:
            cleaned_data['current_study_program'] = None

        if role == 'worker':
            cleaned_data['registers_attendance'] = True

        return cleaned_data

    def save(self, commit=True):
        user = super().save(commit=False)
        password = self.cleaned_data.get('password')
        if password:
            user.set_password(password)

        if user.role == 'admin':
            user.is_staff = True
            user.is_superuser = True
        else:
            user.is_staff = False
            user.is_superuser = False
            user.registers_attendance = True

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


class AttendanceForm(forms.ModelForm):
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
            'check_in': forms.TimeInput(format='%H:%M', attrs={
                'type': 'time',
                'class': INPUT_CSS,
            }),
            'check_out': forms.TimeInput(format='%H:%M', attrs={
                'type': 'time',
                'class': INPUT_CSS,
            }),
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

        # 2. Restricción de 'ABS'
        if (check_in or check_out) and status == 'ABS':
            self.add_error('status', 'No se puede marcar el estado como Ausente (ABS) si existen registros de entrada o salida.')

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
                            f'Ya existe otra marca registrada con la misma hora de entrada ({check_in.strftime("%H:%M")}).',
                        )
                    elif last_prev.check_out and check_in < last_prev.check_out:
                        self.add_error(
                            'check_in',
                            f'La hora de entrada ({check_in.strftime("%H:%M")}) no puede ser anterior a la hora de salida de la marca previa ({last_prev.check_out.strftime("%H:%M")}).',
                        )

                # Prohibir solapamiento hacia adelante si hay bloques posteriores
                if check_out:
                    next_records = [r for r in day_records if r.check_in and r.check_in > check_in]
                    if next_records:
                        first_next = next_records[0]
                        if check_out > first_next.check_in:
                            self.add_error(
                                'check_out',
                                f'La hora de salida ({check_out.strftime("%H:%M")}) se solapa con la entrada de la marca siguiente ({first_next.check_in.strftime("%H:%M")}).',
                            )

            # Reglas alrededor de registros NCO existentes
            nco_records = [r for r in day_records if r.status == 'NCO']
            for nco_rec in nco_records:
                if nco_rec.check_in:
                    if check_in and check_in >= nco_rec.check_in:
                        self.add_error(
                            'check_in',
                            f'No se puede añadir/modificar una marca posterior a un registro Sin Salida (NCO) a las {nco_rec.check_in.strftime("%H:%M")}. Solo se permiten marcas completas con horario anterior a esa hora.',
                        )
                    elif check_out and check_out >= nco_rec.check_in:
                        self.add_error(
                            'check_out',
                            f'La hora de salida debe ser estrictamente menor a la hora de entrada del registro NCO ({nco_rec.check_in.strftime("%H:%M")}).',
                        )
                    elif check_in and not check_out and check_in < nco_rec.check_in:
                        self.add_error(
                            'check_out',
                            f'Para añadir una marca anterior a un registro NCO ({nco_rec.check_in.strftime("%H:%M")}), debe ingresar tanto la hora de entrada como la hora de salida.',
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
        if check_in and not check_out:
            if status not in ['CI', 'NCO']:
                cleaned_data['status'] = 'CI'
        elif check_in and check_out:
            cleaned_data['status'] = 'CO'
        elif not check_in and not check_out:
            cleaned_data['status'] = 'ABS'

        return cleaned_data
