import datetime
import json
from unittest.mock import patch

from django.core.management import call_command
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from .forms import AttendanceForm
from .models import Attendance, AttendanceChangeLog, CustomUser, SystemConfig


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
