# Gestor de Transparencia & Nómina

Aplicación de escritorio desarrollada en **Python** utilizando el framework **Flet** para la interfaz gráfica. Diseñada para automatizar y optimizar el procesamiento de nóminas y la validación de reportes de cumplimiento normativo y transparencia.

## Características Principales

*   **Procesamiento OCR Avanzado:** Extracción automatizada de texto desde decretos y documentos escaneados utilizando `Tesseract` y `OpenCV` para mejorar el preprocesamiento de imágenes.
*   **Cruce Inteligente de Datos:** Validación y cruce de bases de datos de personal (nóminas) utilizando `Pandas`, permitiendo filtrar rangos de días específicos y detectar reportes faltantes para auditoría.
*   **Integración en la Nube:** Conexión directa con la API de **Google Drive** para la carga, sincronización y respaldo automatizado de los reportes generados.
*   **Interfaz Moderna:** UI limpia y responsiva construida como una Single Page Application (SPA) de escritorio usando Flet.

## Stack Tecnológico

*   **Lenguaje:** Python 3.x
*   **Frontend / UI:** Flet
*   **Visión Computacional & OCR:** OpenCV (`cv2`), PyTesseract, pdf2image
*   **Manejo de Datos:** Pandas, Numpy, Openpyxl
*   **Integraciones:** Google API Client (Drive/Auth)

## Estructura del Proyecto

El código fuente está organizado utilizando una arquitectura limpia:
*   `/src/ui/`: Componentes visuales, vistas principales y layout de la aplicación (Flet).
*   `/src/logic/`: Lógica de negocio, servicios de conexión a Google Drive, motor OCR y limpiadores de datos.
*   `/src/utils/`: Configuraciones (`config.json`), manejo de logs y normalización de columnas.
