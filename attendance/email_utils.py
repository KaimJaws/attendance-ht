from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.utils.html import escape

from .qr_utils import generate_qr_png_bytes


def _send_email_with_qr(user, subject, text_body, html_body):
    """Envía un correo electrónico con el QR PNG del trabajador adjunto."""
    qr_bytes = generate_qr_png_bytes(user)
    filename = f'qr_{user.identity_card}.png'

    msg = EmailMultiAlternatives(
        subject=subject,
        body=text_body,
        from_email=settings.DEFAULT_FROM_EMAIL,
        to=[user.email],
    )
    msg.attach_alternative(html_body, 'text/html')
    msg.attach(filename, qr_bytes, 'image/png')
    msg.send(fail_silently=False)


def send_user_welcome_email(user, raw_password=None, login_url=None):
    """
    Envía correo de bienvenida al crear un usuario:
    - Si es administrador con contraseña: envía credenciales de acceso + QR adjunto.
    - Si es trabajador (o sin contraseña): envía únicamente su QR digital adjunto.
    """
    schedule_label = user.get_work_schedule_display()
    position_label = user.get_position_display()

    if user.role == 'admin' and raw_password:
        subject = 'Credenciales de Acceso y Código QR — Control de Asistencia E.B. Humberto Tejera'
        access_line = f'Enlace de acceso: {login_url}\n' if login_url else ''
        access_html = (
            f'<p style="margin:6px 0;"><strong>Enlace de acceso:</strong> '
            f'<a href="{escape(login_url)}">{escape(login_url)}</a></p>'
            if login_url
            else ''
        )
        text_body = (
            f'Estimado(a) {user.full_name},\n\n'
            f'Se ha creado su cuenta de Administrador en el Sistema de Control de Asistencia '
            f'de la Escuela Bolivariana "Humberto Tejera" (Mérida).\n\n'
            f'Datos de acceso:\n'
            f'- Correo electrónico: {user.email}\n'
            f'- Contraseña: {raw_password}\n'
            f'{access_line}'
            f'- Cargo: {position_label}\n'
            f'- Horario: {schedule_label}\n\n'
            f'Adjunto encontrará su código QR identificativo personal (qr_{user.identity_card}.png) '
            f'para futuras marcaciones por lector QR.\n\n'
            f'Atentamente,\nDirección — E.B. Humberto Tejera'
        )
        html_body = (
            '<div style="font-family:Arial,sans-serif;color:#1e293b;max-width:600px;margin:0 auto;">'
            '<div style="background:#163E30;color:#ffffff;padding:18px 24px;border-radius:12px 12px 0 0;">'
            '<h2 style="margin:0;font-size:18px;">E.B. "Humberto Tejera" — Control de Asistencia</h2>'
            '</div>'
            '<div style="padding:24px;border:1px solid #e2e8f0;border-top:none;border-radius:0 0 12px 12px;">'
            f'<p>Estimado(a) <strong>{escape(user.full_name)}</strong>,</p>'
            '<p>Se ha registrado su usuario con rol de <strong>Administrador</strong> en el sistema institucional.</p>'
            '<div style="background:#f8fafc;border:1px solid #cbd5e1;border-radius:10px;padding:16px;margin:16px 0;">'
            f'<p style="margin:6px 0;"><strong>Correo:</strong> {escape(user.email)}</p>'
            f'<p style="margin:6px 0;"><strong>Contraseña:</strong> <code>{escape(raw_password)}</code></p>'
            f'{access_html}'
            f'<p style="margin:6px 0;"><strong>Cargo:</strong> {escape(position_label)}</p>'
            f'<p style="margin:6px 0;"><strong>Horario:</strong> {escape(schedule_label)}</p>'
            '</div>'
            '<p>Se adjunta su <strong>código QR personal</strong> en formato PNG para identificación institucional.</p>'
            '<p style="color:#64748b;font-size:12px;margin-top:24px;">Por seguridad, resguarde sus credenciales.</p>'
            '</div></div>'
        )
    else:
        subject = 'Tu Código QR de Asistencia — E.B. Humberto Tejera'
        text_body = (
            f'Estimado(a) {user.full_name},\n\n'
            f'Bienvenido(a) al Sistema de Control de Asistencia de la Escuela Bolivariana '
            f'"Humberto Tejera" (Mérida).\n\n'
            f'Ficha registrada:\n'
            f'- Cédula: V-{user.identity_card}\n'
            f'- Cargo: {position_label}\n'
            f'- Horario asignado: {schedule_label}\n\n'
            f'Adjunto encontrará su código QR identificativo personal (qr_{user.identity_card}.png). '
            f'Consérvelo para el registro de asistencia mediante lector QR.\n\n'
            f'Atentamente,\nDirección — E.B. Humberto Tejera'
        )
        html_body = (
            '<div style="font-family:Arial,sans-serif;color:#1e293b;max-width:600px;margin:0 auto;">'
            '<div style="background:#163E30;color:#ffffff;padding:18px 24px;border-radius:12px 12px 0 0;">'
            '<h2 style="margin:0;font-size:18px;">E.B. "Humberto Tejera" — Código QR Personal</h2>'
            '</div>'
            '<div style="padding:24px;border:1px solid #e2e8f0;border-top:none;border-radius:0 0 12px 12px;">'
            f'<p>Estimado(a) <strong>{escape(user.full_name)}</strong>,</p>'
            '<p>Sus datos han sido registrados en el Sistema de Control de Asistencia.</p>'
            '<div style="background:#f8fafc;border:1px solid #cbd5e1;border-radius:10px;padding:16px;margin:16px 0;">'
            f'<p style="margin:6px 0;"><strong>Cédula:</strong> V-{escape(user.identity_card)}</p>'
            f'<p style="margin:6px 0;"><strong>Cargo:</strong> {escape(position_label)}</p>'
            f'<p style="margin:6px 0;"><strong>Horario:</strong> {escape(schedule_label)}</p>'
            '</div>'
            '<p>Adjunto encontrará su <strong>código QR personal</strong> en formato PNG. '
            'Consérvelo para futuras marcaciones por lector QR.</p>'
            '</div></div>'
        )

    _send_email_with_qr(user, subject, text_body, html_body)


def send_user_qr_email(user):
    """Reenvía el código QR digital al trabajador seleccionado."""
    subject = 'Reenvío de Código QR — Control de Asistencia E.B. Humberto Tejera'
    text_body = (
        f'Estimado(a) {user.full_name},\n\n'
        f'A solicitud de la administración, le reenviamos su código QR identificativo personal '
        f'(qr_{user.identity_card}.png) correspondiente al Sistema de Control de Asistencia '
        f'de la E.B. "Humberto Tejera".\n\n'
        f'Datos registrados:\n'
        f'- Cédula: V-{user.identity_card}\n'
        f'- Cargo: {user.get_position_display()}\n'
        f'- Horario: {user.get_work_schedule_display()}\n\n'
        f'Atentamente,\nDirección — E.B. Humberto Tejera'
    )
    html_body = (
        '<div style="font-family:Arial,sans-serif;color:#1e293b;max-width:600px;margin:0 auto;">'
        '<div style="background:#0369A1;color:#ffffff;padding:18px 24px;border-radius:12px 12px 0 0;">'
        '<h2 style="margin:0;font-size:18px;">Reenvío de Código QR Personal</h2>'
        '</div>'
        '<div style="padding:24px;border:1px solid #e2e8f0;border-top:none;border-radius:0 0 12px 12px;">'
        f'<p>Estimado(a) <strong>{escape(user.full_name)}</strong>,</p>'
        '<p>Adjunto encontrará nuevamente su <strong>código QR identificativo</strong> en formato PNG.</p>'
        '<div style="background:#f8fafc;border:1px solid #cbd5e1;border-radius:10px;padding:16px;margin:16px 0;">'
        f'<p style="margin:6px 0;"><strong>Cédula:</strong> V-{escape(user.identity_card)}</p>'
        f'<p style="margin:6px 0;"><strong>Cargo:</strong> {escape(user.get_position_display())}</p>'
        f'<p style="margin:6px 0;"><strong>Horario:</strong> {escape(user.get_work_schedule_display())}</p>'
        '</div>'
        '</div></div>'
    )
    _send_email_with_qr(user, subject, text_body, html_body)
