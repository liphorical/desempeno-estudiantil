# Plan de pruebas — Desempeño estudiantil (Grupo 2)

Este plan cubre las pruebas unitarias, de integración y de contrato. La prueba de escalamiento en AWS Academy se documenta en la sección 7 del [ADR-001](../ADR/ADR-001.md).

## Cómo ejecutarlas

| Qué | Comando | Base de datos |
|---|---|---|
| Informe de evidencia (versión presentada) | `./scripts/ejecutar_pruebas.sh` | PostgreSQL en Docker, creada con las migraciones del proyecto |
| Ejecución rápida durante el desarrollo | `DB_ENGINE=sqlite python manage.py test academics` | SQLite temporal |

El script guarda el informe en `pruebas/resultados/informe-<commit>.txt`. Ese informe incluye el nombre de cada caso, su resultado y la versión de Git evaluada. Antes de la sustentación hay que volver a ejecutarlo sobre el commit que se presente.

**Preparación de datos:** cada prueba de integración y de contrato parte de una base vacía. Sobre ella se aplican las migraciones y se ejecuta `cargar_datos_prueba`, el mismo comando que se usa en el despliegue. Como Django revierte la transacción al terminar cada prueba, todas empiezan desde el mismo estado inicial.

## Datos de entrada

Los datos están en [`academics/fixtures/datos_prueba.json`](../academics/fixtures/datos_prueba.json). Corresponden a dos periodos (2024-1 y 2024-2), dos facultades y tres programas. El umbral de refuerzo es 3,2.

| Estudiante | Programa / facultad | Notas definitivas que cuentan | Otros registros |
|---|---|---|---|
| Ana (`estudiante1`) | Sistemas / Ingeniería, cohorte 2024-1 | Álgebra 2,0 (2 cr), Cálculo 3,5 (4 cr), Prog. Básica 4,0 (3 cr), POO 4,5 (2 cr) | Comunicación: pendiente |
| Bruno (`estudiante2`) | Lic. Matemáticas / Ciencias y Educación, cohorte 2024-1 | Cálculo 3,8 (intento 2), Prog. Básica 3,0 | Cálculo 2,5 (intento 1); Álgebra retirada |
| Camila (`estudiante3`) | Industrial / Ingeniería, cohorte 2024-2 | Cálculo 4,6, Prog. Básica 2,2 | — |

## Pruebas unitarias — [`test_reglas.py`](../academics/tests/test_reglas.py)

Cada regla se prueba por separado, sin base de datos y con valores que se pueden comprobar a mano.

| Requisito | Caso | Entrada | Esperado |
|---|---|---|---|
| RN-01 promedio ponderado | `test_caso_ficha_matematicas` | 2,0×2 cr + 3,5×4 cr | 3,0 |
| RN-01 | `test_caso_ficha_programacion` | 4,0×3 cr + 4,5×2 cr | 4,2 |
| RN-01 | `test_correccion_del_adr` | 4,0×2 cr + 3,5×4 cr | 3,6667 |
| RN-01 (límite) | `test_sin_notas_devuelve_none` | sin notas | sin promedio |
| RN-05 umbral (menor) | `test_promedio_inferior_a_3_2_requiere_refuerzo_nivel_1` | 3,0 | refuerzo, nivel 1 |
| RN-05 umbral (igual) | `test_promedio_igual_a_3_2_no_requiere_refuerzo` | 3,2 | sin refuerzo |
| RN-05 umbral (mayor) | `test_promedio_superior_a_3_2_no_requiere_refuerzo` | 3,21 | sin refuerzo |
| RN-06 redondeo | `test_redondeo_no_afecta_la_comparacion` | 3,195 | se muestra 3,20 y sí requiere refuerzo |
| RN-08 niveles | `test_promedio_menor_a_2_5_es_nivel_2`, `test_promedio_igual_a_2_5_es_nivel_1` | 2,2 / 2,5 | nivel 2 / nivel 1 |
| RN-07 fortaleza | `test_promedio_4_0_es_fortaleza`, `test_promedio_4_2_es_fortaleza` | 4,0 / 4,2 | fortaleza |
| RN-04 sin notas | `test_area_sin_notas_deja_constancia` | sin promedio | mensaje de constancia |
| RN-02 / RN-03 | `UltimoIntentoTests` (3 casos) | intentos, retiros y pendientes | solo cuenta el último intento definitivo |

## Pruebas de integración — [`test_integracion.py`](../academics/tests/test_integracion.py)

Recorren la API por HTTP con autenticación Basic, sobre la base inicializada con las migraciones del proyecto.

| Requisito (ficha / ADR) | Caso | Esperado |
|---|---|---|
| Prueba de la ficha: el perfil destaca Programación y explica la ruta de Matemáticas | `test_perfil_destaca_programacion_y_explica_ruta_de_matematicas` | Matemáticas 3,0 con ruta nivel 1, las 2 notas usadas y la regla aplicada; Programación 4,2 como fortaleza |
| Áreas sin notas definitivas (RN-04) | `test_area_sin_notas_definitivas_deja_constancia` | Humanidades sin promedio, con constancia |
| Desempeño por periodo | `test_desempeno_por_periodo` | 2024-1 = 3,2; 2024-2 = 3,8333 |
| Repeticiones (RN-02) | `test_repeticion_cuenta_el_ultimo_intento_y_muestra_el_anterior` | Bruno: Matemáticas 3,8; el intento anterior 2,5 aparece como evidencia |
| Caso de integración: corregir una nota y consultar perfil y tablero | `test_correccion_se_refleja_de_inmediato_en_perfil_y_tablero` | Respuesta 200; en la base, nota 4,0 y un registro de historial; perfil 3,67 sin refuerzo; tablero 3,67 |
| Recuperar la recomendación anterior (ADR 4.3) | `test_recupera_la_recomendacion_anterior_a_la_correccion` | Con `?fecha=` de ayer: Matemáticas 3,0, ruta nivel 1, versión de regla 1 |
| Idempotencia de la corrección | `test_reenviar_la_misma_correccion_no_duplica_historial` | 200 y luego 400; un solo registro de historial |
| Permisos: segunda cuenta de estudiante | `test_estudiante_no_ve_expediente_ajeno`, `test_estudiante_ve_solo_lo_propio` | 404 al pedir un expediente ajeno; solo ve sus propias calificaciones |
| Permisos de coordinación | `test_coordinacion_puede_ver_cualquier_expediente`, `test_estudiante_no_accede_al_tablero`, `test_estudiante_no_puede_corregir` | Coordinación accede; el estudiante recibe 403 |
| Filtros del tablero | `TableroTests` (6 casos) | Promedios, estudiantes y notas calculados a mano para cada filtro: facultad, programa, cohorte, periodo, sin resultados y valor inválido |
| La misma carga da el mismo resultado | `test_recargar_datos_deja_el_mismo_resultado` | Perfil idéntico tras volver a cargar los datos |

Valores esperados del tablero (último intento definitivo, ponderado por créditos):

| Filtro | Matemáticas (prom. / estudiantes / notas) | Programación |
|---|---|---|
| Ninguno | 51,6 / 14 = 3,686 / 3 / 4 | 36,6 / 11 = 3,327 / 3 / 4 |
| Facultad 1 (Ingeniería) | 36,4 / 10 = 3,64 / 2 / 3 | 27,6 / 8 = 3,45 / 2 / 3 |
| Facultad 2 (Ciencias) | 3,8 / 1 / 1 | 3,0 / 1 / 1 |
| Programa 1 (Sistemas) | 3,0 / 1 / 2 | 4,2 / 1 / 2 |
| Periodo 2024-1 | 2,0 / 1 / 1 | 3,5 / 2 / 2 |

## Pruebas de la interfaz web — [`test_web.py`](../academics/tests/test_web.py)

Recorren las páginas con sesión de Django, como lo hace el navegador.

| Requisito | Caso | Esperado |
|---|---|---|
| Ingreso y redirección por rol | `test_sin_sesion_redirige_al_ingreso`, `test_formulario_de_ingreso`, `test_inicio_redirige_segun_rol`, `test_cerrar_sesion` | Sin sesión se redirige al ingreso; el estudiante va a su perfil y la coordinación al tablero |
| Prueba de la ficha en la interfaz | `test_perfil_muestra_el_caso_de_la_ficha` | Programación aparece como fortaleza; Matemáticas con ruta nivel 1, la regla y las notas 2,0 (2 cr) y 3,5 (4 cr); constancia en Humanidades |
| Acceso exclusivo (segunda cuenta) | `test_estudiante_no_abre_expediente_ajeno_ni_tablero`, `test_estudiante_no_puede_corregir` | 404 al pedir un expediente ajeno; 403 en el tablero y en la corrección |
| Filtros por facultad y programa | `test_tablero_filtra_por_facultad_y_programa`, `test_tablero_ignora_filtros_invalidos` | Solo aparecen los estudiantes y las notas del grupo filtrado |
| Corrección en la aplicación | `test_coordinacion_corrige_y_el_perfil_cambia`, `test_correccion_invalida` | Matemáticas pasa a 3,67 sin refuerzo; el historial muestra "antes 2,0"; repetir la corrección no duplica el registro |
| Recomendación anterior | `test_perfil_en_fecha_anterior` | Con una fecha anterior a la corrección vuelve a 3,0; no se permite corregir sobre la vista histórica |

## Pruebas de contrato — [`test_contrato.py`](../academics/tests/test_contrato.py)

Verifican los campos y tipos de cada respuesta de la API: perfil, tablero y corrección. También verifican los códigos de error: 401 sin credenciales, 403 por rol, 404 para un expediente ajeno o inexistente, y 400 para una fecha o un filtro inválidos. Si cambia el nombre o el tipo de un campo, la prueba falla antes de que el cambio rompa la interfaz.

## Resultados

| Versión | Informe | Resultado |
|---|---|---|
| `e3b8b5c` | [informe-e3b8b5c.txt](resultados/informe-e3b8b5c.txt) | 45 de 45 casos OK (PostgreSQL) |
| `981c85d` | [informe-981c85d.txt](resultados/informe-981c85d.txt) | 57 de 57 casos OK (PostgreSQL), con la interfaz web |

Para comprobar que las pruebas detectan errores, se introdujeron dos fallos a propósito:

- Cambiar `<` por `<=` en el umbral de refuerzo hace fallar `test_promedio_igual_a_3_2_no_requiere_refuerzo`.
- Ignorar el filtro de facultad hace fallar `test_filtro_facultad` y `test_filtro_sin_resultados`.
