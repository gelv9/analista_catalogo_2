# app.py
# Interfaz principal del sistema analista_catalogo.
# Navegación por sidebar con botones. Título fijo en área principal.
# Imports pesados al inicio para evitar lentitud entre secciones.

import glob
import json
from pathlib import Path
from datetime import date

import streamlit as st
from dotenv import load_dotenv

load_dotenv()

st.set_page_config(
    page_title="Analista de Catálogos",
    page_icon=None,
    layout="wide"
)

# ── Imports del core al inicio (evita recarga en cada cambio de sección) ────
try:
    from core.qdrant_client import get_cliente
    from core.detector import indexar_pdf, detectar_paginas_curva
    from core.render import pagina_a_imagen
    from core.extractor_curvas import extraer_curvas
    from core.extractor_tablas import extraer_tablas, construir_tabla
    from core.pipeline import es_tabla_real
    from core.indexador import indexar_catalogo
    from core.exportador import exportar_excel_bytes, exportar_json_productos
    from core.comparador import comparar_desde_texto, comparar_desde_json
    from core.reporte_pdf import generar_reporte_pdf
    from core.historial import guardar_comparacion, obtener_comparaciones, eliminar_comparacion
    from core.proveedores import procesar_proveedor, obtener_proveedores
    _core_ok = True
except Exception as e:
    _core_ok = False
    _core_error = str(e)

# ── CSS ─────────────────────────────────────────────────────────────────────
st.markdown("""
<style>
/* Empuja el footer al fondo usando el contenedor scrollable del sidebar */
[data-testid="stSidebarContent"] {
    display: flex;
    flex-direction: column;
    height: 100%;
    overflow-y: auto;
}
.sidebar-spacer {
    flex: 1;
}
.sidebar-footer {
    padding-top: 0.8rem;
    border-top: 1px solid rgba(128,128,128,0.2);
    font-size: 0.72rem;
    color: rgba(128,128,128,0.75);
    line-height: 1.7;
}
</style>
""", unsafe_allow_html=True)

# ── Estado de navegación ─────────────────────────────────────────────────────
if "seccion" not in st.session_state:
    st.session_state["seccion"] = "Cargar catálogo"

def ir_a(nombre):
    st.session_state["seccion"] = nombre

# ── Helpers de render: semáforo + tabla comparativa ──────────────────────────

_COLOR_BG = {
    "COMPATIBLE":        "#e8f5e9",
    "INCOMPATIBLE":      "#fdecea",
    "REQUIERE_REVISION": "#fff8e1",
}
_COLOR_TEXTO = {
    "COMPATIBLE":        "#1a6e1a",
    "INCOMPATIBLE":      "#8b0000",
    "REQUIERE_REVISION": "#7a4f00",
}
_COLOR_BORDE = {
    "COMPATIBLE":        "#1a6e1a",
    "INCOMPATIBLE":      "#8b0000",
    "REQUIERE_REVISION": "#b8860b",
}
_ICONO_ESTADO = {
    "ok":       "✅",
    "alerta":   "⚠️",
    "error":    "❌",
    "sin_dato": "—",
}


def _render_tabla_html(tabla: list):
    """
    Renderiza la tabla comparativa como HTML con colores por fila según estado.
    Filas de núcleo de seguridad llevan fondo naranja claro para diferenciarlas.
    """
    COLOR_FILA = {
        "ok":       "#f0faf0",
        "alerta":   "#fffbeb",
        "error":    "#fff5f5",
        "sin_dato": "#fafafa",
    }
    ICONO_HTML = {
        "ok":       "<span style='color:#1a6e1a;font-weight:700;'>✓</span>",
        "alerta":   "<span style='color:#b8860b;font-weight:700;'>⚠</span>",
        "error":    "<span style='color:#8b0000;font-weight:700;'>✗</span>",
        "sin_dato": "<span style='color:#808080;'>—</span>",
    }
    cabecera = (
        "<tr style='background:#2e6da4;color:white;font-size:0.82rem;'>"
        "<th style='padding:6px 8px;text-align:left;'>Parámetro</th>"
        "<th style='padding:6px 8px;text-align:left;'>Solicitado</th>"
        "<th style='padding:6px 8px;text-align:left;'>Candidato</th>"
        "<th style='padding:6px 8px;text-align:center;'>Diferencia</th>"
        "<th style='padding:6px 8px;text-align:center;width:40px;'></th>"
        "</tr>"
    )
    filas_html = []
    for f in tabla:
        estado = f.get("estado", "sin_dato")
        # Núcleo de seguridad: fondo naranja claro, independiente del estado
        bg = "#fff3e0" if f.get("nucleo_seguridad") else COLOR_FILA.get(estado, "#fafafa")
        icono = ICONO_HTML.get(estado, "—")
        param = f.get("parametro") or "—"
        nota  = f.get("nota", "")
        if nota:
            param = f"{param}<br/><span style='font-size:0.72rem;color:#666;'>{nota}</span>"
        filas_html.append(
            f"<tr style='background:{bg};font-size:0.82rem;border-bottom:1px solid #e0e0e0;'>"
            f"<td style='padding:5px 8px;'>{param}</td>"
            f"<td style='padding:5px 8px;'>{f.get('solicitado') or '—'}</td>"
            f"<td style='padding:5px 8px;'>{f.get('candidato') or '—'}</td>"
            f"<td style='padding:5px 8px;text-align:center;'>{f.get('diferencia') or '—'}</td>"
            f"<td style='padding:5px 8px;text-align:center;'>{icono}</td>"
            f"</tr>"
        )
    html = (
        "<div style='overflow-x:auto;'>"
        "<table style='width:100%;border-collapse:collapse;'>"
        f"<thead>{cabecera}</thead>"
        f"<tbody>{''.join(filas_html)}</tbody>"
        "</table></div>"
    )
    st.markdown(html, unsafe_allow_html=True)


def mostrar_resultado(r: dict, key_prefix: str = ""):
    """
    Renderiza un resultado de comparación:
      - Bloque semáforo (color según veredicto LLM) + tabla comparativa
      - Pie condicional con datos no verificados
      - Botón de descarga PDF
    """
    reporte = r.get("reporte", {})

    # Compatibilidad con reportes viejos guardados como string markdown
    if isinstance(reporte, str):
        reporte = {
            "veredicto":    "REQUIERE_REVISION",
            "resumen":      "",
            "tabla":        [],
            "no_verificado": [],
            "raw":          reporte,
        }

    veredicto = reporte.get("veredicto", "REQUIERE_REVISION")
    resumen   = reporte.get("resumen", "")
    tabla     = reporte.get("tabla", [])
    no_ver    = reporte.get("no_verificado", [])
    score     = r.get("score_similitud", 0)
    modelo    = r.get("modelo", "")
    consulta  = r.get("consulta", "")

    bg    = _COLOR_BG.get(veredicto, "#fff8e1")
    texto = _COLOR_TEXTO.get(veredicto, "#7a4f00")
    borde = _COLOR_BORDE.get(veredicto, "#b8860b")

    # ── Layout: bloque semáforo izquierda | tabla derecha ────────────────────
    col_badge, col_tabla = st.columns([1, 2.8], gap="medium")

    with col_badge:
        st.markdown(
            f"""<div style="
                background:{bg};border:2px solid {borde};border-radius:12px;
                padding:1.2rem 1rem;height:100%;
                display:flex;flex-direction:column;justify-content:center;">
                <div style="font-size:1.3rem;font-weight:700;color:{texto};line-height:1.2;">
                    {veredicto.replace('_', ' ')}
                </div>
                <div style="font-size:0.82rem;color:{texto};margin-top:0.5rem;line-height:1.4;">
                    {resumen}
                </div>
                <div style="margin-top:1rem;font-size:0.78rem;color:#555;">
                    <b>{modelo}</b><br/>Similitud: {score:.1%}
                </div>
            </div>""",
            unsafe_allow_html=True,
        )

    with col_tabla:
        if tabla:
            _render_tabla_html(tabla)
        else:
            st.info("Sin parámetros comparables disponibles.")

    # ── Pie: no verificado ────────────────────────────────────────────────────
    if no_ver:
        st.caption("**No verificado:** " + " · ".join(no_ver))

    # Fallback texto crudo (reportes viejos del historial)
    if reporte.get("raw"):
        with st.expander("Ver reporte anterior completo"):
            st.markdown(reporte["raw"])

    # ── Botón descarga PDF ────────────────────────────────────────────────────
    pdf_bytes = generar_reporte_pdf(
        consulta=consulta,
        modelo_candidato=modelo,
        score_similitud=score,
        reporte_md=reporte,
    )
    st.download_button(
        label="Descargar reporte PDF",
        data=pdf_bytes,
        file_name=f"reporte_{modelo.replace(' ', '_')}.pdf",
        mime="application/pdf",
        key=f"{key_prefix}_dl_{modelo}",
    )
    st.divider()


# ── Estado del sistema cacheado (no reconecta en cada rerender) ──────────────
@st.cache_data(ttl=30, show_spinner=False)
def obtener_estado_sistema():
    """Consulta Qdrant y cuenta catálogos. Se refresca cada 30 segundos."""
    try:
        from core.qdrant_client import get_cliente as _get
        c = _get()
        info = c.get_collection("productos")
        return {"ok": True, "productos": info.points_count, "catalogos": len(glob.glob("outputs/*.json"))}
    except Exception:
        return {"ok": False, "productos": 0, "catalogos": 0}

# ── Sidebar ──────────────────────────────────────────────────────────────────
with st.sidebar:
    secciones = [
        "Cargar catálogo",
        "Exportar datos",
        "Comparar productos",
        "Historial de comparaciones",
        "Proveedores",
        "Productos indexados",
    ]

    for nombre in secciones:
        activo = st.session_state["seccion"] == nombre
        etiqueta = f"**{nombre}**" if activo else nombre
        st.button(
            etiqueta,
            key=f"nav_{nombre}",
            on_click=ir_a,
            args=(nombre,),
            use_container_width=True,
        )

    # Spacer que empuja el footer al fondo
    st.markdown('<div class="sidebar-spacer"></div>', unsafe_allow_html=True)

    # Footer con estado del sistema y versión
    estado = obtener_estado_sistema()
    if estado["ok"]:
        footer_estado = f"🟢 Qdrant conectado<br>{estado['productos']} productos &nbsp;·&nbsp; {estado['catalogos']} catálogos"
    else:
        footer_estado = "🔴 Qdrant no disponible<br>Verificá que Docker esté corriendo"

    st.markdown(
        f'<div class="sidebar-footer">{footer_estado}<br>v0.1.0 &nbsp;·&nbsp; desarrollo</div>',
        unsafe_allow_html=True
    )

# ── Título fijo ──────────────────────────────────────────────────────────────
st.header("Analista de Catálogos Industriales")
st.caption("Extracción, indexado y comparación de productos técnicos")
st.divider()

seccion = st.session_state["seccion"]

if not _core_ok:
    st.error(f"Error al cargar módulos del core: {_core_error}")
    st.stop()


# ════════════════════════════════════════════════════════════════════════════
# SECCIÓN 1 — CARGAR CATÁLOGO
# ════════════════════════════════════════════════════════════════════════════
if seccion == "Cargar catálogo":
    st.subheader("Cargar catálogo PDF")
    st.info(
        "Subí el PDF de un catálogo industrial. El sistema detecta automáticamente "
        "las páginas con gráficos/curvas y las páginas con tablas, las procesa y "
        "las indexa en la base para futuras comparaciones."
    )

    pdf_file = st.file_uploader("Seleccioná el PDF", type="pdf")

    if pdf_file:
        st.write(f"**Archivo:** {pdf_file.name} ({pdf_file.size/1024:.0f} KB)")

        nombre_indice = st.text_input(
            "Nombre del índice ColPali",
            value=Path(pdf_file.name).stem[:20].strip().replace(" ", "_"),
            help="Identificador único para este catálogo en el índice visual"
        )

        paginas_prov = st.number_input(
            "Páginas con datos del proveedor (portada)",
            min_value=1, max_value=10, value=2, step=1,
            help="Cuántas páginas iniciales contienen datos de contacto del proveedor. "
                 "La última página siempre se incluye. Default: 2."
        )

        if st.button("Procesar e indexar", type="primary"):
            tmp_dir = Path("temp")
            tmp_dir.mkdir(exist_ok=True)
            ruta_pdf = tmp_dir / pdf_file.name
            ruta_pdf.write_bytes(pdf_file.read())

            Path("outputs").mkdir(exist_ok=True)
            ruta_json = Path("outputs") / f"{Path(pdf_file.name).stem}.json"

            with st.status("Procesando catálogo...", expanded=True) as status:

                st.write("Detectando páginas con curvas (ColPali)...")
                modelo_colpali = indexar_pdf(str(ruta_pdf), nombre_indice)
                paginas_curva = detectar_paginas_curva(modelo_colpali)
                st.write(f"Páginas con curvas: {paginas_curva}")

                st.write("Extrayendo curvas (Claude API)...")
                graficos = []
                prog = st.progress(0)
                for i, pag in enumerate(paginas_curva):
                    imagen = pagina_a_imagen(str(ruta_pdf), pag)
                    graficos.append({"pagina": pag, "datos": extraer_curvas(imagen)})
                    prog.progress((i + 1) / len(paginas_curva))
                st.write(f"{len(graficos)} curvas extraídas")

                st.write("Extrayendo tablas (pdfplumber)...")
                crudas = extraer_tablas(str(ruta_pdf))
                candidatas = [
                    t for t in crudas
                    if t["pagina"] not in paginas_curva and es_tabla_real(t["cruda"])
                ]
                tablas = []
                prog2 = st.progress(0)
                for i, t in enumerate(candidatas):
                    construida = construir_tabla(t["cruda"])
                    tablas.append({"pagina": t["pagina"], **construida})
                    prog2.progress((i + 1) / len(candidatas))
                st.write(f"{len(tablas)} tablas extraídas")

                st.write("Guardando JSON...")
                catalogo = {
                    "fuente": {
                        "archivo": pdf_file.name,
                        "fecha_extraccion": str(date.today()),
                        "paginas_curva": paginas_curva,
                    },
                    "graficos": graficos,
                    "tablas": tablas,
                }
                ruta_json.write_text(
                    json.dumps(catalogo, ensure_ascii=False, indent=2),
                    encoding="utf-8"
                )

                st.write("Indexando en Qdrant...")
                n = indexar_catalogo(str(ruta_json))
                st.write(f"{n} productos indexados")

                status.update(label="Catálogo procesado e indexado", state="complete")

            # Extracción automática de datos del proveedor
            with st.spinner("Extrayendo datos del proveedor..."):
                try:
                    datos_prov = procesar_proveedor(str(ruta_pdf), pdf_file.name, paginas_proveedor=paginas_prov)
                    if datos_prov:
                        st.success(f"Catálogo listo. Proveedor registrado: {datos_prov['nombre']}")
                    else:
                        st.success("Catálogo listo. No se pudieron identificar datos del proveedor.")
                except Exception as e:
                    st.success("Catálogo listo.")
                    st.warning(f"Datos del proveedor no extraídos: {e}")
            st.session_state["ultimo_json"] = str(ruta_json)


# ════════════════════════════════════════════════════════════════════════════
# SECCIÓN 2 — EXPORTAR DATOS
# ════════════════════════════════════════════════════════════════════════════
elif seccion == "Exportar datos":
    st.subheader("Exportar datos del catálogo")

    jsons = glob.glob("outputs/*.json")
    if not jsons:
        st.warning("No hay catálogos procesados todavía.")
    else:
        catalogo_sel = st.selectbox(
            "Seleccioná el catálogo",
            jsons,
            format_func=lambda x: Path(x).stem
        )

        col1, col2 = st.columns(2)

        with col1:
            if st.button("Generar Excel"):
                nombre_archivo = Path(catalogo_sel).stem + ".xlsx"
                datos_xlsx = exportar_excel_bytes(catalogo_sel)
                st.download_button(
                    label="Descargar Excel",
                    data=datos_xlsx,
                    file_name=nombre_archivo,
                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                )

        with col2:
            if st.button("Generar JSON productos"):
                ruta_prod = exportar_json_productos(catalogo_sel)
                with open(ruta_prod, "r", encoding="utf-8") as f:
                    st.download_button(
                        label="Descargar JSON",
                        data=f.read(),
                        file_name="productos.json",
                        mime="application/json"
                    )

        with st.expander("Vista previa del catálogo"):
            datos = json.loads(Path(catalogo_sel).read_text(encoding="utf-8"))
            st.write(f"**Gráficos:** {len(datos.get('graficos', []))}")
            st.write(f"**Tablas:** {len(datos.get('tablas', []))}")
            for g in datos.get("graficos", []):
                titulo = g.get("datos", {}).get("titulo", "sin título")
                st.caption(f"• Pág {g['pagina']}: {titulo}")


# ════════════════════════════════════════════════════════════════════════════
# SECCIÓN 3 — COMPARAR PRODUCTOS
# ════════════════════════════════════════════════════════════════════════════
elif seccion == "Comparar productos":
    st.subheader("Comparar productos")

    modo = st.radio(
        "Modo de entrada",
        ["Consulta en texto libre", "PDF nuevo"],
        horizontal=True,
        key="modo_comparacion"
    )

    if modo == "Consulta en texto libre":

        if "resultados_pdf" in st.session_state:
            del st.session_state["resultados_pdf"]

        consulta = st.text_area(
            "Describí el producto que necesitás",
            placeholder=(
                "Ej: Bomba centrífuga, caudal 100 GPM, carga 150 pies, "
                "conexión roscada 2 pulgadas, motor trifásico 5HP, 3600 RPM."
            ),
            height=120,
            key="consulta_input"
        )
        top_k = st.slider("Cantidad de candidatos a comparar", 1, 5, 2, key="topk_texto")

        if st.button("Buscar y comparar", type="primary", key="btn_texto"):
            if not consulta.strip():
                st.warning("Escribí una descripción del producto.")
            else:
                with st.spinner("Buscando candidatos y generando reportes..."):
                    resultados_texto = comparar_desde_texto(consulta, top_k=top_k)
                    st.session_state["resultados_texto"] = resultados_texto
                    st.session_state["consulta_texto"] = consulta
                    # Guardado automático en historial
                    guardar_comparacion(tipo="texto", consulta=consulta, resultados=resultados_texto)

        if "resultados_texto" in st.session_state:
            st.divider()
            for r in st.session_state["resultados_texto"]:
                r["consulta"] = st.session_state.get("consulta_texto", "")
                mostrar_resultado(r, key_prefix="texto")

    else:

        if "resultados_texto" in st.session_state:
            del st.session_state["resultados_texto"]

        pdf_nuevo = st.file_uploader(
            "Subí el PDF del producto alternativo",
            type="pdf",
            key="pdf_comparar"
        )

        if pdf_nuevo:
            nombre_indice_nuevo = st.text_input(
                "Nombre del índice para este PDF",
                value=f"nuevo_{Path(pdf_nuevo.name).stem[:15].strip().replace(' ', '_')}",
                key="indice_nuevo"
            )
            top_k2 = st.slider("Cantidad de candidatos", 1, 5, 2, key="topk2")

            if st.button("Procesar y comparar", type="primary", key="btn_pdf"):
                tmp_dir = Path("temp")
                tmp_dir.mkdir(exist_ok=True)
                ruta_nuevo = tmp_dir / pdf_nuevo.name
                ruta_nuevo.write_bytes(pdf_nuevo.read())

                with st.status("Procesando PDF nuevo...", expanded=True) as status:
                    st.write("Detectando curvas...")
                    modelo_nuevo = indexar_pdf(str(ruta_nuevo), nombre_indice_nuevo)
                    paginas_curva_nuevo = detectar_paginas_curva(modelo_nuevo)
                    st.write(f"Páginas con curvas: {paginas_curva_nuevo}")

                    st.write("Extrayendo curvas...")
                    graficos_nuevo = []
                    for pag in paginas_curva_nuevo:
                        imagen = pagina_a_imagen(str(ruta_nuevo), pag)
                        graficos_nuevo.append({
                            "pagina": pag,
                            "datos": extraer_curvas(imagen)
                        })

                    st.write("Extrayendo tablas...")
                    crudas_nuevo = extraer_tablas(str(ruta_nuevo))
                    candidatas_nuevo = [
                        t for t in crudas_nuevo
                        if t["pagina"] not in paginas_curva_nuevo
                        and es_tabla_real(t["cruda"])
                    ]
                    tablas_nuevo = []
                    for t in candidatas_nuevo:
                        construida = construir_tabla(t["cruda"])
                        tablas_nuevo.append({"pagina": t["pagina"], **construida})

                    producto_nuevo = {
                        "fuente": pdf_nuevo.name,
                        "graficos": graficos_nuevo,
                        "tablas": tablas_nuevo,
                    }

                    st.write("Comparando con base de conocimiento...")
                    resultados_pdf = comparar_desde_json(producto_nuevo, top_k=top_k2)
                    st.session_state["resultados_pdf"] = resultados_pdf
                    st.session_state["consulta_pdf"] = pdf_nuevo.name
                    # Guardado automático en historial
                    guardar_comparacion(tipo="pdf", consulta=pdf_nuevo.name, resultados=resultados_pdf)
                    status.update(label="Comparación lista", state="complete")

        if "resultados_pdf" in st.session_state:
            st.divider()
            for r in st.session_state["resultados_pdf"]:
                r["consulta"] = st.session_state.get("consulta_pdf", "")
                mostrar_resultado(r, key_prefix="pdf")


# ════════════════════════════════════════════════════════════════════════════
# SECCIÓN 4 — HISTORIAL DE COMPARACIONES
# ════════════════════════════════════════════════════════════════════════════
elif seccion == "Historial de comparaciones":
    st.subheader("Historial de comparaciones")

    comparaciones = obtener_comparaciones(limite=100)

    if not comparaciones:
        st.info("Todavía no hay comparaciones registradas.")
    else:
        st.caption(f"{len(comparaciones)} comparaciones registradas")
        st.divider()

        for idx, comp in enumerate(comparaciones):
            tipo_label = "Texto libre" if comp["tipo"] == "texto" else "PDF"
            n_resultados = len(comp["resultados"])
            encabezado = f"{comp['fecha']}  —  {tipo_label}  —  {n_resultados} candidato{'s' if n_resultados != 1 else ''}"

            with st.expander(encabezado):
                st.caption(f"Consulta: {comp['consulta']}")
                st.divider()

                for r in comp["resultados"]:
                    r["consulta"] = comp["consulta"]
                    mostrar_resultado(r, key_prefix=f"hist_{idx}_{comp['id']}")

                # Botón eliminar una sola vez por comparación, fuera del loop de resultados
                if st.button("Eliminar comparación", key=f"hist_del_{idx}_{comp['id']}"):
                    eliminar_comparacion(comp["id"])
                    st.rerun()


# ════════════════════════════════════════════════════════════════════════════
# SECCIÓN 5 — PROVEEDORES
# ════════════════════════════════════════════════════════════════════════════
elif seccion == "Proveedores":
    st.subheader("Proveedores")

    proveedores = obtener_proveedores()

    if not proveedores:
        st.info("Todavía no hay proveedores registrados. Se extraen automáticamente al cargar un catálogo.")
    else:
        st.caption(f"{len(proveedores)} proveedores registrados")
        st.divider()

        for prov in proveedores:
            with st.expander(f"**{prov['nombre']}**"):
                col1, col2 = st.columns(2)

                with col1:
                    st.markdown("**Contactos**")
                    for c in prov["contactos"]:
                        if c["telefono"]:
                            st.caption(f"Tel: {c['telefono']}")
                        if c["email"]:
                            st.caption(f"Email: {c['email']}")
                        if c["direccion"]:
                            st.caption(f"Dir: {c['direccion']}")
                    if not prov["contactos"]:
                        st.caption("Sin contactos registrados")

                with col2:
                    st.markdown("**Catálogos indexados**")
                    for cat in prov["catalogos"]:
                        st.caption(f"• {cat}")
                    if prov["sitio_web"]:
                        st.markdown(f"**Sitio web:** {prov['sitio_web']}")

                st.caption(f"Última actualización: {prov['fecha_actualizacion']}")


# ════════════════════════════════════════════════════════════════════════════
# SECCIÓN 6 — PRODUCTOS INDEXADOS
# ════════════════════════════════════════════════════════════════════════════
elif seccion == "Productos indexados":
    st.subheader("Productos indexados")
    try:
        cliente = get_cliente()
        info = cliente.get_collection("productos")
        st.success(f"{info.points_count} productos en la base")
        res = cliente.scroll("productos", limit=100, with_payload=True, with_vectors=False)
        productos = res[0]
        if productos:
            for p in productos:
                payload = p.payload
                with st.expander(payload.get("modelo", f"ID {p.id}")):
                    st.json(payload)
        else:
            st.info("No hay productos indexados todavía.")
    except Exception as e:
        st.warning(f"Base vacía o no inicializada: {e}")