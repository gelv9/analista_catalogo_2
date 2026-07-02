# core/proveedores.py
# Módulo de base de conocimiento de proveedores.
# Extrae datos de contacto de portada y contraportada de catálogos PDF.
# Persiste en SQLite (data/proveedores.db).
#
# Estrategia de extracción:
#   pdfplumber → texto de página 1 y última página
#   regex      → teléfonos, emails, URLs
#   Claude API → nombre de marca (lo que regex no puede inferir)

import json
import re
import sqlite3
from datetime import datetime
from pathlib import Path

import pdfplumber

DB_PATH = Path("data/proveedores.db")


# ── Base de datos ─────────────────────────────────────────────────────────────

def _conectar():
    DB_PATH.parent.mkdir(exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    _crear_tablas(conn)
    return conn


def _crear_tablas(conn):
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS proveedores (
            id                   INTEGER PRIMARY KEY AUTOINCREMENT,
            nombre               TEXT NOT NULL UNIQUE,
            sitio_web            TEXT,
            fecha_actualizacion  TEXT NOT NULL,
            catalogos            TEXT NOT NULL DEFAULT '[]'
        );

        CREATE TABLE IF NOT EXISTS contactos (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            proveedor_id  INTEGER NOT NULL REFERENCES proveedores(id),
            telefono      TEXT,
            email         TEXT,
            direccion     TEXT
        );
    """)
    conn.commit()


# ── Extracción de texto ───────────────────────────────────────────────────────

def _extraer_texto_portada(ruta_pdf: str, paginas_proveedor: int = 2) -> str:
    """
    Extrae texto de las primeras N páginas y la última página del PDF.

    Parámetros:
        ruta_pdf          -- ruta al archivo PDF
        paginas_proveedor -- cuántas páginas iniciales revisar (default: 2)

    Limitar a portada/contraportada evita capturar números técnicos
    del producto (voltajes, RPM, dimensiones) como datos de contacto.
    """
    texto = ""
    with pdfplumber.open(ruta_pdf) as pdf:
        paginas = pdf.pages
        if not paginas:
            return texto

        total = len(paginas)

        # Primeras N páginas
        for i in range(min(paginas_proveedor, total)):
            texto += (paginas[i].extract_text() or "") + "\n"

        # Última página, si no fue incluida ya en las primeras N
        if total > paginas_proveedor:
            texto += (paginas[-1].extract_text() or "") + "\n"

    return texto


# ── Extracción con regex ──────────────────────────────────────────────────────

# Teléfonos: exige prefijo internacional (+) o código de área entre paréntesis
# Acepta: +54 341 792 1137 | +54 3404 480715 | (011) 4444-5555
# Rechaza: secuencias numéricas técnicas sin prefijo (220, 50Hz, etc.)
_RE_TELEFONO = re.compile(
    r'(?:\+\d{1,3}[\s\-]?(?:\d[\s\-]?){6,14}\d'   # +54 341 792 1137
    r'|\(\d{2,5}\)[\s\-]?\d{3,5}[\s\-]?\d{3,5})'   # (011) 4444-5555
)

# Emails
_RE_EMAIL = re.compile(
    r'[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}'
)

# URLs / sitios web
_RE_URL = re.compile(
    r'(?:https?://|www\.)[a-zA-Z0-9\-]+(?:\.[a-zA-Z]{2,})+'
    r'(?:/[^\s]*)?',
    re.IGNORECASE
)

def _extraer_con_regex(texto: str) -> dict:
    """Aplica regex al texto y retorna listas de matches."""
    telefonos = list(dict.fromkeys(
        t.strip() for t in _RE_TELEFONO.findall(texto)
        if len(t.strip()) >= 8
    ))
    emails = list(dict.fromkeys(_RE_EMAIL.findall(texto)))
    urls = list(dict.fromkeys(_RE_URL.findall(texto)))
    return {"telefonos": telefonos, "emails": emails, "urls": urls}


# ── Extracción con Claude ─────────────────────────────────────────────────────

def _extraer_nombre_con_claude(texto: str) -> str | None:
    """
    Usa Claude API para identificar el nombre de marca del proveedor.
    Solo se llama si el texto tiene contenido suficiente.
    Retorna el nombre como string o None si no puede determinarlo.
    """
    import anthropic
    import os

    if not texto.strip():
        return None

    cliente = anthropic.Anthropic(api_key=os.getenv("ANTHROPIC_API_KEY"))

    prompt = f"""Tenés el siguiente texto extraído de la portada y contraportada de un catálogo industrial.
Tu tarea es identificar el nombre de la marca o empresa que fabrica o distribuye los productos.

Respondé ÚNICAMENTE con el nombre de la marca, sin explicaciones, sin puntuación adicional.
Si no podés determinarlo con certeza, respondé exactamente: DESCONOCIDO

Texto:
{texto[:2000]}"""

    respuesta = cliente.messages.create(
        model="claude-sonnet-4-5",
        max_tokens=50,
        temperature=0.0,
        messages=[{"role": "user", "content": prompt}]
    )

    nombre = respuesta.content[0].text.strip()
    return None if nombre == "DESCONOCIDO" else nombre


# ── Lógica principal ──────────────────────────────────────────────────────────

def procesar_proveedor(ruta_pdf: str, nombre_catalogo: str, paginas_proveedor: int = 2) -> dict | None:
    """
    Extrae datos del proveedor de un PDF y los persiste.
    Si el proveedor ya existe (por nombre), actualiza sin duplicar.

    Parámetros:
        ruta_pdf          -- ruta al archivo PDF
        nombre_catalogo   -- nombre del archivo, para registrar en la lista de catálogos
        paginas_proveedor -- cuántas páginas iniciales analizar (default: 2)
                            Ajustar si el catálogo tiene más páginas de presentación.

    Retorna dict con los datos extraídos, o None si no se pudo identificar el proveedor.
    """
    # 1. Extraer texto de portada y contraportada
    texto = _extraer_texto_portada(ruta_pdf, paginas_proveedor=paginas_proveedor)
    if not texto.strip():
        return None

    # 2. Regex: teléfonos, emails, URLs
    datos_regex = _extraer_con_regex(texto)

    # 3. Claude: nombre de marca
    nombre = _extraer_nombre_con_claude(texto)
    if not nombre:
        return None

    # 4. Sitio web: primer resultado de URLs o None
    sitio_web = datos_regex["urls"][0] if datos_regex["urls"] else None

    # 5. Persistir
    conn = _conectar()
    try:
        fecha = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        fila = conn.execute(
            "SELECT id, catalogos FROM proveedores WHERE nombre = ?", (nombre,)
        ).fetchone()

        if fila:
            # Proveedor existente: agregar catálogo a la lista si no está
            proveedor_id = fila["id"]
            catalogos = json.loads(fila["catalogos"])
            if nombre_catalogo not in catalogos:
                catalogos.append(nombre_catalogo)
            conn.execute(
                "UPDATE proveedores SET sitio_web=?, fecha_actualizacion=?, catalogos=? WHERE id=?",
                (sitio_web, fecha, json.dumps(catalogos), proveedor_id)
            )
        else:
            # Proveedor nuevo
            cur = conn.execute(
                "INSERT INTO proveedores (nombre, sitio_web, fecha_actualizacion, catalogos) VALUES (?,?,?,?)",
                (nombre, sitio_web, fecha, json.dumps([nombre_catalogo]))
            )
            proveedor_id = cur.lastrowid

        # Contactos: insertar solo los que no existen ya para este proveedor
        existentes = conn.execute(
            "SELECT telefono, email FROM contactos WHERE proveedor_id=?", (proveedor_id,)
        ).fetchall()
        telefonos_existentes = {r["telefono"] for r in existentes}
        emails_existentes = {r["email"] for r in existentes}

        # Emparejar teléfonos y emails por posición para agrupar por sucursal
        max_contactos = max(
            len(datos_regex["telefonos"]),
            len(datos_regex["emails"]),
            1
        )
        for i in range(max_contactos):
            tel = datos_regex["telefonos"][i] if i < len(datos_regex["telefonos"]) else None
            mail = datos_regex["emails"][i] if i < len(datos_regex["emails"]) else None

            # No insertar si el teléfono o email ya existe para este proveedor
            if tel and tel in telefonos_existentes:
                continue
            if mail and mail in emails_existentes:
                continue
            if tel or mail:
                conn.execute(
                    "INSERT INTO contactos (proveedor_id, telefono, email, direccion) VALUES (?,?,?,?)",
                    (proveedor_id, tel, mail, None)
                )

        conn.commit()

        return {
            "nombre": nombre,
            "sitio_web": sitio_web,
            "telefonos": datos_regex["telefonos"],
            "emails": datos_regex["emails"],
            "catalogos": json.loads(
                conn.execute("SELECT catalogos FROM proveedores WHERE id=?", (proveedor_id,))
                .fetchone()["catalogos"]
            )
        }

    finally:
        conn.close()


# ── Consultas ─────────────────────────────────────────────────────────────────

def obtener_proveedores() -> list:
    """Retorna todos los proveedores con sus contactos."""
    conn = _conectar()
    try:
        filas = conn.execute(
            "SELECT * FROM proveedores ORDER BY nombre ASC"
        ).fetchall()

        resultado = []
        for fila in filas:
            contactos = conn.execute(
                "SELECT * FROM contactos WHERE proveedor_id=?", (fila["id"],)
            ).fetchall()
            resultado.append({
                "id": fila["id"],
                "nombre": fila["nombre"],
                "sitio_web": fila["sitio_web"],
                "fecha_actualizacion": fila["fecha_actualizacion"],
                "catalogos": json.loads(fila["catalogos"]),
                "contactos": [dict(c) for c in contactos]
            })
        return resultado
    finally:
        conn.close()