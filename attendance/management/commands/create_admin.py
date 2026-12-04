import getpass
import re

from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.core.validators import validate_email

from attendance.models import CustomUser


class Command(BaseCommand):
    help = 'Crea un nuevo usuario Administrador de forma interactiva o mediante argumentos (--no-input).'

    def add_arguments(self, parser):
        parser.add_argument('--email', type=str, help='Correo electrónico del administrador')
        parser.add_argument('--identity_card', '--ci', type=str, help='Cédula de identidad (1 a 8 dígitos)')
        parser.add_argument('--full_name', type=str, help='Nombre completo del administrador')
        parser.add_argument('--position', type=str, default='Director(a)', help='Cargo institucional del administrador')
        parser.add_argument('--phone_number', type=str, help='Número telefónico (opcional)')
        parser.add_argument('--address', type=str, help='Dirección de habitación (opcional)')
        parser.add_argument('--academic_background', type=str, help='Formación académica (opcional)')
        parser.add_argument('--password', type=str, help='Contraseña del administrador')
        parser.add_argument(
            '--no-input', '--noinput',
            action='store_true',
            help='Desactiva las preguntas interactivas si los datos se pasaron por parámetros',
        )

    def handle(self, *args, **options):
        self.stdout.write(self.style.MIGRATE_HEADING('\n=================================================='))
        self.stdout.write(self.style.MIGRATE_HEADING('  CREACIÓN DE ADMINISTRADOR — E.B. HUMBERTO TEJERA'))
        self.stdout.write(self.style.MIGRATE_HEADING('==================================================\n'))

        email = options.get('email')
        identity_card = options.get('identity_card')
        full_name = options.get('full_name')
        position = options.get('position') or 'Director(a)'
        phone_number = options.get('phone_number')
        address = options.get('address')
        academic_background = options.get('academic_background')
        password = options.get('password')

        interactive = not options.get('no_input', False)
        valid_positions = [choice[0] for choice in CustomUser.POSITION_CHOICES]

        if interactive:
            while not email:
                input_email = input('Ingrese el correo electrónico: ').strip()
                if not input_email:
                    self.stderr.write('El correo electrónico es obligatorio.')
                    continue
                try:
                    validate_email(input_email)
                except ValidationError:
                    self.stderr.write('Formato de correo electrónico inválido.')
                    continue
                if CustomUser.all_users.filter(email=input_email).exists():
                    self.stderr.write(f'Ya existe un usuario registrado con el correo: {input_email}')
                    continue
                email = input_email

            while not identity_card:
                input_ci = input('Ingrese la Cédula de Identidad (1 a 8 dígitos): ').strip()
                if not input_ci:
                    self.stderr.write('La cédula de identidad es obligatoria.')
                    continue
                if not re.match(r'^\d{1,8}$', input_ci):
                    self.stderr.write('La cédula debe contener solo números y tener entre 1 y 8 dígitos.')
                    continue
                if CustomUser.all_users.filter(identity_card=input_ci).exists():
                    self.stderr.write(f'Ya existe un usuario registrado con la cédula: {input_ci}')
                    continue
                identity_card = input_ci

            while not full_name:
                input_name = input('Ingrese el Nombre Completo: ').strip()
                if not input_name:
                    self.stderr.write('El nombre completo es obligatorio.')
                    continue
                full_name = input_name

            self.stdout.write('\nCargos disponibles:')
            for idx, pos in enumerate(valid_positions, start=1):
                self.stdout.write(f'  {idx}. {pos}')
            pos_input = input(f'Seleccione cargo por número [1 = {valid_positions[0]}]: ').strip()
            if pos_input.isdigit() and 1 <= int(pos_input) <= len(valid_positions):
                position = valid_positions[int(pos_input) - 1]

            if phone_number is None:
                phone_number = input('Ingrese el número de teléfono (opcional, Enter para omitir): ').strip()
            if address is None:
                address = input('Ingrese la dirección (opcional, Enter para omitir): ').strip()
            if academic_background is None:
                academic_background = input('Ingrese la formación académica (opcional, Enter para omitir): ').strip()

            while not password:
                pwd1 = getpass.getpass('Ingrese la contraseña: ')
                if not pwd1:
                    self.stderr.write('La contraseña no puede estar vacía.')
                    continue
                if len(pwd1) < 6:
                    self.stderr.write('La contraseña debe tener al menos 6 caracteres.')
                    continue
                pwd2 = getpass.getpass('Confirme la contraseña: ')
                if pwd1 != pwd2:
                    self.stderr.write('Las contraseñas no coinciden. Intente de nuevo.')
                    continue
                password = pwd1

            self.stdout.write('\n--------------------------------------------------')
            self.stdout.write(' Resumen de Datos a Registrar:')
            self.stdout.write('--------------------------------------------------')
            self.stdout.write(f' Correo:      {email}')
            self.stdout.write(f' Cédula:      {identity_card}')
            self.stdout.write(f' Nombre:      {full_name}')
            self.stdout.write(f' Cargo:       {position}')
            self.stdout.write(f" Teléfono:    {phone_number or 'N/A'}")
            self.stdout.write(f" Dirección:   {address or 'N/A'}")
            self.stdout.write(f" Formación:   {academic_background or 'N/A'}")
            self.stdout.write(' Rol:         Administrador (Superusuario)')
            self.stdout.write('--------------------------------------------------\n')

            confirm = input('¿Desea crear este usuario administrador? (s/n) [s]: ').strip().lower()
            if confirm and confirm not in ['s', 'si', 'y', 'yes']:
                self.stdout.write(self.style.WARNING('Operación cancelada por el usuario.'))
                return

        if not email or not identity_card or not full_name or not password:
            raise CommandError(
                'Debe proporcionar --email, --identity_card, --full_name y --password en modo no interactivo.'
            )

        try:
            validate_email(email)
        except ValidationError:
            raise CommandError('El correo electrónico proporcionado tiene un formato inválido.')

        if not re.match(r'^\d{1,8}$', identity_card):
            raise CommandError('La cédula de identidad debe tener entre 1 y 8 dígitos numéricos.')

        if position not in valid_positions:
            raise CommandError(f'Cargo inválido: {position}. Opciones válidas: {", ".join(valid_positions)}')

        if CustomUser.all_users.filter(email=email).exists():
            raise CommandError(f'El correo {email} ya se encuentra registrado.')

        if CustomUser.all_users.filter(identity_card=identity_card).exists():
            raise CommandError(f'La cédula {identity_card} ya se encuentra registrada.')

        try:
            user = CustomUser.objects.create_superuser(
                email=email,
                identity_card=identity_card,
                full_name=full_name,
                password=password,
                position=position,
                phone_number=phone_number or None,
                address=address or None,
                academic_background=academic_background or None,
                is_active=True,
                is_deleted=False,
            )
            self.stdout.write(
                self.style.SUCCESS(
                    f"\n¡Éxito! Administrador '{user.full_name}' ({user.email}) creado correctamente.\n"
                )
            )
        except Exception as exc:
            raise CommandError(f'Error al crear el usuario administrador: {exc}')
