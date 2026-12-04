from django.db import connection
from django.http import JsonResponse


def healthz(request):
    """Endpoint de salud para Docker/Nginx: verifica conectividad SQL con la base de datos."""
    try:
        with connection.cursor() as cursor:
            cursor.execute('SELECT 1')
    except Exception:
        return JsonResponse({'status': 'error'}, status=503)
    return JsonResponse({'status': 'ok'})
