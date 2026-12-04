from .models import SystemConfig


def system_config(request):
    """
    Context processor global para exponer SystemConfig en todas las plantillas.
    """
    try:
        config = SystemConfig.objects.first()
        if not config:
            config = SystemConfig.objects.create()
    except Exception:
        config = None

    return {
        'system_config': config,
    }
