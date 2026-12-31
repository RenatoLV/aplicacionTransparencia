# Gestor de Transparencia

Aplicación de escritorio que ordena los documentos de transparencia de una nómina, los revisa con OCR y los sube a Google Drive. Hecha en Python con Flet.

## Qué hace

- **Organizar:** busca a cada persona de la nómina en Excel, le asigna su archivo y lo mueve a su carpeta. Marca en el Excel lo encontrado y lo que falta.
- **Revisar con OCR:** lee los PDF escaneados para separar los que no corresponden al mes elegido y avisar si aparecen datos personales.
- **Subsanar:** propone coincidencias para los archivos sin dueño. Se pueden asignar a mano o automáticamente desde un 80 % de similitud.
- **Auditar:** resume los registros encontrados, pendientes y con alertas.
- **Subir:** copia la carpeta de resultados a Google Drive.

## Requisitos

- Windows y Python 3
- [Tesseract](https://github.com/UB-Mannheim/tesseract/wiki) con el idioma español
- [Poppler](https://github.com/oschwartz10612/poppler-windows/releases)

## Ejecutar

```powershell
git clone https://github.com/RenatoLV/aplicacionTransparencia.git
cd aplicacionTransparencia
.\run.ps1
```

`run.ps1` crea el entorno virtual, instala las dependencias y abre la aplicación. Las rutas de la nómina, las carpetas, Tesseract y Poppler se eligen en **Configuración**.

Para subir a Google Drive, guarda en la raíz un `credentials.json` de tipo *App de escritorio*, creado en [Google Cloud Console](https://console.cloud.google.com/) con la API de Drive habilitada. Ese archivo, `token.json` y `config.json` están excluidos de Git.

## Estructura

| Carpeta | Contenido |
|---|---|
| `src/ui` | Pantallas: Organizar, Herramientas, Visualizador y Configuración |
| `src/logic` | Cruce con la nómina, OCR, limpieza y Google Drive |
| `src/utils` | Configuración, registro y nombres de columnas |

`launcher_cliente.py` abre la aplicación cuando corre en otro equipo de la red. La dirección se cambia en la variable `URL`.
