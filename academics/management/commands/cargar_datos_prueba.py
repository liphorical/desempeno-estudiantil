"""Carga los expedientes ficticios y asigna contraseñas a los usuarios de demostración.

Las contraseñas no se guardan en el repositorio: se toman de la variable de
entorno DEMO_PASSWORD (o de --password).

Uso:
    python manage.py cargar_datos_prueba
"""
import os

from django.contrib.auth.models import User
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

USUARIOS_DEMO = ["coordinacion", "estudiante1", "estudiante2", "estudiante3"]


class Command(BaseCommand):
    help = "Carga el fixture datos_prueba y asigna DEMO_PASSWORD a los usuarios de demostración."

    def add_arguments(self, parser):
        parser.add_argument("--password", help="Contraseña para los usuarios demo (por defecto DEMO_PASSWORD).")

    def handle(self, *args, **options):
        password = options["password"] or os.environ.get("DEMO_PASSWORD")
        if not password:
            raise CommandError("Defina DEMO_PASSWORD en .env o use --password.")

        with transaction.atomic():
            call_command("loaddata", "datos_prueba", verbosity=options["verbosity"])
            for username in USUARIOS_DEMO:
                user = User.objects.get(username=username)
                user.set_password(password)
                user.save(update_fields=["password"])

        if options["verbosity"] > 0:
            self.stdout.write(self.style.SUCCESS(
                f"Datos de prueba cargados. Usuarios: {', '.join(USUARIOS_DEMO)}"
            ))
