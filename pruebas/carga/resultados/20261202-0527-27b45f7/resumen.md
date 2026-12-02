# Prueba de escalamiento — versión `27b45f7`

- Fecha: 2026-12-02T05:27:42+00:00
- Instancia: no es EC2 o no se pudo leer · región — · 2 vCPU · 3831 MB
- Imagen: `construida localmente`
- Duración por ejecución: 5m · generador: grafana/k6:0.54.0 (en la misma instancia; su CPU se reporta aparte)
- Datos iniciales: 300 estudiantes sintéticos + datos de la ficha, restablecidos antes de cada ejecución (misma semilla)
- Mezcla: 60% perfil, 2% perfil ajeno, 28% tablero, 10% corrección (90% lecturas / 10% escrituras)
- Objetivo (SLO): p95 de las consultas < 300 ms, 0 % de errores y 0 fugas de datos
- Recurso modificado: número de réplicas de Django detrás de Nginx

| Ejecución | Capacidad | Carga (VU) | Operaciones/s | p95 consultas (ms) | p95 perfil / tablero / corrección (ms) | Errores (%) | Fugas de datos | CPU por réplica (% prom. / máx.) | CPU PostgreSQL / k6 (% prom.) | Solicitudes por réplica | Comprobación funcional | ¿Cumple el SLO? |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | 1 réplica | 20 | 58,8 | 463,8 | 459,6 / 473,8 / 438,7 | 0,00 | 0 | 132,2 / 198,3 | 51,7 / 4,7 | 17747 | OK (877 promedios, 1745/1745 correcciones) | No |
| 2 | 1 réplica | 100 | 37,7 | 1849,5 | 1843,7 / 1864,7 / 1819,9 | 0,00 | 0 | 155,2 / 199,6 | 33,4 / 3,3 | 11766 | OK (878 promedios, 1129/1129 correcciones) | No |
| 3 | 2 réplicas | 20 | 52,5 | 680,5 | 669,6 / 710,5 / 625,8 | 0,00 | 0 | 72,1 / 189,5 · 63,4 / 97,0 | 49,0 / 4,3 | 7951 · 7906 | OK (878 promedios, 1568/1568 correcciones) | No |
| 4 | 2 réplicas | 100 | 73,0 | 2636,2 | 2630,7 / 2776,6 / 2553,8 | 40,80 | 0 | 81,4 / 196,3 · 74,9 / 109,8 | 24,4 / 6,3 | 6831 · 6530 | OK (878 promedios, 137/137 correcciones) | No |

## Efecto de la segunda réplica

- 20 VU: operaciones/s 58,8 → 52,5 (-11 %); p95 de consultas 463,8 → 680,5 ms (47 %).
- 100 VU: operaciones/s 37,7 → 73,0 (94 %); p95 de consultas 1849,5 → 2636,2 ms (43 %).

## Conclusión

_Completar: ¿se cumplió el objetivo en cada nivel? ¿Qué efecto tuvo la segunda réplica? ¿Cuál es el recurso limitante (CPU de las réplicas, de PostgreSQL o del generador en la misma instancia)?_

Archivos de cada ejecución: `k6.txt` (salida), `k6.json` (métricas completas), `recursos.csv` (docker stats), `replicas.csv` (solicitudes por réplica según el registro de Gunicorn), `verificacion.txt` (comprobación funcional) y `datos.txt` (datos iniciales).
