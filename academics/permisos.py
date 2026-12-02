"""Control de acceso compartido por la API y la interfaz web (ADR 4.2 y 4.4)."""
from django.http import Http404

from .models import Estudiante

_ESTUDIANTES = Estudiante.objects.select_related('user', 'programa__facultad')


def estudiante_visible(user, estudiante_id=None):
    """Devuelve el expediente que `user` puede consultar.

    - Un estudiante solo ve el propio. Si pide uno ajeno recibe 404, para no
      revelar si ese expediente existe.
    - La coordinación (is_staff) puede abrir cualquier expediente.
    """
    propio = _ESTUDIANTES.filter(user=user).first()

    if estudiante_id is not None:
        if user.is_staff:
            otro = _ESTUDIANTES.filter(id=estudiante_id).first()
            if otro is not None:
                return otro
        elif propio is not None and propio.id == estudiante_id:
            return propio
        raise Http404('Expediente no encontrado.')

    if propio is None:
        raise Http404('No tienes perfil de estudiante.')
    return propio
