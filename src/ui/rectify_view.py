import flet as ft
import os
from pathlib import Path
from src.logic.organizer import organizer_service
from src.utils.config import app_config
from src.utils.logger import app_logger

class RectifyView(ft.Column):
    def __init__(self, page: ft.Page):
        super().__init__(expand=True, spacing=20)
        self.page = page
        self.archivos_no_listados = []
        self.archivo_seleccionado = None
        self.coincidencias_actuales = []
        
        # UI Components
        self.threshold_slider = ft.Slider(
            min=0.0,
            max=1.0,
            value=0.5,
            divisions=20,
            label="{value}",
            on_change=self.on_threshold_change
        )
        
        self.archivos_lista = ft.ListView(
            expand=True,
            spacing=5,
            padding=10,
        )
        
        self.coincidencias_lista = ft.ListView(
            expand=True,
            spacing=5,
            padding=10,
        )
        
        self.info_text = ft.Text("Selecciona un archivo para ver coincidencias", size=14, italic=True)
        
        # Build UI
        self.controls = [
            ft.Text("🔧 Subsanar Archivos No Listados", size=28, weight="bold"),
            ft.Text(
                "Revisa manualmente archivos que no coincidieron automáticamente y asígnalos a empleados.",
                size=14,
                color=ft.Colors.with_opacity(0.7, ft.Colors.WHITE)
            ),
            ft.Divider(height=1, color=ft.Colors.with_opacity(0.2, ft.Colors.WHITE)),
            
            ft.Row([
                ft.Text("Umbral de Coincidencia:", size=16, weight="w500"),
                ft.Container(
                    content=self.threshold_slider,
                    expand=True,
                    padding=ft.padding.only(left=10, right=10)
                ),
                ft.Text(f"{self.threshold_slider.value:.0%}", size=16, weight="bold"),
            ]),
            
            ft.Row(
                controls=[
                    # Columna Izquierda: Archivos No Listados
                    ft.Container(
                        content=ft.Column([
                            ft.Text("📂 Archivos No Listados", size=18, weight="bold"),
                            ft.Container(
                                content=self.archivos_lista,
                                border=ft.border.all(1, ft.Colors.with_opacity(0.2, ft.Colors.WHITE)),
                                border_radius=8,
                                padding=5,
                                expand=True
                            ),
                            ft.ElevatedButton(
                                "🔄 Actualizar Lista",
                                icon=ft.Icons.REFRESH,
                                on_click=self.cargar_archivos,
                                expand=True
                            )
                        ], spacing=10),
                        expand=1,
                        padding=10
                    ),
                    
                    # Columna Derecha: Coincidencias
                    ft.Container(
                        content=ft.Column([
                            ft.Row([
                                ft.Text("🎯 Posibles Coincidencias", size=18, weight="bold"),
                            ]),
                            self.info_text,
                            ft.Container(
                                content=self.coincidencias_lista,
                                border=ft.border.all(1, ft.Colors.with_opacity(0.2, ft.Colors.WHITE)),
                                border_radius=8,
                                padding=5,
                                expand=True
                            ),
                        ], spacing=10),
                        expand=1,
                        padding=10
                    )
                ],
                expand=True,
                spacing=10
            )
        ]
    
    def cargar_archivos(self, e=None):
        """Carga la lista de archivos desde la carpeta NO LISTADOS"""
        dest_dir = app_config.get("dest_dir")
        if not dest_dir:
            self.page.snack_bar = ft.SnackBar(ft.Text("Configura primero el directorio de destino"))
            self.page.snack_bar.open = True
            self.page.update()
            return
        
        ruta_no_listados = os.path.join(dest_dir, "NO LISTADOS EN NOMINA")
        
        if not os.path.exists(ruta_no_listados):
            self.page.snack_bar = ft.SnackBar(ft.Text("La carpeta NO LISTADOS no existe aún"))
            self.page.snack_bar.open = True
            self.page.update()
            return
        
        # Escanear archivos
        self.archivos_no_listados = []
        try:
            for archivo in os.listdir(ruta_no_listados):
                ruta_completa = os.path.join(ruta_no_listados, archivo)
                if os.path.isfile(ruta_completa):
                    self.archivos_no_listados.append(ruta_completa)
        except Exception as ex:
            app_logger.log(f"Error escaneando NO LISTADOS: {ex}", "ERROR")
        
        # Actualizar UI
        self.archivos_lista.controls.clear()
        if not self.archivos_no_listados:
            self.archivos_lista.controls.append(
                ft.Text("No hay archivos en NO LISTADOS", italic=True)
            )
        else:
            for ruta in self.archivos_no_listados:
                nombre = os.path.basename(ruta)
                btn = ft.TextButton(
                    content=ft.Row([
                        ft.Icon(ft.Icons.DESCRIPTION, size=16),
                        ft.Text(nombre, size=12),
                    ], spacing=5),
                    on_click=lambda e, r=ruta: self.seleccionar_archivo(r),
                    style=ft.ButtonStyle(
                        padding=8,
                    )
                )
                self.archivos_lista.controls.append(btn)
        
        self.page.update()
    
    def seleccionar_archivo(self, ruta):
        """Selecciona un archivo y busca coincidencias"""
        self.archivo_seleccionado = ruta
        nombre = os.path.basename(ruta)
        self.info_text.value = f"📄 Archivo: {nombre}"
        self.buscar_coincidencias()
    
    def on_threshold_change(self, e):
        """Cuando cambia el slider, actualiza el texto y re-busca"""
        # Actualizar texto del umbral
        for control in self.controls:
            if isinstance(control, ft.Row) and len(control.controls) > 2:
                ultimo = control.controls[-1]
                if isinstance(ultimo, ft.Text) and "%" in ultimo.value:
                    ultimo.value = f"{self.threshold_slider.value:.0%}"
        
        # Re-buscar si hay archivo seleccionado
        if self.archivo_seleccionado:
            self.buscar_coincidencias()
        
        self.page.update()
    
    def buscar_coincidencias(self):
        """Busca coincidencias con el umbral actual"""
        if not self.archivo_seleccionado:
            return
        
        nombre = os.path.basename(self.archivo_seleccionado)
        nombre_sin_ext = os.path.splitext(nombre)[0]
        umbral = self.threshold_slider.value
        
        # Usar el servicio de organizer
        self.coincidencias_actuales = organizer_service.buscar_coincidencias_flexibles(
            nombre_sin_ext, umbral
        )
        
        # Actualizar UI
        self.coincidencias_lista.controls.clear()
        
        if not self.coincidencias_actuales:
            self.coincidencias_lista.controls.append(
                ft.Text("No hay coincidencias con este umbral", italic=True, color="orange")
            )
        else:
            for persona, similitud in self.coincidencias_actuales:
                card = ft.Card(
                    content=ft.Container(
                        content=ft.Column([
                            ft.Row([
                                ft.Text(persona["nombre_final_archivo"], size=14, weight="bold"),
                                ft.Text(f"{similitud:.0%}", size=12, color="green")
                            ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
                            ft.Text(f"RUT: {persona['rut']}", size=11, color=ft.Colors.with_opacity(0.7, ft.Colors.WHITE)),
                            ft.Row([
                                ft.ElevatedButton(
                                    "✅ Asignar a esta persona",
                                    icon=ft.Icons.CHECK_CIRCLE,
                                    on_click=lambda e, p=persona: self.asignar_archivo(p),
                                    bgcolor=ft.Colors.GREEN_700,
                                    color=ft.Colors.WHITE
                                ),
                                ft.OutlinedButton(
                                    "👁️ Abrir PDF",
                                    icon=ft.Icons.OPEN_IN_NEW,
                                    on_click=lambda e: self.abrir_pdf()
                                )
                            ], spacing=5)
                        ], spacing=5),
                        padding=10
                    )
                )
                self.coincidencias_lista.controls.append(card)
        
        self.page.update()
    
    def abrir_pdf(self):
        """Abre el PDF seleccionado con el visor del sistema"""
        if not self.archivo_seleccionado or not os.path.exists(self.archivo_seleccionado):
            return
        
        try:
            # Windows
            os.startfile(self.archivo_seleccionado)
        except Exception as ex:
            app_logger.log(f"Error abriendo PDF: {ex}", "ERROR")
    
    def asignar_archivo(self, persona):
        """Asigna el archivo seleccionado a la persona elegida"""
        if not self.archivo_seleccionado:
            return
        
        # Confirmación
        def confirmar(e):
            dialog.open = False
            self.page.update()
            
            # Ejecutar asignación
            exito, mensaje = organizer_service.asignar_manualmente(
                self.archivo_seleccionado, persona
            )
            
            if exito:
                self.page.snack_bar = ft.SnackBar(
                    ft.Text(f"✅ {mensaje}"),
                    bgcolor=ft.Colors.GREEN_700
                )
                app_logger.log(f"Subsanado: {mensaje}")
                # Recargar lista
                self.cargar_archivos()
                self.archivo_seleccionado = None
                self.coincidencias_lista.controls.clear()
                self.info_text.value = "Selecciona otro archivo"
            else:
                self.page.snack_bar = ft.SnackBar(
                    ft.Text(f"❌ {mensaje}"),
                    bgcolor=ft.Colors.RED_700
                )
                app_logger.log(f"Error subsanando: {mensaje}", "ERROR")
            
            self.page.snack_bar.open = True
            self.page.update()
        
        def cancelar(e):
            dialog.open = False
            self.page.update()
        
        dialog = ft.AlertDialog(
            title=ft.Text("Confirmar Asignación"),
            content=ft.Text(f"¿Asignar '{os.path.basename(self.archivo_seleccionado)}' a '{persona['nombre_final_archivo']}'?"),
            actions=[
                ft.TextButton("Cancelar", on_click=cancelar),
                ft.ElevatedButton("Confirmar", on_click=confirmar, bgcolor=ft.Colors.GREEN_700),
            ],
        )
        
        self.page.open(dialog)
