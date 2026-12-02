# Fallo controlado — versión `5797c0b-con-cambios-sin-commit` (validación local)

- Fecha: 2026-12-01T21:50:27-05:00
- Indicador (SLI): proporción de consultas (perfil y tablero) sin error 5xx y en 300 ms o menos.
- Meta (SLO): 99 % en ventanas de 5 minutos ([reglas](../../../../observabilidad/prometheus/reglas.yml)).
- Fallo provocado: `docker compose stop db` con la aplicación en uso.
- Solicitud seguida: `request_id=fae7071061ce1271ce3f50a59228ce38` · `trace_id=fe1d132f8bd16eee587dde8d370fd9b8`
- SLI de 1 min durante el fallo: 0.13060573611429327 · después de la recuperación: 1
- Alertas disparadas durante el fallo: BaseDeDatosNoDisponible,ConsumoRapidoDelPresupuesto,SLOConsultasIncumplido
- Tiempo de recuperación tras reiniciar la base: 1 s · tras reiniciar todo: 3 s
- Traza: 2 tramos; raíz 'GET api/perfil/' con request.id=fae7071061ce1271ce3f50a59228ce38, http.status_code=503, error=True

| Paso | Esperado | Obtenido | Resultado |
|---|---|---|---|
| Salud antes del fallo (/salud/) | 200 | 200 | OK |
| Ingreso de estudiante1 (sesión) | 302 | 302 | OK |
| Ingreso de coordinacion (sesión) | 302 | 302 | OK |
| Consulta del perfil antes del fallo | 200 | 200 | OK |
| Consulta del tablero antes del fallo | 200 | 200 | OK |
| Corrección de la calificación 3 a 3.3 | 200 | 200 | OK |
| Consulta del perfil con la base detenida | 503 | 503 | OK |
| La respuesta 503 incluye el request_id para seguirla | fae7071061ce1271ce3f50a59228ce38 | fae7071061ce1271ce3f50a59228ce38 | OK |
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
| Persistencia: datos iguales tras reiniciar la base | {"calificaciones": 11, "estudiantes": 3, "historial": 2, "nota_calificacion_3": "3.3", "usuarios": 4} | {"calificaciones": 11, "estudiantes": 3, "historial": 2, "nota_calificacion_3": "3.3", "usuarios": 4} | OK |
| Persistencia: datos iguales tras reiniciar todo | {"calificaciones": 11, "estudiantes": 3, "historial": 2, "nota_calificacion_3": "3.3", "usuarios": 4} | {"calificaciones": 11, "estudiantes": 3, "historial": 2, "nota_calificacion_3": "3.3", "usuarios": 4} | OK |
| La corrección previa al fallo sigue guardada | "3.3" | "3.3" | OK |
| Métrica: SLI de 1 min recuperado (≥ 99 %) | sí | sí | OK |

Evidencia: `registro-django.jsonl` y `registro-nginx.jsonl` (líneas con el request_id), `traza.json`
(Jaeger), `metrica-*.json` y `alertas-durante-fallo.json` (Prometheus), `datos-*.json` (conteos y nota
corregida) y `solicitudes/` (cabeceras y cuerpos de cada respuesta).

Para verlo en las interfaces durante la sustentación (túnel SSH desde el equipo del grupo):

```bash
ssh -i labsuser.pem -L 9090:127.0.0.1:9090 -L 16686:127.0.0.1:16686 ubuntu@<IP-EC2>
# Prometheus: http://localhost:9090/alerts · Jaeger: http://localhost:16686/trace/fe1d132f8bd16eee587dde8d370fd9b8
```

## Gráfica del SLI (Prometheus)

![SLI de 1 minuto](prometheus-sli.png)

Entre las 02:44 y las 02:48 está un primer intento en el que el tráfico del script usaba HTTP Basic. Ninguna solicitud bajó de 300 ms, porque cada una recalcula el hash PBKDF2 de la contraseña (~0,5 s), así que el SLI quedó en 0. Desde entonces el script usa sesiones, como un navegador. En el segundo intento el SLI está cerca de 0,93 antes del fallo, cae a 0 con la base detenida y vuelve a 1,0 tras la recuperación.

Esta validación se hizo en un equipo de desarrollo; la evidencia de la sustentación se genera en la EC2 con `./scripts/fallo_controlado.sh`.
