import flet as ft
from src.ui.views import OrganizerView, ToolsView, ConfigView, VisualizerView
import traceback

class AppLayout(ft.Row):
    def __init__(self, page: ft.Page):
        super().__init__(expand=True, spacing=0)
        self.page = page
        
        # Crear Vistas
        self.organizer_view = OrganizerView(page)
        self.tools_view = ToolsView(page)
        self.config_view = ConfigView(page)
        self.visualizer_view = VisualizerView(page)
        
        # --- ÁREA DE CONTENIDO CON ANIMACIÓN ---
        # Usamos AnimatedSwitcher para transiciones suaves (Fade)
        self.content_area = ft.AnimatedSwitcher(
            content=self.organizer_view,
            transition=ft.AnimatedSwitcherTransition.FADE,
            duration=400, 
            reverse_duration=400,
            switch_in_curve=ft.AnimationCurve.EASE_OUT_QUART,
            switch_out_curve=ft.AnimationCurve.EASE_IN_QUART,
            expand=True
        )

        # Contenedor principal del contenido
        self.main_container = ft.Container(
            content=self.content_area,
            expand=True,
            padding=30,
            # CORRECCIÓN: Eliminamos bgcolor=ft.Colors.BACKGROUND porque no existe.
            # Usamos None para que sea transparente y muestre el fondo de la ventana
            bgcolor=None, 
        )

        # --- BARRA DE NAVEGACIÓN (Rail) ESTILIZADA ---
        self.rail = ft.NavigationRail(
            selected_index=0,
            label_type=ft.NavigationRailLabelType.ALL,
            min_width=100,
            min_extended_width=200,
            group_alignment=-0.9,
            bgcolor="#15151A", # Un poco más oscuro que el fondo
            destinations=[
                ft.NavigationRailDestination(
                    icon=ft.Icons.DASHBOARD_OUTLINED, 
                    selected_icon=ft.Icons.DASHBOARD_ROUNDED, 
                    label="Organizar"
                ),
                ft.NavigationRailDestination(
                    icon=ft.Icons.BUILD_OUTLINED, 
                    selected_icon=ft.Icons.BUILD_ROUNDED, 
                    label="Herramientas"
                ),
                ft.NavigationRailDestination(
                    icon=ft.Icons.FOLDER_SPECIAL_OUTLINED, 
                    selected_icon=ft.Icons.FOLDER_SPECIAL_ROUNDED, 
                    label="Visualizador"
                ),
                ft.NavigationRailDestination(
                    icon=ft.Icons.SETTINGS_OUTLINED, 
                    selected_icon=ft.Icons.SETTINGS_ROUNDED, 
                    label="Configuración"
                ),
            ],
            on_change=self.on_nav_change
        )

        self.controls = [
            self.rail,
            ft.VerticalDivider(width=1, color=ft.Colors.with_opacity(0.1, ft.Colors.WHITE)),
            self.main_container
        ]

    def on_nav_change(self, e):
        try:
            index = e.control.selected_index
            if index == 0:
                self.content_area.content = self.organizer_view
            elif index == 1:
                self.content_area.content = self.tools_view
            elif index == 2:
                self.content_area.content = self.visualizer_view
                self.visualizer_view.refresh_all(None) 
            elif index == 3:
                self.content_area.content = self.config_view
            self.content_area.update()
        except Exception as ex:
            print(f"Error navegando: {ex}")
            self._page.snack_bar = ft.SnackBar(ft.Text(f"Error de navegación: {ex}"), bgcolor="red")
            self._page.snack_bar.open = True
            self._page.update()