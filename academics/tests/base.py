import base64

from django.core.management import call_command
from django.test import override_settings
from rest_framework.test import APITestCase

CLAVE = 'clave-de-prueba-123'


# Hasher rápido solo en pruebas: con PBKDF2 cada petición Basic tarda ~0,5 s.
@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class ApiConDatosDePrueba(APITestCase):
    """Base limpia con migraciones + datos de la ficha cargados con el comando del proyecto."""

    @classmethod
    def setUpTestData(cls):
        call_command('cargar_datos_prueba', password=CLAVE, verbosity=0)

    def como(self, usuario, clave=CLAVE):
        token = base64.b64encode(f'{usuario}:{clave}'.encode()).decode()
        self.client.credentials(HTTP_AUTHORIZATION=f'Basic {token}')

    def area(self, respuesta, nombre):
        return next(a for a in respuesta.json()['areas'] if a['area'] == nombre)
