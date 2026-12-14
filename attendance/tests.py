import datetime
import json
from unittest.mock import patch

from django.core import mail
from django.core.management import call_command
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .forms import AttendanceForm, CustomUserForm, WorkerPermissionForm
from .models import (
    Attendance,
    AttendanceChangeLog,
    CustomUser,
    SystemConfig,
    WorkerPermission,
    WorkerPermissionDay,
)
from .qr_utils import generate_qr_png_bytes


class AttendanceSystemTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.config = SystemConfig.objects.create(
            max_checkout_time=datetime.time(18, 0, 0),
            idle_timeout_minutes=20,
        )
        self.admin = CustomUser.objects.create_superuser(
            email='director@ebhumbertotejera.edu.ve',
            identity_card='10000001',
            full_name='Prof. Elena Márquez',
            password='adminpassword123',
            position='Director(a)',
            registers_attendance=False,
        )
        self.worker = CustomUser.objects.create_user(
            email='docente@ebhumbertotejera.edu.ve',
            identity_card='12345678',
            full_name='Luis Alberto Contreras',
            password='workerpassword123',
            position='Docente',
            role='worker',
            registers_attendance=True,
        )
        self.retired_worker = CustomUser.objects.create_user(
            email='retirado@ebhumbertotejera.edu.ve',
            identity_card='87654321',
            full_name='Lucía Fernanda Briceño',
            password='workerpassword123',
            position='Especialista',
            role='worker',
        )
        self.retired_worker.soft_delete()

    def test_healthz_endpoint(self):
        response = self.client.get(reverse('healthz'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {'status': 'ok'})

    def test_search_user_ajax_responses(self):
        # Trabajador activo
        res_ok = self.client.get(reverse('search_user', args=[self.worker.identity_card]))
        self.assertEqual(res_ok.status_code, 200)
        data_ok = res_ok.json()
        self.assertTrue(data_ok['exists'])
        self.assertEqual(data_ok['full_name'], self.worker.full_name)
        self.assertEqual(data_ok['position'], 'Docente')

        # Trabajador retirado (soft deleted)
        res_del = self.client.get(reverse('search_user', args=[self.retired_worker.identity_card]))
        data_del = res_del.json()
        self.assertFalse(data_del['exists'])
        self.assertIn('retirado', data_del['message'].lower())

        # Administrador sin marcación habilitada
        res_adm = self.client.get(reverse('search_user', args=[self.admin.identity_card]))
        data_adm = res_adm.json()
        self.assertFalse(data_adm['exists'])
        self.assertIn('administrador', data_adm['message'].lower())

        # Cédula inexistente
        res_missing = self.client.get(reverse('search_user', args=['99999999']))
        self.assertFalse(res_missing.json()['exists'])

    def test_dual_continuous_attendance_marking(self):
        # 1. Primera marcación del día -> CI
        res1 = self.client.post(reverse('index'), {'identity_card': self.worker.identity_card})
        self.assertRedirects(res1, reverse('index'))
        marks = list(Attendance.objects.filter(user=self.worker).order_by('id'))
        self.assertEqual(len(marks), 1)
        self.assertEqual(marks[0].status, 'CI')
        self.assertIsNotNone(marks[0].check_in)
        self.assertIsNone(marks[0].check_out)

        # 2. Segunda marcación del día -> completa salida CO
        res2 = self.client.post(reverse('index'), {'identity_card': self.worker.identity_card})
        self.assertRedirects(res2, reverse('index'))
        marks = list(Attendance.objects.filter(user=self.worker).order_by('id'))
        self.assertEqual(len(marks), 1)
        self.assertEqual(marks[0].status, 'CO')
        self.assertIsNotNone(marks[0].check_out)

        # 3. Tercera marcación del día -> nuevo bloque CI (re-entrada)
        res3 = self.client.post(reverse('index'), {'identity_card': self.worker.identity_card})
        self.assertRedirects(res3, reverse('index'))
        marks = list(Attendance.objects.filter(user=self.worker).order_by('id'))
        self.assertEqual(len(marks), 2)
        self.assertEqual(marks[1].status, 'CI')
        self.assertIsNone(marks[1].check_out)

    def test_close_incomplete_attendances_nco(self):
        today = timezone.localdate()
        yesterday = today - datetime.timedelta(days=1)

        att_yesterday = Attendance.objects.create(
            user=self.worker,
            date=yesterday,
            check_in=datetime.time(8, 0, 0),
            status='CI',
        )
        att_today = Attendance.objects.create(
            user=self.worker,
            date=today,
            check_in=datetime.time(8, 30, 0),
            status='CI',
        )

        # Simulamos hora actual 19:00 (> 18:00 max_checkout_time)
        tz = timezone.get_current_timezone()
        fake_now = datetime.datetime.combine(today, datetime.time(19, 0, 0), tzinfo=tz)
        with patch('attendance.models.timezone.now', return_value=fake_now):
            closed = Attendance.close_incomplete_attendances()

        self.assertEqual(closed, 2)
        att_yesterday.refresh_from_db()
        att_today.refresh_from_db()
        self.assertEqual(att_yesterday.status, 'NCO')
        self.assertEqual(att_today.status, 'NCO')

    def test_soft_delete_and_restore(self):
        # Retired worker no aparece en CustomUser.objects, pero sí en CustomUser.all_users
        self.assertFalse(CustomUser.objects.filter(pk=self.retired_worker.pk).exists())
        self.assertTrue(CustomUser.all_users.filter(pk=self.retired_worker.pk, is_deleted=True).exists())

        # Restaurar vía vista administrativa
        self.client.force_login(self.admin)
        res = self.client.post(reverse('user_restore', args=[self.retired_worker.pk]))
        self.assertRedirects(res, reverse('user_list_deleted'))

        self.retired_worker.refresh_from_db()
        self.assertFalse(self.retired_worker.is_deleted)
        self.assertTrue(self.retired_worker.is_active)
        self.assertTrue(CustomUser.objects.filter(pk=self.retired_worker.pk).exists())

    def test_attendance_form_validations(self):
        today = timezone.localdate()
        yesterday = today - datetime.timedelta(days=1)

        # 1. Salida sin entrada
        form_no_in = AttendanceForm(
            data={'check_in': '', 'check_out': '12:00', 'status': 'CO', 'reason': 'Prueba'},
            instance=Attendance(user=self.worker, date=today),
        )
        self.assertFalse(form_no_in.is_valid())
        self.assertIn('check_out', form_no_in.errors)

        # 2. Salida anterior a entrada
        form_reverse = AttendanceForm(
            data={'check_in': '14:00', 'check_out': '09:00', 'status': 'CO', 'reason': 'Prueba'},
            instance=Attendance(user=self.worker, date=today),
        )
        self.assertFalse(form_reverse.is_valid())
        self.assertIn('check_out', form_reverse.errors)

        # 3. ABS con horas
        form_abs = AttendanceForm(
            data={'check_in': '08:00', 'check_out': '', 'status': 'ABS', 'reason': 'Prueba'},
            instance=Attendance(user=self.worker, date=today),
        )
        self.assertFalse(form_abs.is_valid())
        self.assertIn('status', form_abs.errors)

        # 4. NCO con hora de salida
        form_nco_out = AttendanceForm(
            data={'check_in': '08:00', 'check_out': '12:00', 'status': 'NCO', 'reason': 'Prueba'},
            instance=Attendance(user=self.worker, date=today),
        )
        self.assertFalse(form_nco_out.is_valid())
        self.assertIn('status', form_nco_out.errors)

        # 5. Día pasado con CI sin salida -> deduce NCO
        form_past = AttendanceForm(
            data={'check_in': '08:00', 'check_out': '', 'status': 'CI', 'reason': 'Olvido salida'},
            instance=Attendance(user=self.worker, date=yesterday),
        )
        self.assertTrue(form_past.is_valid(), form_past.errors)
        self.assertEqual(form_past.cleaned_data['status'], 'NCO')

        # 6. Solapamiento con bloque previo
        Attendance.objects.create(
            user=self.worker,
            date=today,
            check_in=datetime.time(8, 0),
            check_out=datetime.time(12, 0),
            status='CO',
        )
        form_overlap = AttendanceForm(
            data={'check_in': '11:30', 'check_out': '14:00', 'status': 'CO', 'reason': 'Solapado'},
            instance=Attendance(user=self.worker, date=today),
        )
        self.assertFalse(form_overlap.is_valid())
        self.assertIn('check_in', form_overlap.errors)

        # 7. Acepta formato 12 horas AM/PM al editar/crear manualmente
        form_12h = AttendanceForm(
            data={'check_in': '01:15 PM', 'check_out': '04:45 PM', 'status': 'CO', 'reason': 'Turno tarde'},
            instance=Attendance(user=self.worker, date=yesterday),
        )
        self.assertTrue(form_12h.is_valid(), form_12h.errors)
        self.assertEqual(form_12h.cleaned_data['check_in'], datetime.time(13, 15))
        self.assertEqual(form_12h.cleaned_data['check_out'], datetime.time(16, 45))

    def test_manual_attendance_creates_audit_changelog(self):
        self.client.force_login(self.admin)
        date_str = timezone.localdate().strftime('%Y-%m-%d')
        url = reverse('attendance_edit', args=[self.worker.id, date_str])

        # Creación manual
        res_create = self.client.post(url, {
            'check_in': '07:45',
            'check_out': '13:15',
            'status': 'CO',
            'reason': 'Registro manual por falla eléctrica',
        })
        self.assertRedirects(res_create, url)
        self.assertEqual(Attendance.objects.filter(user=self.worker).count(), 1)
        log = AttendanceChangeLog.objects.first()
        self.assertIsNotNone(log)
        self.assertEqual(log.field_modified, 'creation')
        self.assertEqual(log.admin_user, self.admin)
        self.assertEqual(log.reason, 'Registro manual por falla eléctrica')

        # Edición manual
        att = Attendance.objects.get(user=self.worker)
        res_edit = self.client.post(f'{url}?record_id={att.id}', {
            'check_in': '07:45',
            'check_out': '14:00',
            'status': 'CO',
            'reason': 'Ajuste de hora de salida según acta',
        })
        self.assertRedirects(res_edit, url)
        self.assertTrue(
            AttendanceChangeLog.objects.filter(
                attendance=att,
                field_modified='check_out',
                reason='Ajuste de hora de salida según acta',
            ).exists()
        )

    def test_exports_and_admin_security(self):
        # Trabajador normal no puede entrar al panel administrativo
        self.client.force_login(self.worker)
        res_denied = self.client.get(reverse('admin_dashboard'))
        self.assertRedirects(res_denied, reverse('index'))

        # Admin puede exportar en los 4 formatos
        self.client.force_login(self.admin)
        for fmt in ('csv', 'xlsx', 'ods', 'pdf'):
            res_global = self.client.get(reverse('export_global'), {'format': fmt, 'period': 'all'})
            self.assertEqual(res_global.status_code, 200)
            res_ind = self.client.get(
                reverse('export_individual', args=[self.worker.id]),
                {'format': fmt, 'period': 'all'},
            )
            self.assertEqual(res_ind.status_code, 200)

        # Verificar contraseña para desbloqueo de suspensión
        res_ok = self.client.post(
            reverse('verify_admin_password'),
            data=json.dumps({'password': 'adminpassword123'}),
            content_type='application/json',
        )
        self.assertTrue(res_ok.json()['success'])

        res_bad = self.client.post(
            reverse('verify_admin_password'),
            data=json.dumps({'password': 'wrong'}),
            content_type='application/json',
        )
        self.assertFalse(res_bad.json()['success'])

    def test_bootstrap_initial_idempotent(self):
        call_command('bootstrap_initial')
        self.assertEqual(SystemConfig.objects.count(), 1)
        self.assertEqual(CustomUser.all_users.filter(role='admin').count(), 1)

    def test_cnae_vigilante_and_custom_position_switch(self):
        all_positions = dict(CustomUser.POSITION_CHOICES)
        self.assertIn('Cocinera / Personal de Cocina (CNAE)', all_positions)
        self.assertIn('Personal Operativo (Obrero)', all_positions)
        self.assertIn('Vigilante', all_positions)

        # Cargo personalizado usando switch
        form = CustomUserForm(data={
            'email': 'cultura@ebhumbertotejera.edu.ve',
            'identity_card': '20111222',
            'full_name': 'Marcos Antonio Rojas',
            'use_custom_position': True,
            'custom_position': 'Promotor Cultural Escolar',
            'work_schedule': 'matutino',
            'role': 'worker',
            'is_active': True,
        })
        self.assertTrue(form.is_valid(), form.errors)
        user = form.save()
        self.assertEqual(user.position, 'Promotor Cultural Escolar')
        self.assertEqual(user.get_position_display(), 'Promotor Cultural Escolar')

        # Al editar un trabajador con cargo personalizado, se activa el switch automáticamente
        edit_form = CustomUserForm(instance=user)
        self.assertTrue(edit_form.initial.get('use_custom_position'))
        self.assertEqual(edit_form.initial.get('custom_position'), 'Promotor Cultural Escolar')

    def test_tardiness_matutino_and_vespertino_reports_and_matrix(self):
        today = timezone.localdate()
        vesp_worker = CustomUser.objects.create_user(
            email='vespertino@ebhumbertotejera.edu.ve',
            identity_card='30111222',
            full_name='Sofía Valentina Mora',
            position='Vigilante',
            work_schedule='vespertino',
            role='worker',
        )

        # Matutino: 07:45 puntual, 07:46 retardo
        day_ok = today - datetime.timedelta(days=2)
        day_late = today - datetime.timedelta(days=1)
        Attendance.objects.create(
            user=self.worker,
            date=day_ok,
            check_in=datetime.time(7, 45, 0),
            check_out=datetime.time(13, 0, 0),
            status='CO',
        )
        Attendance.objects.create(
            user=self.worker,
            date=day_late,
            check_in=datetime.time(7, 46, 0),
            check_out=datetime.time(13, 0, 0),
            status='CO',
        )

        # Vespertino: 10:15 puntual, 10:16 retardo
        Attendance.objects.create(
            user=vesp_worker,
            date=day_ok,
            check_in=datetime.time(10, 15, 0),
            check_out=datetime.time(16, 0, 0),
            status='CO',
        )
        Attendance.objects.create(
            user=vesp_worker,
            date=day_late,
            check_in=datetime.time(10, 16, 0),
            check_out=datetime.time(16, 0, 0),
            status='CO',
        )

        self.client.force_login(self.admin)

        # Métricas AJAX
        metrics_mat = self.client.get(reverse('user_metrics_api', args=[self.worker.id])).json()
        self.assertEqual(metrics_mat['total_tardies'], 1)
        self.assertEqual(metrics_mat['work_schedule'], 'Matutino')

        metrics_vesp = self.client.get(reverse('user_metrics_api', args=[vesp_worker.id])).json()
        self.assertEqual(metrics_vesp['total_tardies'], 1)
        self.assertEqual(metrics_vesp['work_schedule'], 'Vespertino')

        # Matriz: debe renderizar el ícono rojo de retardo
        res_matrix = self.client.get(reverse('attendance_management'))
        self.assertEqual(res_matrix.status_code, 200)
        self.assertContains(res_matrix, 'Retardo registrado')

        # Reportes CSV global e individual incluyen retardos
        csv_global = self.client.get(reverse('export_global'), {'format': 'csv', 'period': 'all'}).content.decode('utf-8-sig')
        self.assertIn('Retardos', csv_global)
        self.assertIn('Matutino', csv_global)

        csv_ind = self.client.get(reverse('export_individual', args=[self.worker.id]), {'format': 'csv', 'period': 'all'}).content.decode('utf-8-sig')
        self.assertIn('Retardo', csv_ind)
        self.assertIn('Sí (Retardo)', csv_ind)
        self.assertIn('07:45 AM', csv_ind)

        # Dashboard muestra contador de retardados del día
        Attendance.objects.create(
            user=self.worker,
            date=today,
            check_in=datetime.time(8, 10, 0),
            status='CI',
        )
        res_dash = self.client.get(reverse('admin_dashboard'))
        self.assertEqual(res_dash.status_code, 200)
        self.assertEqual(res_dash.context['tardy_today'], 1)
        self.assertContains(res_dash, 'Retardados Hoy')

    def test_justified_status_validation_and_display(self):
        today = timezone.localdate()

        # No permite horas si es Justificado
        form_bad = AttendanceForm(
            data={'check_in': '08:00', 'check_out': '', 'status': 'JUS', 'reason': 'Reposo'},
            instance=Attendance(user=self.worker, date=today),
        )
        self.assertFalse(form_bad.is_valid())
        self.assertIn('status', form_bad.errors)

        # Permite JUS sin horas
        self.client.force_login(self.admin)
        date_str = today.strftime('%Y-%m-%d')
        url = reverse('attendance_edit', args=[self.worker.id, date_str])
        res = self.client.post(url, {
            'check_in': '',
            'check_out': '',
            'status': 'JUS',
            'reason': 'Constancia médica entregada en Dirección',
        })
        self.assertRedirects(res, url)

        att = Attendance.objects.get(user=self.worker, date=today)
        self.assertEqual(att.status, 'JUS')
        self.assertIsNone(att.check_in)
        self.assertIsNone(att.check_out)

        res_matrix = self.client.get(reverse('attendance_management'))
        self.assertContains(res_matrix, 'bg-purple-50')
        self.assertContains(res_matrix, 'Justificado')

    def test_permissions_module_and_matrix_precedence(self):
        today = timezone.localdate()
        yesterday = today - datetime.timedelta(days=1)

        self.client.force_login(self.admin)

        # 1. Crear permiso por rango (yesterday..today)
        res_create = self.client.post(reverse('permission_create'), {
            'user': self.worker.id,
            'leave_type': 'PER',
            'date_mode': 'range',
            'start_date': yesterday.strftime('%Y-%m-%d'),
            'end_date': today.strftime('%Y-%m-%d'),
            'reason': 'Trámite personal autorizado',
        })
        self.assertRedirects(res_create, reverse('permission_list'))
        self.assertEqual(WorkerPermission.objects.count(), 1)
        self.assertEqual(WorkerPermissionDay.objects.filter(user=self.worker).count(), 2)

        # Aunque el trabajador haya marcado tarde hoy, en la matriz prevalece "De permiso" en rosa suave sin retardo
        Attendance.objects.create(
            user=self.worker,
            date=today,
            check_in=datetime.time(9, 30, 0),
            status='CI',
        )
        res_matrix = self.client.get(reverse('attendance_management'))
        self.assertContains(res_matrix, 'De permiso')
        self.assertContains(res_matrix, 'bg-pink-50')

        metrics = self.client.get(reverse('user_metrics_api', args=[self.worker.id])).json()
        self.assertEqual(metrics['total_tardies'], 0)

        # 2. Días específicos de vacaciones en formulario
        d1 = today + datetime.timedelta(days=5)
        d2 = today + datetime.timedelta(days=7)
        perm_form = WorkerPermissionForm(data={
            'user': self.worker.id,
            'leave_type': 'VAC',
            'date_mode': 'multiple',
            'specific_dates': f'{d1.strftime("%Y-%m-%d")},{d2.strftime("%Y-%m-%d")}',
            'reason': 'Vacaciones fraccionadas',
        })
        self.assertTrue(perm_form.is_valid(), perm_form.errors)
        vac = perm_form.save(created_by=self.admin)
        self.assertEqual(vac.get_dates_list(), [d1, d2])

    @override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
    def test_password_restriction_qr_and_email_dispatch(self):
        self.assertIsNotNone(self.worker.qr_token)
        qr_png = generate_qr_png_bytes(self.worker)
        self.assertTrue(qr_png.startswith(b'\x89PNG'))

        self.client.force_login(self.admin)

        # 1. Crear trabajador normal sin contraseña -> crea con unusable password y envía correo con QR
        mail.outbox.clear()
        res_worker = self.client.post(reverse('user_create'), {
            'email': 'cnae@ebhumbertotejera.edu.ve',
            'identity_card': '25111222',
            'full_name': 'Rosa María Dugarte',
            'position': 'Cocinera / Personal de Cocina (CNAE)',
            'work_schedule': 'matutino',
            'role': 'worker',
            'is_active': True,
        })
        self.assertRedirects(res_worker, reverse('user_list'))
        cnae_user = CustomUser.objects.get(email='cnae@ebhumbertotejera.edu.ve')
        self.assertFalse(cnae_user.has_usable_password())
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ['cnae@ebhumbertotejera.edu.ve'])
        self.assertEqual(len(mail.outbox[0].attachments), 1)
        self.assertNotIn('Contraseña:', mail.outbox[0].body)

        # 2. Crear administrador -> exige contraseña y envía credenciales + QR
        mail.outbox.clear()
        res_admin = self.client.post(reverse('user_create'), {
            'email': 'subacad@ebhumbertotejera.edu.ve',
            'identity_card': '15999888',
            'full_name': 'Pedro Luis Alarcón',
            'position': 'Subdirector(a) Académico(a)',
            'work_schedule': 'vespertino',
            'role': 'admin',
            'registers_attendance': True,
            'password': 'ClaveAdmin2026!',
            'is_active': True,
        })
        self.assertRedirects(res_admin, reverse('user_list'))
        new_admin = CustomUser.objects.get(email='subacad@ebhumbertotejera.edu.ve')
        self.assertTrue(new_admin.has_usable_password())
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn('ClaveAdmin2026!', mail.outbox[0].body)
        self.assertEqual(len(mail.outbox[0].attachments), 1)

        # 3. Reenvío de QR desde lista de trabajadores
        mail.outbox.clear()
        res_resend = self.client.post(reverse('user_send_qr', args=[cnae_user.id]))
        self.assertRedirects(res_resend, reverse('user_list'))
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ['cnae@ebhumbertotejera.edu.ve'])
        self.assertEqual(len(mail.outbox[0].attachments), 1)
