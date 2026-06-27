# Analista de Catálogos Industriales

Sistema RAG multimodal para análisis automatizado de catálogos técnicos en PDF. Procesa documentos de proveedores industriales, extrae datos de tablas y gráficos, los indexa en una base vectorial y permite comparar productos por características en lenguaje natural.

---

## Qué problema resuelve

En contextos industriales, comparar un componente disponible contra uno requerido implica revisar manualmente catálogos de decenas de páginas, interpretar curvas de desempeño y cruzar especificaciones técnicas de distintos proveedores. Este sistema automatiza ese proceso completo.

---

## Funcionalidades

- **Carga y procesamiento de catálogos PDF**: detecta automáticamente páginas con tablas y páginas con gráficos/curvas de desempeño
- **Extracción multimodal**: tablas con `pdfplumber`, curvas y gráficos técnicos vía Claude API (visión)
- **Indexado vectorial**: los productos extraídos se almacenan en Qdrant para búsqueda semántica
- **Comparación de productos**: por descripción en texto libre o subiendo un PDF alternativo
- **Generación de reportes**: exporta la comparación en PDF descargable
- **Exportación de datos**: Excel y JSON por catálogo
- **Registro de proveedores**: extrae automáticamente datos de contacto de las páginas iniciales del catálogo
- **Historial de comparaciones**: guarda y permite revisar comparaciones anteriores

---

## Stack tecnológico

| Capa | Tecnología |
|---|---|
| Interfaz | Streamlit |
| Visión / LLM | Claude API (Anthropic) |
| Extracción de tablas | pdfplumber |
| Detección visual | ColPali |
| Base vectorial | Qdrant |
| Validación de datos | Pydantic |
| Deploy | Docker + Docker Compose |

---

## Requisitos

- Docker Desktop instalado y corriendo
- API key de Anthropic (obtener en https://console.anthropic.com/settings/keys)

No se requiere instalar Python ni dependencias manualmente.

---

## Instalación y uso

```bash
# 1. Clonar el repositorio
git clone https://github.com/gelv9/analista_catalogo_2.git
cd analista_catalogo_2

# 2. Configurar la API key
cp .env.example .env
# Editar .env y reemplazar con tu API key:
# ANTHROPIC_API_KEY=sk-ant-tu-key-aqui

# 3. Levantar los servicios
docker compose up
```

La primera vez tarda unos minutos mientras Docker descarga las imágenes. Las siguientes veces arranca en segundos.

Una vez que los servicios estén listos, abrir en el navegador:

```
http://localhost:8501
```

Para detener:

```bash
docker compose down
```

---

## Flujo de uso

1. **Cargar catálogo**: subir un PDF de proveedor. El sistema detecta, extrae e indexa automáticamente
2. **Comparar productos**: describir el componente requerido en texto libre, o subir el PDF del producto alternativo
3. **Ver el reporte**: la comparación se muestra en pantalla y se puede descargar en PDF
4. **Exportar datos**: descargar los datos extraídos del catálogo en Excel o JSON
5. **Consultar proveedores**: ver los datos de contacto extraídos automáticamente de cada catálogo

---

## Estructura del proyecto

```
analista_catalogo_2/
  app.py                    punto de entrada y navegación principal
  core/
    pipeline.py             orquestador del proceso de extracción
    detector.py             clasificación de páginas (tablas vs curvas)
    extractor_curvas.py     extracción de gráficos técnicos vía Claude API
    extractor_tablas.py     extracción de tablas vía pdfplumber
    comparador.py           motor de comparación semántica
    indexador.py            escritura en Qdrant
    qdrant_client.py        cliente de base vectorial
    reporte_pdf.py          generación de reportes PDF
    exportador.py           exportación a Excel y JSON
    historial.py            persistencia del historial de comparaciones
    proveedores.py          extracción y gestión de datos de proveedores
    render.py               renderizado de páginas PDF a imagen
  schemas/                  modelos de datos con Pydantic
  prompts/                  prompts desacoplados por función
  data/                     almacenamiento local de historial y proveedores
  static/                   assets visuales
  tests/                    tests de módulos principales
  docker-compose.yml        definición de servicios
  Dockerfile                imagen de la aplicación
  requirements.txt          dependencias Python
```

---

## Notas

- La base vectorial de Qdrant persiste en un volumen de Docker. Los datos indexados se conservan entre reinicios.
- Los catálogos PDF no se incluyen en el repositorio. Cada usuario sube los suyos desde la interfaz.
- La API key nunca se sube al repositorio. Cada usuario usa la propia.
