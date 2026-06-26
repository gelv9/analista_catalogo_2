# core/historial.py
# Módulo de historial de comparaciones.
# Persiste cada comparación en SQLite (data/historial.db).
# Tablas:
#   comparaciones — una fila por consulta
#   resultados    — una fila por candidato encontrado

import sqlite3
from datetime import datetime
from pathlib import Path

# Ruta del archivo de base de datos
DB_PATH = Path("data/historial.db")


def _conectar():
    """Abre la conexión y garantiza que las tablas existen."""
    DB_PATH.parent.mkdir(exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row  # permite acceder columnas por nombre
    _crear_tablas(conn)
    return conn


def _crear_tablas(conn):
    """Crea las tablas si no existen. Idempotente."""
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS comparaciones (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            fecha       TEXT NOT NULL,
            tipo        TEXT NOT NULL,  -- 'texto' | 'pdf'
            consulta    TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS resultados (
            id               INTEGER PRIMARY KEY AUTOINCREMENT,
            comparacion_id   INTEGER NOT NULL REFERENCES comparaciones(id),
            modelo           TEXT NOT NULL,
            score_similitud  TEXT,
            reporte          TEXT
        );
    """)
    conn.commit()


def guardar_comparacion(tipo: str, consulta: str, resultados: list) -> int:
    """
    Guarda una comparación completa en el historial.

    Parámetros:
        tipo      -- 'texto' o 'pdf'
        consulta  -- texto de la consulta o nombre del archivo PDF
        resultados -- lista de dicts con claves: modelo, score_similitud, reporte

    Retorna el id de la comparación insertada.
    """
    conn = _conectar()
    try:
        fecha = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        cur = conn.execute(
            "INSERT INTO comparaciones (fecha, tipo, consulta) VALUES (?, ?, ?)",
            (fecha, tipo, consulta)
        )
        comparacion_id = cur.lastrowid

        for r in resultados:
            conn.execute(
                """INSERT INTO resultados (comparacion_id, modelo, score_similitud, reporte)
                   VALUES (?, ?, ?, ?)""",
                (comparacion_id, r["modelo"], str(r.get("score_similitud", "")), r.get("reporte", ""))
            )

        conn.commit()
        return comparacion_id
    finally:
        conn.close()


def obtener_comparaciones(limite: int = 100) -> list:
    """
    Retorna las últimas comparaciones ordenadas por fecha descendente.
    Cada elemento incluye la lista de resultados asociados.
    """
    conn = _conectar()
    try:
        filas = conn.execute(
            "SELECT * FROM comparaciones ORDER BY fecha DESC LIMIT ?",
            (limite,)
        ).fetchall()

        comparaciones = []
        for fila in filas:
            resultados = conn.execute(
                "SELECT * FROM resultados WHERE comparacion_id = ?",
                (fila["id"],)
            ).fetchall()
            comparaciones.append({
                "id": fila["id"],
                "fecha": fila["fecha"],
                "tipo": fila["tipo"],
                "consulta": fila["consulta"],
                "resultados": [dict(r) for r in resultados]
            })

        return comparaciones
    finally:
        conn.close()


def eliminar_comparacion(comparacion_id: int):
    """Elimina una comparación y sus resultados asociados."""
    conn = _conectar()
    try:
        conn.execute("DELETE FROM resultados WHERE comparacion_id = ?", (comparacion_id,))
        conn.execute("DELETE FROM comparaciones WHERE id = ?", (comparacion_id,))
        conn.commit()
    finally:
        conn.close()