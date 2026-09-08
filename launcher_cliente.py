import subprocess
import webbrowser
import sys
import os

# IP local de la PC principal donde corre el servidor
URL = "http://192.168.96.156:8550"

def main():
    print(f"Abriendo el Gestor de Transparencia 2026 en: {URL}")
    print("Conectando con la PC del Administrador...")
    
    # Intentamos abrir en modo App usando Edge o Chrome si están instalados (modo ventana limpia y premium)
    paths = [
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"
    ]
    
    opened = False
    for path in paths:
        if os.path.exists(path):
            try:
                subprocess.Popen([path, f"--app={URL}"])
                opened = True
                break
            except Exception:
                pass
                
    if not opened:
        # Si no se encuentra Chrome/Edge o falla, se abre en el navegador por defecto
        webbrowser.open(URL)

if __name__ == "__main__":
    main()
