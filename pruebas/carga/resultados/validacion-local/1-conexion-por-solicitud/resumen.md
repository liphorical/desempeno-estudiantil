# Prueba de escalamiento — versión `f2a1d39-con-cambios-sin-commit`

- Fecha: 2026-12-01T21:25:24-05:00
- Instancia: no es EC2 o no se pudo leer · región — · 8 vCPU · 11700 MB
- Imagen: `construida localmente`
- Duración por ejecución: 30s · generador: grafana/k6:0.54.0 (en la misma instancia; su CPU se reporta aparte)
- Datos iniciales: 200 estudiantes sintéticos + datos de la ficha, restablecidos antes de cada ejecución (misma semilla)
- Mezcla: 60% perfil, 2% perfil ajeno, 28% tablero, 10% corrección (90% lecturas / 10% escrituras)
- Objetivo (SLO): p95 de las consultas < 300 ms, 0 % de errores y 0 fugas de datos
- Recurso modificado: número de réplicas de Django detrás de Nginx

| Ejecución | Capacidad | Carga (VU) | Operaciones/s | p95 consultas (ms) | p95 perfil / tablero / corrección (ms) | Errores (%) | Fugas de datos | CPU por réplica (% prom. / máx.) | CPU PostgreSQL / k6 (% prom.) | Solicitudes por réplica | Comprobación funcional | ¿Cumple el SLO? |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | 1 réplica | 5 | 66,8 | 87,3 | 87,3 / 87,6 / 77,4 | 0,00 | 0 | 0,0 / 0,0 · 146,7 / 289,0 | 161,5 / 4,6 | 2028 | OK (591 promedios, 208/208 correcciones) | Sí |
| 2 | 1 réplica | 20 | 48,0 | 347,5 | 346,9 / 346,0 / 315,5 | 0,00 | 0 | 0,0 / 0,0 · 176,4 / 294,6 | 126,4 / 3,6 | 1537 | OK (591 promedios, 142/142 correcciones) | No |
| 3 | 2 réplicas | 5 | 74,3 | 86,6 | 79,8 / 92,8 / 68,1 | 0,00 | 0 | 0,0 / 0,0 · 117,0 / 283,7 · 86,9 / 114,8 | 254,2 / 5,4 | 1264 · 986 | OK (593 promedios, 212/212 correcciones) | Sí |
| 4 | 2 réplicas | 20 | 70,6 | 373,8 | 374,2 / 372,9 / 355,8 | 0,00 | 0 | 0,0 / 0,0 · 155,0 / 295,5 · 156,9 / 292,2 | 272,0 / 5,6 | 1107 · 1108 | OK (592 promedios, 196/196 correcciones) | No |

## Efecto de la segunda réplica

- 5 VU: operaciones/s 66,8 → 74,3 (11 %); p95 de consultas 87,3 → 86,6 ms (-1 %).
- 20 VU: operaciones/s 48,0 → 70,6 (47 %); p95 de consultas 347,5 → 373,8 ms (8 %).

## Conclusión

_Completar: ¿se cumplió el objetivo en cada nivel? ¿Qué efecto tuvo la segunda réplica? ¿Cuál es el recurso limitante (CPU de las réplicas, de PostgreSQL o del generador en la misma instancia)?_

Archivos de cada ejecución: `k6.txt` (salida), `k6.json` (métricas completas), `recursos.csv` (docker stats), `replicas.csv` (solicitudes por réplica según el registro de Gunicorn), `verificacion.txt` (comprobación funcional) y `datos.txt` (datos iniciales).
