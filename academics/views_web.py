"""Interfaz web (plantillas Django + Chart.js) para estudiantes y coordinación.

Usa las mismas funciones que la API: permisos.estudiante_visible para el
aislamiento de datos y services.* para los cálculos.
"""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.dateparse import parse_date
from django.views.decorators.http import require_POST

from .forms import CorreccionForm
from .models import Calificacion, Estudiante, Facultad, Periodo, Programa
from .permisos import estudiante_visible
from .services import NotaSinCambios, calcular_perfil, calcular_tablero, corregir_nota, fin_del_dia


def _entero(valor):
    try:
        return int(valor)
    except (TypeError, ValueError):
        return None


def _solo_coordinacion(user):
    if not user.is_staff:
        raise PermissionDenied('Solo la coordinación académica puede abrir esta página.')


@login_required
def inicio(request):
    return redirect('tablero' if request.user.is_staff else 'perfil')


@login_required
def perfil(request):
    estudiante_id = _entero(request.GET.get('estudiante'))
    if request.user.is_staff and estudiante_id is None and not hasattr(request.user, 'estudiante'):
        return redirect('tablero')
    estudiante = estudiante_visible(request.user, estudiante_id)

    fecha = parse_date(request.GET.get('fecha') or '') if request.GET.get('fecha') else None
    if request.GET.get('fecha') and fecha is None:
        messages.error(request, 'La fecha no es válida; se muestra el perfil actual.')
    datos = calcular_perfil(estudiante, fin_del_dia(fecha) if fecha else None)

    historial = (Calificacion.objects.filter(estudiante=estudiante)
                 .select_related('asignatura__area', 'periodo')
                 .prefetch_related('historial__usuario')
                 .order_by('periodo__fecha_inicio', 'asignatura__codigo', 'intento'))

    return render(request, 'academics/perfil.html', {
        'estudiante': estudiante,
        'perfil': datos,
        'fecha': fecha,
        'historial': historial,
        'puede_corregir': request.user.is_staff and fecha is None,
        'grafico': {
            'areas': [{'area': a['area'], 'promedio': a['promedio'], 'refuerzo': a['requiere_refuerzo'],
                       'fortaleza': a['es_fortaleza'], 'notas': a['cantidad_notas']}
                      for a in datos['areas'] if a['promedio'] is not None],
            'periodos': [{'periodo': p['periodo'], 'promedio': p['promedio']}
                         for p in datos['periodos'] if p['promedio'] is not None],
            'umbral_refuerzo': datos['regla_aplicada']['umbral_refuerzo'],
            'umbral_fortaleza': datos['regla_aplicada']['umbral_fortaleza'],
        },
    })


@login_required
@require_POST
def corregir(request, pk):
    _solo_coordinacion(request.user)
    calificacion = get_object_or_404(Calificacion.objects.select_related('asignatura'), pk=pk)
    destino = f"{reverse('perfil')}?estudiante={calificacion.estudiante_id}#historial"

    form = CorreccionForm(request.POST)
    if not form.is_valid():
        errores = '; '.join(f"{campo}: {', '.join(e)}" for campo, e in form.errors.items())
        messages.error(request, f'No se registró la corrección ({errores}).')
        return redirect(destino)

    try:
        corregir_nota(pk, form.cleaned_data['nota'], form.cleaned_data['motivo'], request.user)
    except NotaSinCambios:
        messages.warning(request, f'{calificacion.asignatura.nombre} ya tiene esa nota; no se registró ningún cambio.')
    else:
        nota = str(form.cleaned_data['nota']).replace('.', ',')
        messages.success(request, f'Nota de {calificacion.asignatura.nombre} corregida a {nota}. '
                                  f'El perfil ya refleja el cambio.')
    return redirect(destino)


@login_required
def tablero(request):
    _solo_coordinacion(request.user)
    filtros = {
        'facultad': _entero(request.GET.get('facultad')),
        'programa': _entero(request.GET.get('programa')),
        'cohorte': request.GET.get('cohorte') or None,
        'periodo': _entero(request.GET.get('periodo')),
    }
    datos = calcular_tablero(**filtros)

    estudiantes = Estudiante.objects.select_related('user', 'programa__facultad').order_by('codigo')
    if filtros['facultad'] is not None:
        estudiantes = estudiantes.filter(programa__facultad_id=filtros['facultad'])
    if filtros['programa'] is not None:
        estudiantes = estudiantes.filter(programa_id=filtros['programa'])
    if filtros['cohorte']:
        estudiantes = estudiantes.filter(cohorte=filtros['cohorte'])

    return render(request, 'academics/tablero.html', {
        'tablero': datos,
        'filtros': filtros,
        'hay_filtros': any(v is not None for v in filtros.values()),
        'facultades': Facultad.objects.order_by('nombre'),
        'programas': Programa.objects.select_related('facultad').order_by('nombre'),
        'cohortes': Estudiante.objects.order_by('cohorte').values_list('cohorte', flat=True).distinct(),
        'periodos': Periodo.objects.order_by('fecha_inicio'),
        'estudiantes': estudiantes,
        'grafico': {
            'areas': [{'area': a['area'], 'promedio': a['promedio'], 'estudiantes': a['estudiantes'],
                       'notas': a['cantidad_notas']} for a in datos['areas'] if a['promedio'] is not None],
        },
    })
