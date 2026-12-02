"""Deja la base en el estado inicial de la prueba de escalamiento (ADR-001, sección 7).

BORRA TODOS LOS DATOS y carga:
  - los datos de la ficha (cargar_datos_prueba),
  - N estudiantes sintéticos (carga0001, carga0002, ...) con calificaciones
    generadas con una semilla fija: misma semilla = mismos datos en cada ensayo,
  - M cuentas de coordinación (carga_coord01, ...).

Todas las cuentas usan la contraseña de CARGA_PASSWORD (o DEMO_PASSWORD).
Al final imprime líneas CLAVE=valor que lee scripts/prueba_carga.sh.
"""
import os
import random
from datetime import date

from django.contrib.auth.hashers import make_password
from django.contrib.auth.models import User
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.db.models import Max, Min

from academics.models import Area, Asignatura, Calificacion, Estudiante, Periodo, Programa

PERIODOS_EXTRA = [('2023-1', date(2023, 1, 23), date(2023, 6, 9)), ('2023-2', date(2023, 7, 31), date(2023, 12, 1))]
ASIGNATURAS_EXTRA = [  # (código, nombre, créditos, área)
    ('MAT201', 'Cálculo Integral', 4, 'Matemáticas'), ('MAT202', 'Ecuaciones Diferenciales', 3, 'Matemáticas'),
    ('MAT203', 'Probabilidad y Estadística', 3, 'Matemáticas'), ('PROG301', 'Estructuras de Datos', 3, 'Programación'),
    ('PROG302', 'Bases de Datos', 3, 'Programación'), ('PROG303', 'Ingeniería de Software', 3, 'Programación'),
    ('HUM201', 'Ética Profesional', 2, 'Humanidades'), ('HUM202', 'Inglés Técnico', 2, 'Humanidades'),
]
COHORTES = ['2023-1', '2023-2', '2024-1', '2024-2']


class Command(BaseCommand):
    help = 'BORRA la base y genera los datos iniciales de la prueba de carga.'

    def add_arguments(self, parser):
        parser.add_argument('--estudiantes', type=int, default=300)
        parser.add_argument('--coordinadores', type=int, default=5)
        parser.add_argument('--semilla', type=int, default=2026)
        parser.add_argument('--si-borrar-datos', action='store_true',
                            help='Confirma que se borrarán todos los datos de la base.')

    def handle(self, *args, **opciones):
        if not opciones['si_borrar_datos']:
            raise CommandError('Este comando BORRA todos los datos. Repita con --si-borrar-datos.')
        clave = os.environ.get('CARGA_PASSWORD') or os.environ.get('DEMO_PASSWORD')
        if not clave:
            raise CommandError('Defina CARGA_PASSWORD o DEMO_PASSWORD.')

        call_command('flush', interactive=False, verbosity=0)
        call_command('cargar_datos_prueba', password=clave, verbosity=0)

        rnd = random.Random(opciones['semilla'])  # noqa: S311 (datos sintéticos reproducibles, no criptografía)
        hash_clave = make_password(clave)  # un solo hash: generar cientos con PBKDF2 tardaría minutos
        with transaction.atomic():
            desde, hasta = self._generar(rnd, hash_clave, opciones['estudiantes'], opciones['coordinadores'])

        totales = {
            'ESTUDIANTES': opciones['estudiantes'],
            'COORDINADORES': opciones['coordinadores'],
            'CALIF_DESDE': desde,
            'CALIF_HASTA': hasta,
            'TOTAL_ESTUDIANTES': Estudiante.objects.count(),
            'TOTAL_CALIFICACIONES': Calificacion.objects.count(),
            'SEMILLA': opciones['semilla'],
        }
        for clave_salida, valor in totales.items():
            self.stdout.write(f'{clave_salida}={valor}')

    def _generar(self, rnd, hash_clave, n_estudiantes, n_coordinadores):
        periodos = [Periodo.objects.create(nombre=n, fecha_inicio=i, fecha_fin=f) for n, i, f in PERIODOS_EXTRA]
        periodos = sorted(periodos + list(Periodo.objects.exclude(id__in=[p.id for p in periodos])),
                          key=lambda p: p.fecha_inicio)
        areas = {a.nombre: a for a in Area.objects.all()}
        for codigo, nombre, creditos, area in ASIGNATURAS_EXTRA:
            Asignatura.objects.create(codigo=codigo, nombre=nombre, creditos=creditos, area=areas[area])
        asignaturas = list(Asignatura.objects.order_by('codigo'))
        programas = list(Programa.objects.order_by('id'))

        User.objects.bulk_create([
            User(username=f'carga_coord{n:02d}', first_name='Coordinación', last_name=f'Carga {n}',
                 is_staff=True, password=hash_clave)
            for n in range(1, n_coordinadores + 1)
        ])
        usuarios = User.objects.bulk_create([
            User(username=f'carga{n:04d}', first_name='Estudiante', last_name=f'Carga {n}', password=hash_clave)
            for n in range(1, n_estudiantes + 1)
        ])
        estudiantes = Estudiante.objects.bulk_create([
            Estudiante(user=u, codigo=f'9{n:07d}', programa=rnd.choice(programas), cohorte=rnd.choice(COHORTES))
            for n, u in enumerate(usuarios, start=1)
        ])

        calificaciones = []
        for est in estudiantes:
            disponibles = [p for p in periodos if p.nombre >= est.cohorte] or periodos[-1:]
            for asignatura in rnd.sample(asignaturas, k=rnd.randint(6, 10)):
                i = rnd.randrange(len(disponibles))
                azar = rnd.random()
                if azar < 0.05:
                    calificaciones.append(Calificacion(estudiante=est, asignatura=asignatura, periodo=disponibles[i],
                                                       nota=None, estado='PENDIENTE'))
                    continue
                if azar < 0.08:
                    calificaciones.append(Calificacion(estudiante=est, asignatura=asignatura, periodo=disponibles[i],
                                                       nota=None, estado='RETIRADA'))
                    continue
                nota = round(rnd.uniform(1.5, 5.0), 1)
                calificaciones.append(Calificacion(estudiante=est, asignatura=asignatura, periodo=disponibles[i],
                                                   nota=nota, estado='DEFINITIVA'))
                if nota < 3.0 and i + 1 < len(disponibles) and rnd.random() < 0.5:  # repite la asignatura
                    calificaciones.append(Calificacion(
                        estudiante=est, asignatura=asignatura, periodo=disponibles[i + 1],
                        nota=round(rnd.uniform(2.5, 5.0), 1), estado='DEFINITIVA', intento=2))
        Calificacion.objects.bulk_create(calificaciones, batch_size=1000)

        rango = Calificacion.objects.filter(estudiante__in=estudiantes).aggregate(desde=Min('id'), hasta=Max('id'))
        return rango['desde'], rango['hasta']
