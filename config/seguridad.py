"""Controles de configuración segura (RA9)."""
from django.core.exceptions import ImproperlyConfigured

# Claves que aparecen en el repositorio: nunca deben usarse fuera del desarrollo local.
CLAVES_PUBLICAS = {
    'django-insecure-dev-key-change-in-production',
    'cambia-esta-clave-secreta-larga-y-aleatoria-minimo-50-caracteres',
}
LONGITUD_MINIMA = 40


def validar_clave_secreta(clave, depuracion):
    """Impide arrancar en producción (DEBUG=False) con una clave vacía, corta o publicada en el repositorio.

    Con la clave conocida, cualquiera podría firmar cookies de sesión y hacerse pasar por otro usuario.
    """
    if depuracion:
        return
    if not clave or clave in CLAVES_PUBLICAS or len(clave) < LONGITUD_MINIMA:
        raise ImproperlyConfigured(
            'DJANGO_SECRET_KEY falta, es la del ejemplo o tiene menos de '
            f'{LONGITUD_MINIMA} caracteres. Genere una con: '
            'python3 -c "import secrets; print(secrets.token_urlsafe(50))"')
