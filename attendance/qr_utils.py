import io

import qrcode


def generate_qr_payload(user):
    """Retorna el identificador único del trabajador para codificar en su QR."""
    return str(user.qr_token)


def generate_qr_png_bytes(user):
    """
    Genera la imagen PNG del código QR identificativo del trabajador en memoria.
    """
    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=10,
        border=4,
    )
    qr.add_data(generate_qr_payload(user))
    qr.make(fit=True)

    image = qr.make_image(fill_color='#0F172A', back_color='#FFFFFF').convert('RGB')
    buffer = io.BytesIO()
    image.save(buffer, format='PNG')
    return buffer.getvalue()
