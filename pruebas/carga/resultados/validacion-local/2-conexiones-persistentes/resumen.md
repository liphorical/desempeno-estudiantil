# Prueba de escalamiento — versión `f2a1d39-con-cambios-sin-commit`

- Fecha: 2026-12-01T21:29:21-05:00
- Instancia: no es EC2 o no se pudo leer · región — · 8 vCPU · 11700 MB
- Imagen: `construida localmente`
- Duración por ejecución: 30s · generador: grafana/k6:0.54.0 (en la misma instancia; su CPU se reporta aparte)
- Datos iniciales: 200 estudiantes sintéticos + datos de la ficha, restablecidos antes de cada ejecución (misma semilla)
- Mezcla: 60% perfil, 2% perfil ajeno, 28% tablero, 10% corrección (90% lecturas / 10% escrituras)
- Objetivo (SLO): p95 de las consultas < 300 ms, 0 % de errores y 0 fugas de datos
- Recurso modificado: número de réplicas de Django detrás de Nginx

| Ejecución | Capacidad | Carga (VU) | Operaciones/s | p95 consultas (ms) | p95 perfil / tablero / corrección (ms) | Errores (%) | Fugas de datos | CPU por réplica (% prom. / máx.) | CPU PostgreSQL / k6 (% prom.) | Solicitudes por réplica | Comprobación funcional | ¿Cumple el SLO? |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | 1 réplica | 5 | 165,5 | 37,6 | 35,7 / 41,5 / 32,4 | 0,00 | 0 | 190,0 / 240,1 | 91,8 / 10,9 | 4990 | OK (592 promedios, 492/492 correcciones) | Sí |
| 2 | 1 réplica | 20 | 114,8 | 152,9 | 148,4 / 159,1 / 139,5 | 0,00 | 0 | 197,7 / 299,0 | 83,6 / 7,7 | 3536 | OK (592 promedios, 341/341 correcciones) | Sí |
| 3 | 2 réplicas | 5 | 196,6 | 44,7 | 25,0 / 51,8 / 19,9 | 0,00 | 0 | 135,0 / 154,4 · 152,2 / 285,9 | 187,7 / 13,8 | 2961 · 2961 | OK (592 promedios, 583/583 correcciones) | Sí |
| 4 | 2 réplicas | 20 | 177,9 | 155,6 | 152,7 / 159,2 / 144,4 | 0,00 | 0 | 216,1 / 298,1 · 201,5 / 297,7 | 157,5 / 14,5 | 2718 · 2718 | OK (592 promedios, 487/487 correcciones) | Sí |

## Efecto de la segunda réplica

- 5 VU: operaciones/s 165,5 → 196,6 (19 %); p95 de consultas 37,6 → 44,7 ms (19 %).
- 20 VU: operaciones/s 114,8 → 177,9 (55 %); p95 de consultas 152,9 → 155,6 ms (2 %).

## Conclusión

_Completar: ¿se cumplió el objetivo en cada nivel? ¿Qué efecto tuvo la segunda réplica? ¿Cuál es el recurso limitante (CPU de las réplicas, de PostgreSQL o del generador en la misma instancia)?_

Archivos de cada ejecución: `k6.txt` (salida), `k6.json` (métricas completas), `recursos.csv` (docker stats), `replicas.csv` (solicitudes por réplica según el registro de Gunicorn), `verificacion.txt` (comprobación funcional) y `datos.txt` (datos iniciales).
