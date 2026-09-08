import json
import os
import sys

# Determinar la ruta base para persistencia (donde está el .exe o el script principal)
if getattr(sys, 'frozen', False):
    # Ejecutándose como .exe (PyInstaller)
    base_dir = os.path.dirname(sys.executable)
else:
    # Ejecutándose como script (.py)
    # Subimos dos niveles desde src/utils/config.py para llegar a la raíz
    base_dir = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

BASE_DIR = base_dir
CONFIG_FILE = os.path.join(BASE_DIR, "config.json")

class ConfigManager:
    def __init__(self):
        self.config = {
            "excel_path": "",
            "source_dir": "",
            "dest_dir": "",
            "tesseract_cmd": r"C:\Program Files\Tesseract-OCR\tesseract.exe",
            "poppler_path": r"C:\poppler\Library\bin", # Ruta genérica sugerida
            "match_threshold": 0.6,
            "ocr_keyword": "OCTUBRE" # Nueva configuración por defecto
        }
        self.load_config()

    def load_config(self):
        if os.path.exists(CONFIG_FILE):
            try:
                with open(CONFIG_FILE, "r") as f:
                    self.config.update(json.load(f))
            except Exception as e:
                print(f"Error loading config: {e}")

    def save_config(self):
        try:
            with open(CONFIG_FILE, "w") as f:
                json.dump(self.config, f, indent=4)
        except Exception as e:
            print(f"Error saving config: {e}")

    def get(self, key):
        return self.config.get(key, "")

    def set(self, key, value):
        self.config[key] = value
        self.save_config()

# Global config instance
app_config = ConfigManager()