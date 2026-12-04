import os
import secrets

from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.core.validators import validate_email

from attendance.models import CustomUser, SystemConfig


class Command(BaseCommand):
    help = (
        'Carga idempotente de datos esenciales: configuración del sistema (SystemConfig) '
        'y primer usuario Administrador (variables ADMIN_* del entorno).'
    )

    def handle(self, *args, **options):
        _, created = SystemConfig.objects.get_or_create(pk=1)
        self.stdout.write('SystemConfig creada.' if created else 'SystemConfig ya existe.')

        if CustomUser.all_users.filter(role='admin').exists():
            self.stdout.write('Ya existe un administrador; no se crea ninguno nuevo.')
            return

        email = os.environ.get('ADMIN_EMAIL', 'direccion@ebhumbertotejera.edu.ve').strip()
        identity_card = os.environ.get('ADMIN_IDENTITY_CARD', '11111111').strip()
        full_name = os.environ.get('ADMIN_FULL_NAME', 'Dirección E.B. Humberto Tejera').strip()
        position = os.environ.get('ADMIN_POSITION', 'Director(a)').strip()
        password = os.environ.get('ADMIN_PASSWORD', '')

        valid_positions = dict(CustomUser.POSITION_CHOICES)
        if position not in valid_positions:
            position = 'Director(a)'

        try:
            validate_email(email)
        except ValidationError:
            raise CommandError(f'ADMIN_EMAIL inválido: {email!r}')
        if not (identity_card.isdigit() and 1 <= len(identity_card) <= 8):
            raise CommandError('ADMIN_IDENTITY_CARD debe ser numérica (1 a 8 dígitos).')

        generated = not password
        if generated:
            password = secrets.token_urlsafe(16)

        CustomUser.objects.create_superuser(
            email=email,
            identity_card=identity_card,
            full_name=full_name,
            password=password,
            position=position,
        )
        self.stdout.write(self.style.SUCCESS(f'Administrador inicial creado: {email}'))
        if generated:
            self.stdout.write(self.style.WARNING(
                f'ADMIN_PASSWORD no estaba definida; contraseña generada (guárdela): {password}'
            ))
