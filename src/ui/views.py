import flet as ft
import pandas as pd
import os
import threading
import math
from src.utils.config import app_config
from src.ui.components import get_card, get_styled_button, get_file_picker_row
from src.logic.organizer import organizer_service
from src.logic.ocr import ocr_service
from src.logic.cleaner import cleaner_service
from src.logic.drive_service import drive_service
from src.utils.logger import app_logger
from src.ui.rectify_view import RectifyView


# --- FUNCIONES AUXILIARES ---
def show_error_snack(page, message):
    if page:
        page.snack_bar = ft.SnackBar(content=ft.Text(str(message)), bgcolor="red")
        page.snack_bar.open = True
        page.update()

def open_item_safe(path):
    """Abre un archivo o carpeta directamente."""
    try:
        if path and os.path.exists(path):
            os.startfile(path)
        else:
            print(f"Ruta no encontrada: {path}")
    except Exception as e:
        print(f"Error abriendo: {e}")

def show_file_action_dialog(page, path):
    """Muestra un diálogo preguntando si abrir el archivo o la carpeta."""
    if not path or not os.path.exists(path):
        # Intentamos abrir la carpeta base si el archivo específico no existe
        if path and os.path.exists(os.path.dirname(path)):
             open_item_safe(os.path.dirname(path))
             return
        
        show_error_snack(page, "El archivo o ruta ya no existe.")
        return

    # Si es un directorio, abrirlo directamente
    if os.path.isdir(path):
        open_item_safe(path)
        return

    # Si es un archivo, preguntar
    def open_file(e):
        open_item_safe(path)
        page.close(dlg)

    def open_folder(e):
        folder = os.path.dirname(path)
        open_item_safe(folder)
        page.close(dlg)

    dlg = ft.AlertDialog(
        title=ft.Text("Seleccionar Acción"),
        content=ft.Text(f"¿Qué deseas hacer con:\n'{os.path.basename(path)}'?"),
        actions=[
            ft.TextButton("Abrir Archivo", icon=ft.Icons.DESCRIPTION, on_click=open_file),
            ft.TextButton("Abrir Carpeta", icon=ft.Icons.FOLDER_OPEN, on_click=open_folder),
            ft.TextButton("Cancelar", on_click=lambda e: page.close(dlg), style=ft.ButtonStyle(color="red")),
        ],
        actions_alignment=ft.MainAxisAlignment.END,
    )
    page.open(dlg)
    page.update()

class BaseView(ft.Column):
    def __init__(self, page):
        super().__init__(expand=True, scroll=ft.ScrollMode.AUTO)
        self.page = page

# --- VISTA DE CONFIGURACIÓN ---
class ConfigView(BaseView):
    def __init__(self, page):
        super().__init__(page)
        self.excel_picker = ft.FilePicker(on_result=self.on_excel_picked)
        self.source_picker = ft.FilePicker(on_result=self.on_source_picked)
        self.dest_picker = ft.FilePicker(on_result=self.on_dest_picked)
        
        if page:
            page.overlay.extend([self.excel_picker, self.source_picker, self.dest_picker])

        # --- INPUTS DE RUTAS ---
        self.excel_input = ft.TextField(
            value=app_config.get("excel_path"), 
            expand=True, read_only=True, text_size=12, border_color="grey"
        )
        self.source_input = ft.TextField(
            value=app_config.get("source_dir"), 
            expand=True, read_only=True, text_size=12, border_color="grey"
        )
        self.dest_input = ft.TextField(
            value=app_config.get("dest_dir"), 
            expand=True, read_only=True, text_size=12, border_color="grey"
        )

        self.excel_field_row = get_file_picker_row(
            "Archivo Excel de Nómina", self.excel_input, 
            lambda _: self.excel_picker.pick_files(allowed_extensions=["xlsx"])
        )
        self.source_field_row = get_file_picker_row(
            "Carpeta de Origen (Archivos desordenados)", self.source_input, 
            lambda _: self.source_picker.get_directory_path()
        )
        self.dest_field_row = get_file_picker_row(
            "Carpeta de Destino (Organizados)", self.dest_input, 
            lambda _: self.dest_picker.get_directory_path()
        )

        # --- SECCIÓN GOOGLE DRIVE (LOGIN) ---
        from src.utils.config import BASE_DIR
        token_path = os.path.join(BASE_DIR, 'token.json')
        self.drive_status = ft.Text("No vinculado", color="red")
        if os.path.exists(token_path):
             self.drive_status.value = "Vinculado (Token encontrado)"
             self.drive_status.color = "green"

        self.btn_login_drive = ft.ElevatedButton(
            "Vincular cuenta Google Drive (@municoquimbo.cl)",
            icon=ft.Icons.CLOUD_UPLOAD,
            bgcolor="blue",
            color="white",
            on_click=self.login_drive
        )

        self.controls = [
            ft.Text("Configuración General", size=24, weight=ft.FontWeight.BOLD),
            
            get_card("Integración Google Drive", ft.Column([
                ft.Text("Vincula tu cuenta para habilitar la subida a la nube."),
                ft.Row([self.drive_status, self.btn_login_drive], alignment=ft.MainAxisAlignment.SPACE_BETWEEN)
            ])),

            get_card("Rutas Principales", ft.Column([
                self.excel_field_row,
                ft.Container(
                    content=ft.TextButton(
                        "🔧 Mapear columnas de nómina manualmente",
                        icon=ft.Icons.GRID_ON,
                        on_click=self.trigger_manual_mapping
                    ),
                    margin=ft.margin.only(top=-5, bottom=5)
                ),
                self.source_field_row,
                self.dest_field_row
            ])),

            get_card("Configuración de OCR (Dependencias)", ft.Column([
                ft.Text("Para que el OCR funcione, necesitas instalar estos programas:", size=12, italic=True),
                ft.Row([
                    ft.ElevatedButton("Descargar Tesseract", icon=ft.Icons.DOWNLOAD, url="https://github.com/UB-Mannheim/tesseract/wiki", style=ft.ButtonStyle(color="blue")),
                    ft.ElevatedButton("Descargar Poppler", icon=ft.Icons.DOWNLOAD, url="https://github.com/oschwartz10612/poppler-windows/releases/", style=ft.ButtonStyle(color="blue")),
                ], wrap=True),
                ft.Divider(),
                ft.TextField(label="Ruta Tesseract (.exe)", value=app_config.get("tesseract_cmd"), text_size=12, on_change=lambda e: app_config.set("tesseract_cmd", e.control.value)),
                ft.TextField(label="Ruta Carpeta Poppler (bin)", value=app_config.get("poppler_path"), text_size=12, hint_text="Ej: C:/Users/.../poppler-xx/Library/bin", on_change=lambda e: app_config.set("poppler_path", e.control.value)),
                ft.Slider(label="Umbral de Coincidencia ({value})", min=0.1, max=1.0, divisions=9, value=app_config.get("match_threshold"), on_change=lambda e: app_config.set("match_threshold", e.control.value))
            ]))
        ]

    def login_drive(self, e):
        self.drive_status.value = "Conectando..."
        self.drive_status.update()
        
        def process_login():
            success = drive_service.authenticate()
            if success:
                self.drive_status.value = "✅ Cuenta Vinculada Correctamente"
                self.drive_status.color = "green"
            else:
                self.drive_status.value = "❌ Error al vincular"
                self.drive_status.color = "red"
            self.drive_status.update()
        
        threading.Thread(target=process_login, daemon=True).start()

    def on_excel_picked(self, e):
        if e.files:
            path = e.files[0].path
            try:
                import pandas as pd
                df = pd.read_excel(path, nrows=5, engine='openpyxl')
                from src.utils.columns import detectar_columnas
                mapping = detectar_columnas(df.columns)
                
                # Verificar si se detectó automáticamente de forma completa
                if mapping['rut'] and mapping['nombres'] and (mapping['apellidos'] or (mapping['paterno'] and mapping['materno'])):
                    app_config.set("col_rut", mapping['rut'])
                    app_config.set("col_apellidos", mapping['apellidos'] or "")
                    app_config.set("col_paterno", mapping['paterno'] or "")
                    app_config.set("col_materno", mapping['materno'] or "")
                    app_config.set("col_nombres", mapping['nombres'])
                    
                    app_config.set("excel_path", path)
                    self.excel_input.value = path
                    self.excel_input.update()
                    
                    formato = "Estándar" if mapping['apellidos'] else "Dividido"
                    self.page.snack_bar = ft.SnackBar(
                        ft.Text(f"✅ Formato de nómina detectado automáticamente ({formato})."),
                        bgcolor=ft.Colors.GREEN_700
                    )
                    self.page.snack_bar.open = True
                    self.page.update()
                else:
                    # Mostrar diálogo de mapeo manual si la auto-detección falla
                    self.show_manual_mapping_dialog(path, df.columns)
            except Exception as ex:
                self.page.snack_bar = ft.SnackBar(
                    ft.Text(f"❌ Error al abrir el Excel: {ex}"),
                    bgcolor=ft.Colors.RED_700
                )
                self.page.snack_bar.open = True
                self.page.update()

    def trigger_manual_mapping(self, e):
        excel_path = app_config.get("excel_path")
        if not excel_path or not os.path.exists(excel_path):
            self.page.snack_bar = ft.SnackBar(
                ft.Text("❌ Primero selecciona un archivo Excel de nómina válido."),
                bgcolor=ft.Colors.RED_700
            )
            self.page.snack_bar.open = True
            self.page.update()
            return
            
        try:
            import pandas as pd
            df = pd.read_excel(excel_path, nrows=5, engine='openpyxl')
            self.show_manual_mapping_dialog(excel_path, df.columns)
        except Exception as ex:
            self.page.snack_bar = ft.SnackBar(
                ft.Text(f"❌ Error al abrir el Excel: {ex}"),
                bgcolor=ft.Colors.RED_700
            )
            self.page.snack_bar.open = True
            self.page.update()

    def show_manual_mapping_dialog(self, path, columns_list):
        options = [ft.dropdown.Option(str(col), str(col)) for col in columns_list]
        
        dd_rut = ft.Dropdown(label="Columna RUT", options=options, expand=True)
        dd_nombres = ft.Dropdown(label="Columna Nombres / Nombre Completo", options=options, expand=True)
        
        dd_tipo_apellido = ft.Dropdown(
            label="Estructura de Apellidos",
            options=[
                ft.dropdown.Option("juntos", "En una sola columna (ej: APELLIDOS)"),
                ft.dropdown.Option("separados", "Separados (ej: PATERNO y MATERNO)")
            ],
            value="juntos",
            on_change=lambda e: toggle_surname_fields(e.control.value)
        )
        
        dd_apellidos = ft.Dropdown(label="Columna Apellidos (Única)", options=options, expand=True)
        
        dd_paterno = ft.Dropdown(label="Columna Apellido Paterno", options=options, expand=True, visible=False)
        dd_materno = ft.Dropdown(label="Columna Apellido Materno", options=options, expand=True, visible=False)
        
        # Rellenar con la mejor suposición
        from src.utils.columns import detectar_columnas
        guessed = detectar_columnas(columns_list)
        if guessed['rut']: dd_rut.value = guessed['rut']
        if guessed['nombres']: dd_nombres.value = guessed['nombres']
        if guessed['paterno'] and guessed['materno']:
            dd_tipo_apellido.value = "separados"
            dd_paterno.value = guessed['paterno']
            dd_paterno.visible = True
            dd_materno.value = guessed['materno']
            dd_materno.visible = True
            dd_apellidos.visible = False
        elif guessed['apellidos']:
            dd_apellidos.value = guessed['apellidos']
            
        def toggle_surname_fields(val):
            if val == "juntos":
                dd_apellidos.visible = True
                dd_paterno.visible = False
                dd_materno.visible = False
            else:
                dd_apellidos.visible = False
                dd_paterno.visible = True
                dd_materno.visible = True
            dlg.content.update()
            
        def guardar_mapeo(e):
            if not dd_rut.value:
                dd_rut.error_text = "Obligatorio"
                dd_rut.update()
                return
            if not dd_nombres.value:
                dd_nombres.error_text = "Obligatorio"
                dd_nombres.update()
                return
                
            if dd_tipo_apellido.value == "juntos":
                if not dd_apellidos.value:
                    dd_apellidos.error_text = "Obligatorio"
                    dd_apellidos.update()
                    return
                app_config.set("col_rut", dd_rut.value)
                app_config.set("col_apellidos", dd_apellidos.value)
                app_config.set("col_paterno", "")
                app_config.set("col_materno", "")
                app_config.set("col_nombres", dd_nombres.value)
            else:
                if not dd_paterno.value:
                    dd_paterno.error_text = "Obligatorio"
                    dd_paterno.update()
                    return
                if not dd_materno.value:
                    dd_materno.error_text = "Obligatorio"
                    dd_materno.update()
                    return
                app_config.set("col_rut", dd_rut.value)
                app_config.set("col_apellidos", "")
                app_config.set("col_paterno", dd_paterno.value)
                app_config.set("col_materno", dd_materno.value)
                app_config.set("col_nombres", dd_nombres.value)
                
            app_config.set("excel_path", path)
            self.excel_input.value = path
            self.excel_input.update()
            
            self.page.close(dlg)
            
            self.page.snack_bar = ft.SnackBar(
                ft.Text("✅ Mapeo de columnas guardado correctamente."),
                bgcolor=ft.Colors.GREEN_700
            )
            self.page.snack_bar.open = True
            self.page.update()

        dlg = ft.AlertDialog(
            modal=True,
            title=ft.Row([
                ft.Icon(ft.Icons.GRID_ON, color="orange"),
                ft.Text("Mapeo de Columnas de Nómina", size=18, weight="bold")
            ], spacing=10),
            content=ft.Container(
                content=ft.Column([
                    ft.Text(
                        "Por favor, selecciona qué columna de tu Excel corresponde a cada campo:",
                        size=13
                    ),
                    ft.Divider(),
                    dd_rut,
                    dd_nombres,
                    dd_tipo_apellido,
                    dd_apellidos,
                    dd_paterno,
                    dd_materno,
                ], spacing=15, scroll=ft.ScrollMode.AUTO, tight=True),
                width=450,
                height=450
            ),
            actions=[
                ft.TextButton("Cancelar", on_click=lambda e: self.page.close(dlg), style=ft.ButtonStyle(color=ft.Colors.RED)),
                ft.ElevatedButton("Guardar Configuración", on_click=guardar_mapeo, bgcolor=ft.Colors.INDIGO_700, color=ft.Colors.WHITE)
            ],
            actions_alignment=ft.MainAxisAlignment.END
        )
        
        self.page.open(dlg)
        self.page.update()

    def on_source_picked(self, e):
        if e.path:
            app_config.set("source_dir", e.path)
            self.source_input.value = e.path
            self.source_input.update()

    def on_dest_picked(self, e):
        if e.path:
            app_config.set("dest_dir", e.path)
            self.dest_input.value = e.path
            self.dest_input.update()

# --- VISTA DE ORGANIZADOR ---
class OrganizerView(BaseView):
    def __init__(self, page):
        super().__init__(page)
        self.progress_bar = ft.ProgressBar(width=400, value=0, visible=False)
        self.log_view = ft.ListView(expand=True, spacing=2, padding=10, auto_scroll=True, height=200)
        self.log_container = ft.Container(
            content=self.log_view,
            bgcolor="surfaceVariant",
            border_radius=10,
            padding=10,
            height=300
        )
        
        self.retry_event = threading.Event()
        self.retry_response = False
        
        app_logger.add_listener(self.append_log)

        self.controls = [
            ft.Text("Organizador de Transparencia", size=24, weight=ft.FontWeight.BOLD),
            get_card("Ejecutar Proceso", ft.Column([
                ft.Text("1. Organización Local (Excel -> Carpetas)", weight="bold"),
                ft.Text("Organiza los archivos en tu computador según la nómina."),
                self.progress_bar,
                ft.Row([
                    get_styled_button("Iniciar Organización", ft.Icons.PLAY_ARROW, self.start_process),
                    get_styled_button("Detener", ft.Icons.STOP, self.stop_process, color="red"),
                ], alignment=ft.MainAxisAlignment.CENTER),
                
                ft.Divider(),
                
                ft.Text("2. Subida a la Nube (Google Drive)", weight="bold"),
                ft.Text("Sube la carpeta de 'Destino' completa a tu Drive.", size=12),
                ft.Row([
                    get_styled_button("Subir Resultados a Drive", ft.Icons.CLOUD_UPLOAD, self.start_drive_upload, color="indigo"),
                    ft.IconButton(ft.Icons.CANCEL, tooltip="Cancelar Subida", on_click=lambda _: drive_service.stop())
                ], alignment=ft.MainAxisAlignment.CENTER)
            ])),
            ft.Row([
                ft.Text("Registro de Actividad", size=18, weight=ft.FontWeight.BOLD),
                ft.Row([
                    ft.ElevatedButton(
                        "📊 Resumen Auditoría",
                        icon=ft.Icons.ANALYTICS,
                        on_click=self.show_audit_summary,
                        bgcolor=ft.Colors.BLUE_700,
                        color=ft.Colors.WHITE
                    ),
                    ft.ElevatedButton(
                        "🔄 Re-Auditar",
                        icon=ft.Icons.REFRESH,
                        on_click=self.start_re_audit,
                        bgcolor=ft.Colors.PURPLE_700,
                        color=ft.Colors.WHITE,
                        tooltip="Resetea estados y re-valida todos los archivos organizados"
                    )
                ], spacing=10)
            ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
            self.log_container
        ]
    
    def show_audit_summary(self, e):
        """Muestra diálogo con resumen de auditoría del Excel"""
        stats = organizer_service.generar_resumen_auditoria()
        
        if not stats:
            self.page.snack_bar = ft.SnackBar(ft.Text("No se pudo generar el resumen"))
            self.page.snack_bar.open = True
            self.page.update()
            return
        
        def close_dialog(e):
            self.page.close(dlg)
        
        # Calcular porcentajes
        total = stats["total"]
        pct_encontrados = (stats["encontrados"] / total * 100) if total > 0 else 0
        pct_no_encontrados = (stats["no_encontrados"] / total * 100) if total > 0 else 0
        
        # Crear tabla de distribución por letra
        tabla_letras_items = []
        archivos_por_letra = stats.get("archivos_por_letra", {})
        personas_por_letra = stats.get("personas_por_letra", {})
        archivos_no_listados = stats.get("archivos_no_listados", 0)
        
        # Ordenar letras alfabéticamente y solo mostrar las que tienen datos
        letras_con_datos = []
        for letra in sorted(archivos_por_letra.keys()):
            num_archivos = archivos_por_letra.get(letra, 0)
            num_personas = personas_por_letra.get(letra, 0)
            if num_archivos > 0 or num_personas > 0:
                letras_con_datos.append((letra, num_archivos, num_personas))
        
        # Crear filas de la tabla
        for letra, num_archivos, num_personas in letras_con_datos:
            # Color según si hay archivos sin asignar
            if num_archivos > num_personas:
                color_archivos = ft.Colors.ORANGE
                icon_archivos = ft.Icons.WARNING
            elif num_archivos < num_personas:
                color_archivos = ft.Colors.BLUE
                icon_archivos = ft.Icons.INFO
            else:
                color_archivos = ft.Colors.GREEN
                icon_archivos = ft.Icons.CHECK_CIRCLE
            
            tabla_letras_items.append(
                ft.Row([
                    ft.Container(
                        content=ft.Text(letra, weight="bold", size=14),
                        width=40
                    ),
                    ft.Container(
                        content=ft.Row([
                            ft.Icon(ft.Icons.PERSON, size=16, color=ft.Colors.BLUE),
                            ft.Text(f"{num_personas}", size=13)
                        ], spacing=5),
                        width=80
                    ),
                    ft.Container(
                        content=ft.Row([
                            ft.Icon(icon_archivos, size=16, color=color_archivos),
                            ft.Text(f"{num_archivos}", size=13, color=color_archivos)
                        ], spacing=5),
                        width=80
                    ),
                ], spacing=10)
            )
        
        # Contenedor de tabla con scroll
        tabla_container = ft.Container(
            content=ft.Column(
                [
                    # Header de la tabla
                    ft.Row([
                        ft.Container(ft.Text("Letra", weight="bold", size=12), width=40),
                        ft.Container(ft.Text("Personas", weight="bold", size=12), width=80),
                        ft.Container(ft.Text("Archivos", weight="bold", size=12), width=80),
                    ], spacing=10),
                    ft.Divider(height=1),
                ] + tabla_letras_items,
                scroll=ft.ScrollMode.AUTO,
                spacing=5
            ),
            height=250,
            bgcolor=ft.Colors.with_opacity(0.05, ft.Colors.WHITE),
            border_radius=5,
            padding=10
        )
        
        dlg = ft.AlertDialog(
            modal=True,
            title=ft.Row([
                ft.Icon(ft.Icons.ASSESSMENT, color=ft.Colors.BLUE, size=30),
                ft.Text("Resumen de Auditoría", weight="bold", size=22)
            ], spacing=10),
            content=ft.Container(
                content=ft.Column([
                    ft.Text(f"Total de Registros: {stats['total']}", size=16, weight="bold"),
                    ft.Divider(),
                    
                    ft.Row([
                        ft.Icon(ft.Icons.CHECK_CIRCLE, color=ft.Colors.GREEN, size=20),
                        ft.Text(f"Encontrados: {stats['encontrados']}", size=15),
                        ft.Text(f"({pct_encontrados:.1f}%)", size=13, color=ft.Colors.GREEN)
                    ], spacing=5),
                    
                    ft.Row([
                        ft.Icon(ft.Icons.CANCEL, color=ft.Colors.RED, size=20),
                        ft.Text(f"No Encontrados: {stats['no_encontrados']}", size=15),
                        ft.Text(f"({pct_no_encontrados:.1f}%)", size=13, color=ft.Colors.RED)
                    ], spacing=5),
                    
                    ft.Row([
                        ft.Icon(ft.Icons.HELP, color=ft.Colors.ORANGE, size=20),
                        ft.Text(f"Otros Estados: {stats['otros_estados']}", size=15),
                    ], spacing=5),
                    
                    ft.Divider(),
                    
                    ft.Row([
                        ft.Icon(ft.Icons.WARNING, color=ft.Colors.YELLOW, size=20),
                        ft.Text(f"Incidencias OCR: {stats['incidencias_ocr']}", size=15),
                    ], spacing=5),
                    
                    ft.Divider(),
                    
                    # Nueva sección: Distribución por carpetas A-Z
                    ft.Text("📁 Distribución por Carpetas (A-Z)", size=16, weight="bold"),
                    tabla_container if letras_con_datos else ft.Text("No hay datos de carpetas", italic=True, size=12),
                    
                    ft.Divider(),
                    
                    # Archivos NO LISTADOS
                    ft.Row([
                        ft.Icon(ft.Icons.FOLDER_OFF, color=ft.Colors.RED, size=20),
                        ft.Text(f"NO LISTADOS EN NOMINA: {archivos_no_listados}", size=15, weight="bold"),
                    ], spacing=5),
                    
                    # Archivos DUPLICADOS
                    ft.Row([
                        ft.Icon(ft.Icons.CONTENT_COPY, color=ft.Colors.ORANGE, size=20),
                        ft.Text(f"DUPLICADOS: {stats.get('archivos_duplicados', 0)}", size=15),
                    ], spacing=5),
                    
                    # Archivos DATOS SENSIBLES
                    ft.Row([
                        ft.Icon(ft.Icons.SHIELD, color=ft.Colors.PURPLE, size=20),
                        ft.Text(f"ALERTA DATOS SENSIBLES: {stats.get('archivos_datos_sensibles', 0)}", size=15),
                    ], spacing=5),
                    
                    # Archivos OCR FILTRADOS
                    ft.Row([
                        ft.Icon(ft.Icons.FILTER_ALT, color=ft.Colors.CYAN, size=20),
                        ft.Text(f"OCR Filtrados (NO_*): {stats.get('archivos_ocr_filtrados', 0)}", size=15),
                    ], spacing=5),
                    
                    ft.Text(
                        "Usa 'Re-Auditar' para validar y reorganizar archivos, o 'Limpiar Nombres' para archivos con OCR.",
                        size=11,
                        italic=True,
                        color=ft.Colors.with_opacity(0.7, ft.Colors.WHITE)
                    )
                ], tight=True, spacing=10, scroll=ft.ScrollMode.AUTO),
                padding=20,
                width=500,
                height=600
            ),
            actions=[
                ft.ElevatedButton(
                    "Cerrar",
                    icon=ft.Icons.CLOSE,
                    on_click=close_dialog,
                    bgcolor=ft.Colors.BLUE_700,
                    color=ft.Colors.WHITE
                )
            ],
            actions_alignment=ft.MainAxisAlignment.END,
        )
        
        self.page.open(dlg)
        self.page.update()

    def _buscar_archivo_en_destino(self, nombre_parcial):
        """Busca recursivamente un archivo en la carpeta destino."""
        dest_dir = app_config.get("dest_dir")
        if not dest_dir or not os.path.exists(dest_dir):
            return None
        
        # Limpiar el nombre de posibles prefijos del log
        nombre_limpio = nombre_parcial.strip()
        
        # Recorrer carpetas
        for root, dirs, files in os.walk(dest_dir):
            for file in files:
                if file == nombre_limpio or file in nombre_limpio:
                    return os.path.join(root, file)
        return dest_dir # Si no lo encuentra, devuelve la carpeta raíz

    def append_log(self, message):
        if not self.log_view.page: return
        
        # Lógica mejorada para extraer rutas del mensaje de log
        ruta_accion = app_config.get("dest_dir") # Default
        texto_display = message
        
        # Intentar extraer el nombre del archivo del mensaje
        # Formatos comunes: "Organizado: ARCHIVO.pdf", "⚠️ ARCHIVO.pdf -> ..."
        parts = message.split(": ")
        if len(parts) > 1:
            posible_archivo = parts[-1].split(" -> ")[0].strip() # Manejar caso con flecha
            if posible_archivo.lower().endswith(".pdf") or posible_archivo.lower().endswith(".xlsx"):
                # Buscar dónde quedó ese archivo realmente
                encontrado = self._buscar_archivo_en_destino(posible_archivo)
                if encontrado:
                    ruta_accion = encontrado

        log_item = ft.TextButton(
            text=texto_display, 
            style=ft.ButtonStyle(alignment=ft.alignment.center_left, color="onSurface"),
            on_click=lambda _: open_item_safe(os.path.dirname(ruta_accion)) if os.path.isfile(ruta_accion) else open_item_safe(ruta_accion)
        )
        self.log_view.controls.append(log_item)
        try: self.log_view.update()
        except: pass

    def update_progress(self, value):
        if not self.progress_bar.page: return
        self.progress_bar.value = value
        try: self.progress_bar.update()
        except: pass

    def show_permission_dialog(self, msg):
        def close_dlg(retry):
            self.retry_response = retry
            self.retry_event.set()
            self.page.close(dlg)

        dlg = ft.AlertDialog(
            modal=True,
            title=ft.Text("¡Archivo Excel Abierto!", color="red", weight="bold"),
            content=ft.Text(msg),
            actions=[
                ft.TextButton("Cancelar", on_click=lambda e: close_dlg(False), style=ft.ButtonStyle(color="red")),
                ft.ElevatedButton("Reintentar", on_click=lambda e: close_dlg(True), bgcolor="green", color="white"),
            ],
            actions_alignment=ft.MainAxisAlignment.END,
        )
        self.page.open(dlg)
        self.page.update()

    def handle_permission_error(self, msg):
        self.retry_event.clear()
        self.retry_response = False
        self.show_permission_dialog(msg)
        self.retry_event.wait()
        return self.retry_response

    def start_process(self, e):
        """Abre diálogo para seleccionar mes antes de iniciar la organización."""
        meses = [
            "ENERO", "FEBRERO", "MARZO", "ABRIL", "MAYO", "JUNIO",
            "JULIO", "AGOSTO", "SEPTIEMBRE", "OCTUBRE", "NOVIEMBRE", "DICIEMBRE"
        ]
        
        # Mes actual guardado en config como referencia por defecto
        mes_config = app_config.get("ocr_keyword") or "MAYO"
        # Tomar solo el primer mes si hay múltiples
        mes_default = mes_config.split(",")[0].strip().upper()
        if mes_default not in meses:
            mes_default = "MAYO"
        
        mes_dropdown = ft.Dropdown(
            label="Mes a ordenar",
            value=mes_default,
            options=[ft.dropdown.Option(m, m) for m in meses],
            width=220,
        )
        
        sin_filtro_check = ft.Checkbox(
            label="Sin filtro de mes (comportamiento anterior)",
            value=False
        )

        def confirmar_y_ejecutar(e):
            self.page.close(dlg_mes)
            mes_seleccionado = None if sin_filtro_check.value else mes_dropdown.value
            if mes_seleccionado:
                app_config.set("ocr_keyword", mes_seleccionado)
            self.progress_bar.visible = True
            self.progress_bar.value = 0
            self.progress_bar.color = None
            self.progress_bar.update()
            threading.Thread(
                target=lambda: self.run_logic(mes_seleccionado),
                daemon=True
            ).start()

        def cancelar(e):
            self.page.close(dlg_mes)

        dlg_mes = ft.AlertDialog(
            modal=True,
            title=ft.Row([
                ft.Icon(ft.Icons.CALENDAR_MONTH, color=ft.Colors.INDIGO_400, size=28),
                ft.Text("¿Qué mes se va a ordenar?", weight="bold", size=18)
            ], spacing=10),
            content=ft.Container(
                content=ft.Column([
                    ft.Text(
                        "Selecciona el mes al que pertenecen los documentos a organizar.",
                        size=13
                    ),
                    ft.Text(
                        "Si un archivo aparece como duplicado (mismo nombre, excede límite), "
                        "se hará un OCR rápido para verificar si contiene la palabra del mes.",
                        size=12,
                        italic=True,
                        color=ft.Colors.with_opacity(0.7, ft.Colors.WHITE)
                    ),
                    ft.Divider(),
                    mes_dropdown,
                    ft.Container(height=5),
                    sin_filtro_check,
                    ft.Text(
                        "• Contiene el mes → va a DUPLICADOS\n"
                        "• No contiene el mes → va a NO LISTADOS (es de otro período)",
                        size=11,
                        color=ft.Colors.TEAL_ACCENT_200
                    ),
                ], tight=True, spacing=8),
                padding=ft.padding.symmetric(horizontal=10, vertical=5),
                width=430,
            ),
            actions=[
                ft.TextButton(
                    "Cancelar",
                    on_click=cancelar,
                    style=ft.ButtonStyle(color=ft.Colors.RED)
                ),
                ft.ElevatedButton(
                    "Iniciar Organización",
                    icon=ft.Icons.PLAY_ARROW,
                    on_click=confirmar_y_ejecutar,
                    bgcolor=ft.Colors.INDIGO_700,
                    color=ft.Colors.WHITE
                ),
            ],
            actions_alignment=ft.MainAxisAlignment.END,
        )
        self.page.open(dlg_mes)
        self.page.update()

    def run_logic(self, mes_filtro=None):
        try:
            organizer_service.run(
                progress_callback=self.update_progress,
                error_callback=self.handle_permission_error,
                mes_filtro=mes_filtro
            )
            if self.progress_bar.page:
                self.progress_bar.value = 1
                self.progress_bar.update()
        except Exception as ex:
            app_logger.log(f"Error fatal en proceso: {ex}", "ERROR")


    def stop_process(self, e):
        """Detiene TODAS las funciones en ejecución"""
        organizer_service.stop()
        from src.logic.ocr import ocr_service
        from src.logic.cleaner import cleaner_service
        from src.logic.drive_service import drive_service
        
        ocr_service.stop()
        cleaner_service.stop()
        drive_service.stop()
        
        app_logger.log("🛑 Deteniendo todos los procesos en ejecución...")

    def start_re_audit(self, e):
        """Ejecuta re-auditoría de archivos ya organizados"""
        self.progress_bar.visible = True
        self.progress_bar.value = 0
        self.progress_bar.color = "purple"
        self.progress_bar.update()
        
        def run_re_audit():
            stats = organizer_service.re_auditar(progress_callback=self.update_progress)
            if self.progress_bar.page:
                self.progress_bar.value = 1
                self.progress_bar.update()
            
            # Mostrar resultados
            if stats:
                msg = f"✅ RE-AUDITORÍA COMPLETA:\n"
                msg += f"  Total: {stats['total']}\n"
                msg += f"  Validados: {stats['validados']}\n"
                msg += f"  Reorganizados: {stats['reorganizados']}\n"
                msg += f"  NO LISTADOS: {stats['no_listados']}"
                app_logger.log(msg)
        
        threading.Thread(target=run_re_audit, daemon=True).start()

    def start_drive_upload(self, e):
        dest_dir = app_config.get("dest_dir")
        if not dest_dir or not os.path.exists(dest_dir):
            show_error_snack(self.page, "❌ No hay carpeta de destino válida configurada.")
            return

        self.progress_bar.visible = True
        self.progress_bar.value = 0
        self.progress_bar.color = "indigo"
        self.progress_bar.update()

        def upload_task():
            drive_service.upload_recursive(
                local_path=dest_dir,
                progress_callback=self.update_progress
            )
            if self.progress_bar.page:
                self.progress_bar.color = None 
                self.progress_bar.update()

        threading.Thread(target=upload_task, daemon=True).start()

# --- VISTA DE HERRAMIENTAS (OCR MEJORADO) ---
class ToolsView(BaseView):
    def __init__(self, page):
        super().__init__(page)
        self.progress_bar = ft.ProgressBar(width=400, value=0, visible=False)
        
        self.ocr_mode = ft.Dropdown(
            label="Modo de Escaneo",
            options=[
                ft.dropdown.Option("keyword", "Filtrar por Palabras Clave (Meses/Otros)"),
                ft.dropdown.Option("sensitive", "Auditoría: Detectar Datos Sensibles (Fecha Nac < 2009)"),
            ],
            value="keyword",
            on_change=self.toggle_inputs
        )

        # --- SECCIÓN DE MESES (CHECKBOXES) ---
        self.meses = [
            "ENERO", "FEBRERO", "MARZO", "ABRIL", "MAYO", "JUNIO",
            "JULIO", "AGOSTO", "SEPTIEMBRE", "OCTUBRE", "NOVIEMBRE", "DICIEMBRE"
        ]
        self.checks_meses = []
        for mes in self.meses:
            # Marcamos Octubre por defecto según tu preferencia
            val = True if mes == "OCTUBRE" else False
            self.checks_meses.append(ft.Checkbox(label=mes, value=val))

        # Contenedor de checkboxes en grid
        self.grid_meses = ft.Column([
            ft.Text("Selecciona los meses a buscar:", weight="bold"),
            ft.ResponsiveRow(
                [ft.Column([chk], col={"sm": 6, "md": 4, "xl": 3}) for chk in self.checks_meses],
                run_spacing=10
            )
        ])

        # Input para palabras extra
        self.custom_input = ft.TextField(
            label="Otras palabras clave (separar por comas)", 
            hint_text="Ej: BONO, EXTRA, 2025",
            expand=True, 
            border_color="grey"
        )

        # Contenedor que agrupa todo lo de "Keyword Mode"
        self.keyword_container = ft.Column([
            self.grid_meses,
            ft.Divider(),
            self.custom_input,
            ft.Text("Nota: Se buscará CUALQUIERA de las palabras seleccionadas o escritas.", size=12, italic=True)
        ], visible=True)
        
        self.controls = [
            ft.Text("Herramientas Adicionales", size=24, weight=ft.FontWeight.BOLD),
            get_card("OCR Inteligente", ft.Column([
                self.ocr_mode,
                ft.Divider(),
                self.keyword_container,
                ft.Container(height=10),
                self.progress_bar,
                ft.Row([
                    get_styled_button("Ejecutar OCR", ft.Icons.SCANNER, self.start_ocr),
                    get_styled_button("Detener", ft.Icons.STOP, self.stop_ocr, color="red"),
                ])
            ])),
            get_card("Limpieza: Eliminar Sobrantes", ft.Column([
                ft.Text("Mueve archivos que NO coinciden con la lista de 'Encontrados' del Excel."),
                get_styled_button("Ejecutar Limpieza", ft.Icons.CLEANING_SERVICES, self.start_cleaner, color="orange")
            ])),
            get_card("🧹 Limpiar Nombres con OCR", ft.Column([
                ft.Text("Escanea archivos NO LISTADOS con OCR y sugiere nombres para renombrarlos.", weight="bold"),
                ft.Text("Extrae el nombre completo del documento y te permite renombrar archivos.", size=12, italic=True),
                get_styled_button("🔍 Analizar con OCR", ft.Icons.TEXT_FIELDS, self.start_clean_names, color="cyan")
            ])),
            get_card("🔧 Subsanar: Revisión Manual", ft.Column([
                ft.Text("Revisa y asigna manualmente archivos NO LISTADOS con umbral personalizado."),
                get_styled_button("Abrir Herramienta de Subsanación", ft.Icons.ASSIGNMENT_IND, self.open_rectify, color="teal")
            ])),
            get_card("⚡ Subsanar Automático (80%)", ft.Column([
                ft.Text("Limpia agresivamente nombres y asigna automáticamente con umbral del 80%."),
                ft.Text("Remueve: .pdf duplicados, meses, años, guiones, etc.", size=12, italic=True),
                get_styled_button("Ejecutar Subsanación Automática", ft.Icons.AUTO_FIX_HIGH, self.start_auto_rectify, color="purple")
            ]))
        ]
    
    def start_auto_rectify(self, e):
        """Ejecuta subsanación automática"""
        self.progress_bar.visible = True
        self.progress_bar.value = 0
        self.progress_bar.update()
        
        def run_auto():
            stats = organizer_service.subsanar_automatico(progress_callback=self.update_progress)
            if stats:
                msg = f"✅ Procesados: {stats['procesados']} | Asignados: {stats['asignados']} | Sin match: {stats['sin_match']}"
                app_logger.log(msg)
            if self.progress_bar.page:
                self.progress_bar.value = 1
                self.progress_bar.update()
        
        threading.Thread(target=run_auto, daemon=True).start()
    
    def start_clean_names(self, e):
        """Ejecuta análisis OCR de archivos NO LISTADOS"""
        self.progress_bar.visible = True
        self.progress_bar.value = 0
        self.progress_bar.color = "cyan"
        self.progress_bar.update()
        
        def run_clean():
            # Ejecutar análisis con OCR
            sugerencias = organizer_service.limpiar_nombres_con_ocr(progress_callback=self.update_progress)
            
            if self.progress_bar.page:
                self.progress_bar.visible = False
                self.progress_bar.update()
            
            # Mostrar diálogo con resultados SOLO si la página aún existe
            if sugerencias and self.page:
                # Usar page.run_task para ejecutar en el hilo principal
                try:
                    self.page.run_task(lambda: self.show_clean_names_dialog(sugerencias))
                except Exception as e:
                    app_logger.log(f"⚠️ No se pudo mostrar diálogo (página cerrada). Sugerencias: {len(sugerencias)}")
            else:
                app_logger.log("ℹ️ No se generaron sugerencias de renombrado")
        
        threading.Thread(target=run_clean, daemon=True).start()
    
    def show_clean_names_dialog(self, sugerencias):
        """Muestra diálogo con sugerencias de renombrado"""
        def close_dialog(e=None):
            self.page.close(dlg)
        
        def apply_rename(sugerencia_dict, button):
            """Aplica un renombrado individual"""
            exito, mensaje = organizer_service.aplicar_renombrado(sugerencia_dict)
            if exito:
                button.text = "✅ Aplicado"
                button.disabled = True
                button.bgcolor = ft.Colors.GREEN
            else:
                button.text = "❌ Error"
                button.bgcolor = ft.Colors.RED
            button.update()
        
        def apply_all(e):
            """Aplica todos los renombrados"""
            for sugerencia in sugerencias:
                organizer_service.aplicar_renombrado(sugerencia)
            close_dialog()
            app_logger.log(f"✅ Se renombraron {len(sugerencias)} archivos")
        
        # Crear lista de sugerencias
        suggestions_list = []
        for sugerencia in sugerencias[:50]:  # Limitar a 50 para no saturar la UI
            nombre_actual = sugerencia['nombre_actual']
            nombre_sugerido = sugerencia['nombre_sugerido']
            confianza = sugerencia['confianza']
            similitud_original = sugerencia.get('similitud_original', 0)
            
            # Color según confianza
            if confianza >= 80:
                color_confianza = ft.Colors.GREEN
            elif confianza >= 60:
                color_confianza = ft.Colors.ORANGE
            else:
                color_confianza = ft.Colors.RED
            
            # Color según similitud con original
            if similitud_original >= 50:
                color_similitud = ft.Colors.GREEN
            elif similitud_original >= 25:
                color_similitud = ft.Colors.ORANGE
            else:
                color_similitud = ft.Colors.RED
            
            apply_btn = ft.ElevatedButton(
                "Aplicar",
                icon=ft.Icons.CHECK,
                bgcolor=ft.Colors.BLUE_700,
                color=ft.Colors.WHITE,
                on_click=lambda e, s=sugerencia, btn=None: apply_rename(s, btn or e.control)
            )
            
            suggestions_list.append(
                ft.Container(
                    content=ft.Column([
                        ft.Row([
                            ft.Icon(ft.Icons.ARROW_FORWARD, size=16),
                            ft.Column([
                                ft.Text(f"Actual: {nombre_actual}", size=12, color=ft.Colors.GREY),
                                ft.Text(f"Sugerido: {nombre_sugerido}", size=13, weight="bold"),
                            ], spacing=2, expand=True),
                            ft.Column([
                                ft.Container(
                                    content=ft.Text(f"OCR: {confianza}%", size=11, weight="bold"),
                                    bgcolor=color_confianza,
                                    padding=4,
                                    border_radius=3
                                ),
                                ft.Container(
                                    content=ft.Text(f"Sim: {similitud_original}%", size=11, weight="bold"),
                                    bgcolor=color_similitud,
                                    padding=4,
                                    border_radius=3
                                ) if similitud_original > 0 else ft.Container()
                            ], spacing=3),
                            apply_btn
                        ], spacing=10),
                    ], spacing=5),
                    padding=10,
                    border=ft.border.all(1, ft.Colors.GREY),
                    border_radius=5,
                    margin=ft.margin.only(bottom=5)
                )
            )
        
        if len(sugerencias) > 50:
            suggestions_list.append(
                ft.Text(f"... y {len(sugerencias) - 50} más", italic=True, color=ft.Colors.GREY)
            )
        
        dlg = ft.AlertDialog(
            modal=True,
            title=ft.Row([
                ft.Icon(ft.Icons.AUTO_FIX_HIGH, color=ft.Colors.CYAN, size=30),
                ft.Text("Sugerencias de Renombrado", weight="bold", size=22)
            ], spacing=10),
            content=ft.Container(
                content=ft.Column([
                    ft.Text(f"Se encontraron {len(sugerencias)} archivos con nombres sugeridos:", size=14, weight="bold"),
                    ft.Divider(),
                    ft.Container(
                        content=ft.Column(suggestions_list, scroll=ft.ScrollMode.AUTO, spacing=5),
                        height=400,
                        width=600
                    )
                ], spacing=10),
                padding=10
            ),
            actions=[
                ft.TextButton("Cancelar", on_click=close_dialog),
                ft.ElevatedButton(
                    f"Aplicar Todos ({len(sugerencias)})",
                    icon=ft.Icons.DONE_ALL,
                    on_click=apply_all,
                    bgcolor=ft.Colors.GREEN_700,
                    color=ft.Colors.WHITE
                )
            ],
            actions_alignment=ft.MainAxisAlignment.END,
        )
        
        self.page.open(dlg)
        self.page.update()
    
    def open_rectify(self, e):
        """Abre la herramienta de subsanación en un diálogo modal."""
        try:
            from src.ui.rectify_view import RectifyView
            
            # Instanciar vista con la página actual
            rectify_view = RectifyView(self.page)
            
            # Crear diálogo ancho
            dlg = ft.AlertDialog(
                content=ft.Container(
                    content=rectify_view,
                    width=1200,
                    height=800,
                    padding=10
                ),
                modal=True,
                title=ft.Row([
                    ft.Text("Herramienta de Subsanación", size=20, weight="bold"),
                    ft.IconButton(ft.Icons.CLOSE, on_click=lambda e: self.page.close(dlg))
                ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN)
            )
            
            self.page.open(dlg)
            self.page.update()
            
            # Cargar datos iniciales
            rectify_view.cargar_archivos()
            
        except Exception as ex:
            print(f"Error abriendo herramienta: {ex}")
            traceback.print_exc()
            if self.page:
                self.page.snack_bar = ft.SnackBar(ft.Text(f"Error: {ex}"), bgcolor="red")
                self.page.snack_bar.open = True
                self.page.update()


    def toggle_inputs(self, e):
        is_keyword_mode = self.ocr_mode.value == "keyword"
        self.keyword_container.visible = is_keyword_mode
        self.keyword_container.update()

    def update_progress(self, value):
        if not self.progress_bar.page: return
        self.progress_bar.value = value
        try: self.progress_bar.update()
        except: pass

    def start_ocr(self, e):
        mode = self.ocr_mode.value
        final_keywords = []

        if mode == "keyword":
            # 1. Recoger meses seleccionados
            for chk in self.checks_meses:
                if chk.value:
                    final_keywords.append(chk.label)
            
            # 2. Recoger texto custom
            custom_text = self.custom_input.value.strip()
            if custom_text:
                # Separar por comas y limpiar espacios
                extras = [x.strip().upper() for x in custom_text.split(",") if x.strip()]
                final_keywords.extend(extras)
            
            # Si no hay nada, forzar OCTUBRE por defecto
            if not final_keywords:
                final_keywords = ["OCTUBRE"]
                self.checks_meses[9].value = True # Octubre es index 9
                self.checks_meses[9].update()

            # Unir todo en un string separado por comas para pasarlo al servicio
            keyword_string = ",".join(final_keywords)
            app_config.set("ocr_keyword", keyword_string)
        else:
            keyword_string = ""

        self.progress_bar.visible = True
        self.progress_bar.update()
        
        # Configurar callback para errores de Poppler
        ocr_service.poppler_error_callback = self.show_poppler_dialog
        ocr_service.poppler_error_shown = False  # Reset flag
        
        threading.Thread(
            target=lambda: ocr_service.run(
                self.update_progress, 
                mode=mode, 
                custom_keyword=keyword_string
            ), 
            daemon=True
        ).start()
    
    def show_poppler_dialog(self):
        """Muestra diálogo con instrucciones de instalación de Poppler"""
        def close_dialog(e):
            self.page.close(dlg)
        
        dlg = ft.AlertDialog(
            modal=True,
            title=ft.Row([
                ft.Icon(ft.Icons.ERROR, color="red", size=30),
                ft.Text("Error: Poppler no instalado", color="red", weight="bold", size=20)
            ]),
            content=ft.Column([
                ft.Text(
                    "Para que el OCR funcione, necesitas instalar Poppler:",
                    size=14,
                    weight="bold"
                ),
                ft.Divider(),
                ft.Text("1. Descargar Poppler para Windows:", weight="bold", size=13),
                ft.Row([
                    ft.Icon(ft.Icons.DOWNLOAD, size=16),
                    ft.Text("Ve a: ", size=12),
                ]),
                ft.TextField(
                    value="https://github.com/oschwartz10612/poppler-windows/releases/",
                    read_only=True,
                    text_size=11,
                    border_color="blue"
                ),
                ft.Text("• Descarga la última versión (ej: poppler-24.xx.x.zip)", size=12),
                
                ft.Divider(),
                ft.Text("2. Extraer Archivos:", weight="bold", size=13),
                ft.Text("• Extrae el ZIP a C:\\poppler\\ (o cualquier carpeta)", size=12),
                ft.Text("• Dentro debería haber una carpeta Library\\bin con archivos .exe", size=12),
                
                ft.Divider(),
                ft.Text("3. Configurar en la App:", weight="bold", size=13),
                ft.Text("• Ve a 'Configuración' en tu app", size=12),
                ft.Text("• En 'Ruta Carpeta Poppler (bin)' ingresa: C:\\poppler\\Library\\bin", size=12),
                ft.Text("• Guarda", size=12),
                
                ft.Divider(),
                ft.Text("4. Verificar:", weight="bold", size=13),
                ft.Text("• Ejecuta OCR nuevamente. Debería funcionar.", size=12, color="green"),
            ], tight=True, scroll=ft.ScrollMode.AUTO, height=400),
            actions=[
                ft.ElevatedButton(
                    "Entendido",
                    icon=ft.Icons.CHECK_CIRCLE,
                    on_click=close_dialog,
                    bgcolor=ft.Colors.GREEN_700,
                    color=ft.Colors.WHITE
                )
            ],
            actions_alignment=ft.MainAxisAlignment.END,
        )
        
        self.page.open(dlg)
        self.page.update()

    def stop_ocr(self, e):
        """Detiene TODAS las funciones en ejecución"""
        from src.logic.cleaner import cleaner_service
        from src.logic.drive_service import drive_service
        
        organizer_service.stop()
        ocr_service.stop()
        cleaner_service.stop()
        drive_service.stop()
        
        app_logger.log("🛑 Deteniendo todos los procesos en ejecución...")

    def start_cleaner(self, e):
        threading.Thread(target=cleaner_service.run, daemon=True).start()

# --- VISUALIZADOR ---
class VisualizerView(BaseView):
    def __init__(self, page):
        super().__init__(page)
        
        self.df = pd.DataFrame()
        self.current_page = 1
        self.rows_per_page = 50
        self.total_pages = 1

        self.tree_view_dest = ft.Column(scroll=ft.ScrollMode.AUTO, expand=True)
        self.tree_view_source = ft.Column(scroll=ft.ScrollMode.AUTO, expand=True)
        
        self.data_table = ft.DataTable(
            columns=[ft.DataColumn(ft.Text("Cargando datos..."))],
            rows=[],
            border=ft.border.all(1, "grey"),
            vertical_lines=ft.border.all(1, "grey"),
            horizontal_lines=ft.border.all(1, "grey"),
        )
        
        self.txt_page_info = ft.Text("Página 0 de 0")
        self.btn_prev = ft.IconButton(ft.Icons.ARROW_BACK, on_click=self.prev_page, disabled=True)
        self.btn_next = ft.IconButton(ft.Icons.ARROW_FORWARD, on_click=self.next_page, disabled=True)

        pagination_controls = ft.Row(
            [self.btn_prev, self.txt_page_info, self.btn_next],
            alignment=ft.MainAxisAlignment.CENTER
        )

        self.excel_container = ft.Column(
            [
                pagination_controls, 
                ft.Column([self.data_table], scroll=ft.ScrollMode.AUTO, expand=True)
            ], 
            expand=True
        )

        dest_container = ft.Column([
            ft.Row([
                ft.Text("Archivos Organizados"),
                ft.IconButton(ft.Icons.OPEN_IN_NEW, tooltip="Abrir Carpeta Raíz", 
                              on_click=lambda _: open_item_safe(app_config.get("dest_dir")))
            ]),
            ft.Divider(),
            self.tree_view_dest
        ], expand=True)

        source_container = ft.Column([
            ft.Row([
                ft.Text("Fuente de Datos (Origen)"),
                ft.IconButton(ft.Icons.OPEN_IN_NEW, tooltip="Abrir Carpeta Raíz", 
                              on_click=lambda _: open_item_safe(app_config.get("source_dir")))
            ]),
            ft.Divider(),
            self.tree_view_source
        ], expand=True)

        excel_tab_container = ft.Column([
            ft.Row([
                ft.Text("Datos de Nómina (Vista Completa)"),
                ft.IconButton(ft.Icons.OPEN_IN_NEW, tooltip="Abrir Excel", 
                              on_click=lambda _: open_item_safe(app_config.get("excel_path")))
            ]),
            ft.Divider(),
            self.excel_container
        ], expand=True)

        self.tabs = ft.Tabs(
            selected_index=0,
            animation_duration=300,
            tabs=[
                ft.Tab(text="Organizados", icon=ft.Icons.CHECK_CIRCLE, content=ft.Container(content=dest_container, padding=10)),
                ft.Tab(text="Origen", icon=ft.Icons.FOLDER_OPEN, content=ft.Container(content=source_container, padding=10)),
                ft.Tab(text="Excel", icon=ft.Icons.TABLE_CHART, content=ft.Container(content=excel_tab_container, padding=10)),
            ],
            expand=True,
            on_change=self.on_tab_change
        )

        self.controls = [
            ft.Text("Visualizador de Datos", size=24, weight=ft.FontWeight.BOLD),
            ft.ElevatedButton("Recargar Todo", icon=ft.Icons.REFRESH, on_click=self.refresh_all),
            ft.Divider(),
            ft.Container(content=self.tabs, expand=True, height=500)
        ]

    def on_tab_change(self, e):
        pass

    def refresh_all(self, e):
        try:
            self.refresh_tree(self.tree_view_dest, app_config.get("dest_dir"))
            self.refresh_tree(self.tree_view_source, app_config.get("source_dir"))
            self.load_excel()
        except Exception as ex:
            print(f"Error refreshing: {ex}")
            # No mostrar snackbar si es error de control no añadido
            if "Control must be added to the page" not in str(ex):
                show_error_snack(self.page, f"Error al actualizar vista: {ex}")

    def refresh_tree(self, tree_control, directory):
        # Corrección CRÍTICA: Verificar que el control tiene página antes de actualizar
        if not tree_control or not tree_control.page: return
        
        tree_control.controls.clear()
        
        if not directory or not os.path.exists(directory):
            tree_control.controls.append(ft.Text(f"Directorio no configurado o no existe: {directory}", color="red"))
            try: tree_control.update()
            except: pass
            return

        try:
            items = sorted(os.listdir(directory))
            for item in items:
                path = os.path.join(directory, item)
                if os.path.isdir(path):
                    tile = ft.ExpansionTile(
                        title=ft.Text(item, weight=ft.FontWeight.BOLD),
                        leading=ft.Icon(ft.Icons.FOLDER),
                        controls=[]
                    )
                    try:
                        subitems = sorted(os.listdir(path))
                        for subitem in subitems:
                            subpath = os.path.join(path, subitem)
                            if os.path.isfile(subpath):
                                tile.controls.append(
                                    ft.ListTile(
                                        title=ft.Text(subitem, size=12),
                                        leading=ft.Icon(ft.Icons.INSERT_DRIVE_FILE, size=14),
                                        on_click=lambda _, p=subpath: show_file_action_dialog(self.page, p)
                                    )
                                )
                    except: pass
                    tree_control.controls.append(tile)
                elif os.path.isfile(path):
                     tree_control.controls.append(
                        ft.ListTile(
                            title=ft.Text(item, weight=ft.FontWeight.BOLD),
                            leading=ft.Icon(ft.Icons.INSERT_DRIVE_FILE),
                            on_click=lambda _, p=path: show_file_action_dialog(self.page, p)
                        )
                    )
        except Exception as ex:
             tree_control.controls.append(ft.Text(f"Error leyendo directorio: {ex}"))

        try: tree_control.update()
        except: pass

    def load_excel(self):
        excel_path = app_config.get("excel_path")
        
        # Corrección CRÍTICA: Verificar si la tabla está adjunta a la página
        if not self.data_table.page:
            return

        if not excel_path or not os.path.exists(excel_path):
            self.data_table.columns = [ft.DataColumn(ft.Text("Error"))]
            self.data_table.rows = [ft.DataRow(cells=[ft.DataCell(ft.Text("Archivo Excel no encontrado"))])]
            try: self.data_table.update()
            except: pass
            return

        try:
            self.df = pd.read_excel(excel_path, engine='openpyxl').fillna("")
            total_rows = len(self.df)
            self.rows_per_page = 50 
            self.total_pages = math.ceil(total_rows / self.rows_per_page)
            self.current_page = 1
            self.render_table_page()
            
        except Exception as e:
            self.data_table.columns = [ft.DataColumn(ft.Text("Error"))]
            self.data_table.rows = [ft.DataRow(cells=[ft.DataCell(ft.Text(f"Error leyendo Excel: {e}"))])]
            try: self.data_table.update()
            except: pass

    def render_table_page(self):
        # Corrección CRÍTICA: Verificar si la tabla está adjunta a la página
        if not self.data_table.page:
            return

        start_idx = (self.current_page - 1) * self.rows_per_page
        end_idx = start_idx + self.rows_per_page
        df_page = self.df.iloc[start_idx:end_idx]
        
        self.data_table.columns = [ft.DataColumn(ft.Text(str(col), weight="bold")) for col in self.df.columns]
        
        self.data_table.rows = []
        for _, row in df_page.iterrows():
            cells = [ft.DataCell(ft.Text(str(val), size=12)) for val in row]
            self.data_table.rows.append(ft.DataRow(cells=cells))
            
        self.txt_page_info.value = f"Página {self.current_page} de {self.total_pages} (Total: {len(self.df)})"
        self.btn_prev.disabled = (self.current_page <= 1)
        self.btn_next.disabled = (self.current_page >= self.total_pages)

        try:
            self.data_table.update()
            self.txt_page_info.update()
            self.btn_prev.update()
            self.btn_next.update()
        except: pass

    def prev_page(self, e):
        if self.current_page > 1:
            self.current_page -= 1
            self.render_table_page()

    def next_page(self, e):
        if self.current_page < self.total_pages:
            self.current_page += 1
            self.render_table_page()