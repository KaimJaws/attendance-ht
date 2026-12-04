import datetime
import os
import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'attendanceHT.settings')
django.setup()

from django.utils import timezone
from attendance.models import Attendance, CustomUser, SystemConfig


def seed_database():
    print('Iniciando la siembra de datos — E.B. "Humberto Tejera"...')

    # 1. Administrador / Dirección
    admin_email = 'direccion@ebhumbertotejera.edu.ve'
    admin_password = 'adminpassword'
    admin_ci = '11111111'

    admin, created = CustomUser.all_users.get_or_create(
        email=admin_email,
        defaults={
            'identity_card': admin_ci,
            'full_name': 'Prof. Elena Márquez de Rivas',
            'position': 'Director(a)',
            'role': 'admin',
            'registers_attendance': True,
            'phone_number': '+584147001100',
            'address': 'Sector La Parroquia, Mérida',
            'academic_background': 'Magíster en Gerencia Educativa',
            'is_staff': True,
            'is_superuser': True,
            'is_active': True,
            'is_deleted': False,
        },
    )
    if created:
        admin.set_password(admin_password)
        admin.save()
        print(f'-> Administrador creado: {admin_email} / {admin_password}')
    else:
        print(f'-> Administrador ya existía: {admin_email}')

    # 2. Personal representativo de la escuela (activos y retirados)
    staff_data = [
        {
            'email': 'secretaria@ebhumbertotejera.edu.ve',
            'identity_card': '12345678',
            'full_name': 'Carmen Rosa Uzcátegui',
            'position': 'Secretaría',
            'phone_number': '+584147112233',
            'address': 'Av. Las Américas, Mérida',
            'academic_background': 'TSU en Administración de Personal',
            'is_studying': False,
            'current_study_program': '',
            'role': 'worker',
            'is_deleted': False,
        },
        {
            'email': 'docente1@ebhumbertotejera.edu.ve',
            'identity_card': '14567890',
            'full_name': 'Luis Alberto Contreras',
            'position': 'Docente',
            'phone_number': '+584167223344',
            'address': 'Ejido, Municipio Campo Elías, Mérida',
            'academic_background': 'Licenciado en Educación Integral (ULA)',
            'is_studying': True,
            'current_study_program': 'Especialización en Pedagogía Bolivariana',
            'role': 'worker',
            'is_deleted': False,
        },
        {
            'email': 'especialista@ebhumbertotejera.edu.ve',
            'identity_card': '16789012',
            'full_name': 'Ana Gabriela Quintero',
            'position': 'Especialista',
            'phone_number': '+584127334455',
            'address': 'Urbanización Humboldt, Mérida',
            'academic_background': 'Licenciada en Educación Especial / Psicopedagogía',
            'is_studying': False,
            'current_study_program': '',
            'role': 'worker',
            'is_deleted': False,
        },
        {
            'email': 'administrativo@ebhumbertotejera.edu.ve',
            'identity_card': '18901234',
            'full_name': 'José Gregorio Paredes',
            'position': 'Personal Administrativo',
            'phone_number': '+584247445566',
            'address': 'Los Sauzales, Mérida',
            'academic_background': 'TSU en Contaduría Pública',
            'is_studying': True,
            'current_study_program': 'Licenciatura en Contaduría Pública',
            'role': 'worker',
            'is_deleted': False,
        },
        {
            'email': 'obrero@ebhumbertotejera.edu.ve',
            'identity_card': '10203040',
            'full_name': 'Ramón Antonio Dávila',
            'position': 'Personal Operativo (Obrero)',
            'phone_number': '+584167556677',
            'address': 'Santa Juana, Mérida',
            'academic_background': 'Bachiller en Ciencias / Mantenimiento Escolar',
            'is_studying': False,
            'current_study_program': '',
            'role': 'worker',
            'is_deleted': False,
        },
        # Personal retirado (Soft Delete)
        {
            'email': 'retirado1@ebhumbertotejera.edu.ve',
            'identity_card': '99887766',
            'full_name': 'Lucía Fernanda Briceño',
            'position': 'Docente',
            'phone_number': '+584147667788',
            'address': 'Belén, Mérida',
            'academic_background': 'Licenciada en Educación Preescolar',
            'is_studying': False,
            'current_study_program': '',
            'role': 'worker',
            'is_deleted': True,
        },
        {
            'email': 'retirado2@ebhumbertotejera.edu.ve',
            'identity_card': '55667788',
            'full_name': 'Carlos Eduardo Zambrano',
            'position': 'Personal Operativo (Obrero)',
            'phone_number': '+584127778899',
            'address': 'La Hoyada de Milla, Mérida',
            'academic_background': 'Educación Media General',
            'is_studying': False,
            'current_study_program': '',
            'role': 'worker',
            'is_deleted': True,
        },
    ]

    workers = []
    for info in staff_data:
        worker, created = CustomUser.all_users.get_or_create(
            email=info['email'],
            defaults={
                'identity_card': info['identity_card'],
                'full_name': info['full_name'],
                'position': info['position'],
                'phone_number': info['phone_number'],
                'address': info['address'],
                'academic_background': info['academic_background'],
                'is_studying': info['is_studying'],
                'current_study_program': info['current_study_program'] or None,
                'role': info['role'],
                'registers_attendance': True,
                'is_active': not info['is_deleted'],
                'is_deleted': info['is_deleted'],
            },
        )
        if created:
            worker.set_password('trabajador2026')
            worker.save()
            print(f'-> Trabajador creado: {worker.full_name} ({worker.position})')
        else:
            print(f'-> Trabajador ya existía: {worker.full_name}')
        workers.append(worker)

    # 3. Configuración del sistema
    config, created = SystemConfig.objects.get_or_create(id=1)
    if created:
        config.max_checkout_time = datetime.time(18, 0, 0)
        config.idle_timeout_minutes = 30
        config.save()
        print(f'-> Configuración inicial creada: salida {config.max_checkout_time}')

    # 4. Marcas de asistencia de ejemplo (idempotente)
    today = timezone.localtime(timezone.now()).date()
    yesterday = today - datetime.timedelta(days=1)
    two_days_ago = today - datetime.timedelta(days=2)

    sample_marks = [
        (workers[0], yesterday, datetime.time(7, 30, 0), datetime.time(13, 15, 0), 'CO'),
        (workers[1], yesterday, datetime.time(7, 45, 0), None, 'NCO'),
        (workers[2], two_days_ago, datetime.time(8, 0, 0), datetime.time(14, 0, 0), 'CO'),
        (workers[2], yesterday, None, None, 'ABS'),
        (workers[0], today, datetime.time(7, 25, 0), datetime.time(12, 0, 0), 'CO'),
        (workers[0], today, datetime.time(13, 30, 0), None, 'CI'),
        (workers[3], today, datetime.time(7, 50, 0), None, 'CI'),
        (workers[4], today, datetime.time(6, 45, 0), datetime.time(12, 30, 0), 'CO'),
    ]

    for user, mark_date, c_in, c_out, status in sample_marks:
        Attendance.objects.get_or_create(
            user=user,
            date=mark_date,
            check_in=c_in,
            defaults={'check_out': c_out, 'status': status},
        )

    print('¡Siembra de datos completada exitosamente!')


if __name__ == '__main__':
    seed_database()
