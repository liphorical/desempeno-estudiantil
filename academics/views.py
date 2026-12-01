from django.http import JsonResponse
from django.contrib.auth.decorators import login_required

@login_required
def perfil_estudiante(request):
    # Placeholder: aquí irá el cálculo dinámico según ADR
    return JsonResponse({
        'mensaje': 'Perfil del estudiante (implementación pendiente)',
        'usuario': request.user.username
    })
