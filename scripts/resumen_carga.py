#!/usr/bin/env python3
"""Arma la tabla de resultados de la prueba de escalamiento (solo biblioteca estándar).

Uso: python3 scripts/resumen_carga.py pruebas/carga/resultados/<carpeta>
Lee en cada subcarpeta <N>rep-<M>vu/: k6.json, recursos.csv, replicas.csv,
estado.txt y verificacion.txt. Escribe resumen.md en la carpeta indicada.
"""
import csv
import json
import re
import sys
from pathlib import Path
from statistics import mean

SLO_MS = 300


def leer_clave_valor(ruta):
    datos = {}
    if ruta.exists():
        for linea in ruta.read_text(encoding='utf-8').splitlines():
            if '=' in linea:
                clave, valor = linea.split('=', 1)
                datos[clave.strip()] = valor.strip()
    return datos


def metrica(k6, nombre, campo):
    return k6['metrics'].get(nombre, {}).get('values', {}).get(campo)


def cpu_por_contenedor(ruta):
    """Promedio y máximo de %CPU por contenedor (docker stats: 100 % = un núcleo)."""
    muestras = {}
    if ruta.exists():
        for fila in csv.reader(ruta.read_text(encoding='utf-8').splitlines()):
            if len(fila) >= 3 and fila[2].endswith('%'):
                muestras.setdefault(fila[1], []).append(float(fila[2].rstrip('%')))
    return {nombre: (mean(v), max(v)) for nombre, v in muestras.items()}


def fmt(valor, decimales=1, sufijo=''):
    return '—' if valor is None else f'{valor:.{decimales}f}{sufijo}'.replace('.', ',')


def analizar(carpeta):
    replicas, vus = map(int, re.match(r'(\d+)rep-(\d+)vu', carpeta.name).groups())
    k6 = json.loads((carpeta / 'k6.json').read_text(encoding='utf-8'))
    estado = leer_clave_valor(carpeta / 'estado.txt')
    cpu = cpu_por_contenedor(carpeta / 'recursos.csv')
    por_replica = []
    if (carpeta / 'replicas.csv').exists():
        por_replica = [(n, int(c)) for n, c in csv.reader((carpeta / 'replicas.csv').read_text().splitlines()) if n]
    ruta_verificacion = carpeta / 'verificacion.txt'
    verificacion = ruta_verificacion.read_text(encoding='utf-8') if ruta_verificacion.exists() else ''
    detalle = next((json.loads(linea) for linea in verificacion.splitlines() if linea.startswith('{')), {})

    p95_consultas = metrica(k6, 'http_req_duration{grupo:consulta}', 'p(95)')
    errores = metrica(k6, 'errores', 'rate') or 0.0
    fugas = metrica(k6, 'fugas_de_datos', 'count') or 0
    return {
        'replicas': replicas, 'vus': vus,
        'ops': metrica(k6, 'operaciones', 'rate'),
        'total_ops': metrica(k6, 'operaciones', 'count'),
        'p95_consultas': p95_consultas,
        'p95_perfil': metrica(k6, 'http_req_duration{operacion:perfil}', 'p(95)'),
        'p95_tablero': metrica(k6, 'http_req_duration{operacion:tablero}', 'p(95)'),
        'p95_correccion': metrica(k6, 'http_req_duration{operacion:correccion}', 'p(95)'),
        'p95_total': metrica(k6, 'http_req_duration', 'p(95)'),
        'errores': errores * 100,
        'fugas': int(fugas),
        'correcciones': int(metrica(k6, 'correcciones_ok', 'count') or 0),
        'cpu_web': {n: v for n, v in cpu.items() if '-web-' in n},
        'cpu_db': next((v for n, v in cpu.items() if '-db-' in n), None),
        'cpu_k6': next((v for n, v in cpu.items() if 'k6' in n), None),
        'por_replica': por_replica,
        'funcional_ok': estado.get('codigo_verificacion') == '0',
        'detalle': detalle,
        'cumple_slo': p95_consultas is not None and p95_consultas < SLO_MS and errores == 0 and fugas == 0,
    }


def main(raiz):
    raiz = Path(raiz)
    config = leer_clave_valor(raiz / 'configuracion.txt')
    corridas = sorted((analizar(c) for c in raiz.iterdir() if c.is_dir() and re.match(r'\d+rep-\d+vu', c.name)),
                      key=lambda r: (r['replicas'], r['vus']))
    lineas = [
        f"# Prueba de escalamiento — versión `{config.get('version', '?')}`",
        '',
        f"- Fecha: {config.get('fecha', '?')}",
        f"- Instancia: {config.get('instancia', 'no es EC2 o no se pudo leer')} · "
        f"región {config.get('region', '—')} · {config.get('cpus', '?')} vCPU · {config.get('memoria', '?')}",
        f"- Imagen: `{config.get('imagen', '?')}`",
        f"- Duración por ejecución: {config.get('duracion', '?')} · generador: {config.get('k6', '?')}"
        ' (en la misma instancia; su CPU se reporta aparte)',
        f"- Datos iniciales: {config.get('estudiantes', '?')} estudiantes sintéticos + datos de la ficha,"
        ' restablecidos antes de cada ejecución (misma semilla)',
        f"- Mezcla: {config.get('mezcla', '?')}",
        f'- Objetivo (SLO): p95 de las consultas < {SLO_MS} ms, 0 % de errores y 0 fugas de datos',
        '- Recurso modificado: número de réplicas de Django detrás de Nginx',
        '',
        '| Ejecución | Capacidad | Carga (VU) | Operaciones/s | p95 consultas (ms)'
        ' | p95 perfil / tablero / corrección (ms)'
        ' | Errores (%) | Fugas de datos | CPU por réplica (% prom. / máx.) | CPU PostgreSQL / k6 (% prom.)'
        ' | Solicitudes por réplica | Comprobación funcional | ¿Cumple el SLO? |',
        '|---|---|---|---|---|---|---|---|---|---|---|---|---|',
    ]
    for i, r in enumerate(corridas, start=1):
        cpu_web = ' · '.join(f'{fmt(p)} / {fmt(m)}' for _, (p, m) in sorted(r['cpu_web'].items())) or '—'
        reparto = ' · '.join(str(c) for _, c in r['por_replica']) or '—'
        funcional = ('OK' if r['funcional_ok'] else 'FALLA') + (
            f" ({r['detalle'].get('promedios_revisados', '?')} promedios, "
            f"{r['detalle'].get('anotaciones_historial', '?')}/{r['correcciones']} correcciones)")
        lineas.append(
            f"| {i} | {r['replicas']} réplica{'s' if r['replicas'] > 1 else ''} | {r['vus']} | {fmt(r['ops'])} "
            f"| {fmt(r['p95_consultas'])} "
            f"| {fmt(r['p95_perfil'])} / {fmt(r['p95_tablero'])} / {fmt(r['p95_correccion'])} "
            f"| {fmt(r['errores'], 2)} | {r['fugas']} | {cpu_web} "
            f"| {fmt(r['cpu_db'][0] if r['cpu_db'] else None)} / {fmt(r['cpu_k6'][0] if r['cpu_k6'] else None)} "
            f"| {reparto} | {funcional} | {'Sí' if r['cumple_slo'] else 'No'} |")

    lineas += ['', '## Efecto de la segunda réplica', '']
    for vus in sorted({r['vus'] for r in corridas}):
        una = next((r for r in corridas if r['vus'] == vus and r['replicas'] == 1), None)
        dos = next((r for r in corridas if r['vus'] == vus and r['replicas'] == 2), None)
        if una and dos and una['ops'] and dos['ops'] and una['p95_consultas'] and dos['p95_consultas']:
            lineas.append(
                f"- {vus} VU: operaciones/s {fmt(una['ops'])} → {fmt(dos['ops'])} "
                f"({fmt((dos['ops'] / una['ops'] - 1) * 100, 0, ' %')}); "
                f"p95 de consultas {fmt(una['p95_consultas'])} → {fmt(dos['p95_consultas'])} ms "
                f"({fmt((dos['p95_consultas'] / una['p95_consultas'] - 1) * 100, 0, ' %')}).")
    lineas += [
        '',
        '## Conclusión',
        '',
        '_Completar: ¿se cumplió el objetivo en cada nivel? ¿Qué efecto tuvo la segunda réplica? ¿Cuál es el recurso'
        ' limitante (CPU de las réplicas, de PostgreSQL o del generador en la misma instancia)?_',
        '',
        'Archivos de cada ejecución: `k6.txt` (salida), `k6.json` (métricas completas), `recursos.csv` (docker stats),'
        ' `replicas.csv` (solicitudes por réplica según el registro de Gunicorn), `verificacion.txt` (comprobación'
        ' funcional) y `datos.txt` (datos iniciales).',
        '',
    ]
    (raiz / 'resumen.md').write_text('\n'.join(lineas), encoding='utf-8')
    print('\n'.join(lineas))


if __name__ == '__main__':
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
