import flet as ft

class HoverButton(ft.ElevatedButton):
    """Botón personalizado con animación de escala al pasar el mouse."""
    def __init__(self, text, icon, on_click, color="primary", **kwargs):
        super().__init__(**kwargs)
        self.bgcolor_base = color
        self.text = text
        self.icon = icon
        self.on_click = on_click
        self.style = ft.ButtonStyle(
            color="white",
            bgcolor={
                "": color,
                "hovered": ft.Colors.with_opacity(0.8, color) # Efecto de brillo
            },
            shape=ft.RoundedRectangleBorder(radius=12),
            padding=ft.padding.symmetric(horizontal=24, vertical=16),
            elevation={"pressed": 0, "": 5},
            animation_duration=300
        )
        self.height = 55
        self.width = 220  # Ancho mínimo para que el texto sea legible
        
        # --- CORRECCIÓN 1: ft.Animation ---
        self.animate_scale = ft.Animation(200, ft.AnimationCurve.EASE_OUT)
        
        self.on_hover = self._handle_hover

    def _handle_hover(self, e):
        self.scale = 1.05 if e.data == "true" else 1.0
        self.update()

def get_styled_button(text, icon, on_click, color=ft.Colors.PRIMARY):
    return HoverButton(text, icon, on_click, color)

def get_file_picker_row(label_text, text_control, on_click_handler):
    """Fila de input moderna con borde e icono integrado visualmente."""
    return ft.Column([
        ft.Text(label_text, size=12, weight=ft.FontWeight.W_600, color=ft.Colors.GREY_400),
        ft.Row([
            ft.Container(
                content=text_control,
                expand=True,
                border_radius=8,
            ),
            ft.IconButton(
                icon=ft.Icons.FOLDER_OPEN_ROUNDED, 
                icon_color=ft.Colors.SECONDARY,
                bgcolor=ft.Colors.with_opacity(0.1, ft.Colors.SECONDARY),
                on_click=on_click_handler,
                tooltip="Examinar",
                style=ft.ButtonStyle(shape=ft.RoundedRectangleBorder(radius=8))
            )
        ], spacing=10)
    ], spacing=2)

def get_card(title, content, controls=None):
    """
    Tarjeta con estilo 'Glassmorphism' sutil:
    - Fondo oscuro semitransparente
    - Borde fino
    - Sombra suave
    """
    
    # Preparamos el contenido interno
    card_inner_content = [
        ft.Row([
            ft.Icon(ft.Icons.CIRCLE, size=10, color=ft.Colors.PRIMARY), # Decoración
            ft.Text(title, size=18, weight="bold", font_family="PoppinsBold"),
        ], spacing=10),
        ft.Divider(color=ft.Colors.with_opacity(0.1, ft.Colors.WHITE)),
        ft.Container(
            content=ft.Text(content, size=14, color=ft.Colors.GREY_300) if isinstance(content, str) else content,
            padding=ft.padding.only(left=5, right=5)
        )
    ]
    
    if controls:
        if isinstance(controls, list):
            card_inner_content.append(ft.Container(height=10)) # Espaciador
            card_inner_content.append(ft.Row(controls, alignment=ft.MainAxisAlignment.END))
        else:
            card_inner_content.append(ft.Container(height=10))
            card_inner_content.append(controls)

    return ft.Container(
        content=ft.Column(card_inner_content, spacing=10),
        padding=25,
        border_radius=16,
        bgcolor="#1E1E24", # Fondo superficie
        border=ft.border.all(1, ft.Colors.with_opacity(0.1, ft.Colors.WHITE)),
        shadow=ft.BoxShadow(
            spread_radius=1,
            blur_radius=10,
            color=ft.Colors.with_opacity(0.2, ft.Colors.BLACK),
            offset=ft.Offset(0, 4),
        ),
        margin=ft.margin.only(bottom=15),
        
        # --- CORRECCIÓN 2: ft.Animation ---
        animate=ft.Animation(300, "easeOut") 
    )