import flet as ft
import warnings
import traceback
import subprocess
import os

# 0. PARCHE PARA EVITAR VENTANAS CMD (SOLO WINDOWS)
# Esto evita que Tesseract o Poppler abran terminales constantes durante el procesamiento
if os.name == 'nt':
    _original_popen = subprocess.Popen
    def _patched_popen(*args, **kwargs):
        # CREATE_NO_WINDOW = 0x08000000
        if 'creationflags' not in kwargs:
            kwargs['creationflags'] = 0x08000000
        return _original_popen(*args, **kwargs)
    subprocess.Popen = _patched_popen

# 1. SUPRIMIR RUIDO
warnings.filterwarnings("ignore", category=DeprecationWarning)

from src.ui.app_layout import AppLayout

def main(page: ft.Page):
    # --- CONFIGURACIÓN DE VENTANA ---
    page.title = "Gestor de Transparencia 2026 | R.A."
    
    # ICONO DE LA VENTANA (Barra de tareas y título)
    page.window_icon = "icon.png" 
    
    page.padding = 0
    page.window_min_width = 1000
    page.window_min_height = 700
    page.theme_mode = ft.ThemeMode.DARK

    # --- FUENTES PERSONALIZADAS (Google Fonts) ---
    page.fonts = {
        "Poppins": "https://github.com/google/fonts/raw/main/ofl/poppins/Poppins-Regular.ttf",
        "PoppinsBold": "https://github.com/google/fonts/raw/main/ofl/poppins/Poppins-Bold.ttf",
    }

    # --- TEMA PERSONALIZADO (Professional Dark) ---
    page.theme = ft.Theme(
        font_family="Poppins",
        color_scheme=ft.ColorScheme(
            primary=ft.Colors.INDIGO_ACCENT_400,    # Color principal vibrante
            on_primary=ft.Colors.WHITE,
            surface="#1E1E24",                      # Gris muy oscuro para tarjetas
            on_surface=ft.Colors.WHITE,
            background="#121218",                   # El más oscuro
            on_background=ft.Colors.WHITE,
            secondary=ft.Colors.TEAL_ACCENT_400,
        ),
        # SE ELIMINÓ 'visual_density' PARA EVITAR EL ERROR DE COMPATIBILIDAD
        page_transitions=ft.PageTransitionsTheme(
            android=ft.PageTransitionTheme.FADE_UPWARDS,
            ios=ft.PageTransitionTheme.CUPERTINO,
            windows=ft.PageTransitionTheme.ZOOM, # Animación nativa de ventanas
        )
    )

    # 2. SISTEMA DE CAPTURA DE ERRORES
    def mostrar_error_en_pantalla(e):
        error_msg = f"Ocurrió un error inesperado:\n{e}"
        print(f"ERROR CAPTURADO: {error_msg}")
        
        dlg = ft.AlertDialog(
            title=ft.Text("Error del Sistema", color="red", weight="bold"),
            content=ft.Text(error_msg),
            actions=[
                ft.TextButton("Entendido", on_click=lambda x: page.close(dlg))
            ],
            shape=ft.RoundedRectangleBorder(radius=10)
        )
        page.open(dlg)

    page.on_error = mostrar_error_en_pantalla

    # 3. CARGA DE LA APP
    try:
        app = AppLayout(page)
        page.add(app)
    except Exception as e:
        page.add(ft.Text(f"Error crítico: {traceback.format_exc()}", color="red"))

if __name__ == "__main__":
    ft.app(target=main)