# Fallo controlado — versión `27b45f7`

- Fecha: 2026-12-02T05:27:02+00:00
- Indicador (SLI): proporción de consultas (perfil y tablero) sin error 5xx y en 300 ms o menos.
- Meta (SLO): 99 % en ventanas de 5 minutos ([reglas](../../../../observabilidad/prometheus/reglas.yml)).
- Fallo provocado: `docker compose stop db` con la aplicación en uso.
- Solicitud seguida: `request_id=b25f1009d38410803508f541a34c30a2` · `trace_id=9ff47d96415891485fe3b4bb84523ec7`
- SLI de 1 min durante el fallo: 0.13998396398604224 · después de la recuperación: 1
- Alertas disparadas durante el fallo: BaseDeDatosNoDisponible,ConsumoRapidoDelPresupuesto
- Tiempo de recuperación tras reiniciar la base: 1 s · tras reiniciar todo: 4 s
- Traza: 2 tramos; raíz 'GET api/perfil/' con request.id=b25f1009d38410803508f541a34c30a2, http.status_code=503, error=True

| Paso | Esperado | Obtenido | Resultado |
|---|---|---|---|
| Salud antes del fallo (/salud/) | 200 | 200 | OK |
| Ingreso de estudiante1 (sesión) | 302 | 302 | OK |
| Ingreso de coordinacion (sesión) | 302 | 302 | OK |
| Consulta del perfil antes del fallo | 200 | 200 | OK |
| Consulta del tablero antes del fallo | 200 | 200 | OK |
| Corrección de la calificación 3 a 4.4 | 200 | 200 | OK |
| Consulta del perfil con la base detenida | 503 | 503 | OK |
| La respuesta 503 incluye el request_id para seguirla | b25f1009d38410803508f541a34c30a2 | b25f1009d38410803508f541a34c30a2 | OK |
| Salud con la base detenida (/salud/) | 503 | 503 | OK |
| Registro de Django con el request_id (error + solicitud) | sí | sí | OK |
| Registro de Nginx con el request_id y la réplica | sí | sí | OK |
| El registro de Django lleva el mismo trace_id | sí | sí | OK |
| Métrica: errores de base de datos en 2 min > 0 | sí | sí | OK |
| Métrica: SLI de 1 min por debajo de la meta (99 %) | sí | sí | OK |
| Alerta ConsumoRapidoDelPresupuesto disparada | sí | sí | OK |
| Traza en Jaeger con el mismo request.id y estado 503 | sí | sí | OK |
| Salud después de reiniciar la base | 200 | 200 | OK |
| Consulta del perfil después de la recuperación | 200 | 200 | OK |
| Persistencia: datos iguales tras reiniciar la base | {"calificaciones": 11, "estudiantes": 3, "historial": 1, "nota_calificacion_3": "4.4", "usuarios": 4} | {"calificaciones": 11, "estudiantes": 3, "historial": 1, "nota_calificacion_3": "4.4", "usuarios": 4} | OK |
| Persistencia: datos iguales tras reiniciar todo | {"calificaciones": 11, "estudiantes": 3, "historial": 1, "nota_calificacion_3": "4.4", "usuarios": 4} | {"calificaciones": 11, "estudiantes": 3, "historial": 1, "nota_calificacion_3": "4.4", "usuarios": 4} | OK |
| La corrección previa al fallo sigue guardada | "4.4" | "4.4" | OK |
| Métrica: SLI de 1 min recuperado (≥ 99 %) | sí | sí | OK |

Evidencia: `registro-django.jsonl` y `registro-nginx.jsonl` (líneas con el request_id), `traza.json`
(Jaeger), `metrica-*.json` y `alertas-durante-fallo.json` (Prometheus), `datos-*.json` (conteos y nota
corregida) y `solicitudes/` (cabeceras y cuerpos de cada respuesta).

Para verlo en las interfaces durante la sustentación (túnel SSH desde el equipo del grupo):

```bash
ssh -i labsuser.pem -L 9090:127.0.0.1:9090 -L 16686:127.0.0.1:16686 ubuntu@<IP-EC2>
# Prometheus: http://localhost:9090/alerts · Jaeger: http://localhost:16686/trace/9ff47d96415891485fe3b4bb84523ec7
```
