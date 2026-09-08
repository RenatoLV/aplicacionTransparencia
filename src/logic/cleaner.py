import os
import shutil
import pandas as pd
import unicodedata
import re
from src.utils.logger import app_logger
from src.utils.config import app_config

class Cleaner:
    def __init__(self):
        self.stop_requested = False

    def normalizar_nombre(self, nombre):
        # Same normalization logic as Organizer to ensure consistency
        nombre = str(nombre).upper()
        nfkd_form = unicodedata.normalize('NFKD', nombre)
        nombre_sin_tildes = "".join([c for c in nfkd_form if not unicodedata.combining(c)])
        
        palabras_a_eliminar = [
            'SEPTIEMBRE', 'AGOSTO', 'OCTUBRE', '2025', '2024',
            'REDACTED', 'EXTERNO', 'SEPT', 'SEP2', 'PDF'
        ]
        patron_palabras = r'\b(' + '|'.join(palabras_a_eliminar) + r')\b'
        nombre_limpio = re.sub(patron_palabras, '', nombre_sin_tildes)
        nombre_limpio = re.sub(r'[^A-Z0-9\s]', ' ', nombre_limpio)
        nombre_limpio = re.sub(r'\b\d+\b', ' ', nombre_limpio)
        return " ".join(nombre_limpio.split())

    def run(self, progress_callback=None):
        self.stop_requested = False
        dest_dir = app_config.get("dest_dir")
        excel_path = app_config.get("excel_path")
        
        if not dest_dir or not excel_path:
            app_logger.log("❌ Faltan configuraciones.", "ERROR")
            return

        carpeta_sobrantes = os.path.join(dest_dir, "ARCHIVOS SOBRANTES")
        os.makedirs(carpeta_sobrantes, exist_ok=True)

        app_logger.log("Cargando lista de referencia...")
        try:
            df = pd.read_excel(excel_path, engine='openpyxl')
            if 'ESTADO' not in df.columns:
                 app_logger.log("❌ El Excel no tiene columna ESTADO. Ejecuta el organizador primero.", "ERROR")
                 return
            
            from src.utils.columns import obtener_columnas_mapeadas
            mapping = obtener_columnas_mapeadas(df)
            col_apellidos = mapping.get('apellidos')
            col_paterno = mapping.get('paterno')
            col_materno = mapping.get('materno')
            col_nombres = mapping.get('nombres')

            df_encontrados = df[df['ESTADO'].str.strip().str.upper() == 'ENCONTRADO']
            personas_validas = []
            for _, row in df_encontrados.iterrows():
                if col_apellidos:
                    apellidos_str = str(row.get(col_apellidos, '')).strip()
                elif col_paterno and col_materno:
                    apellidos_str = f"{row.get(col_paterno, '')} {row.get(col_materno, '')}".strip()
                else:
                    apellidos_str = ""
                
                nombre_completo = f"{apellidos_str} {row.get(col_nombres, '')}".strip()
                if nombre_completo:
                    personas_validas.append({
                        "nombre_completo": nombre_completo,
                        "nombre_normalizado": self.normalizar_nombre(nombre_completo)
                    })
        except Exception as e:
            app_logger.log(f"❌ Error leyendo Excel: {e}", "ERROR")
            return

        app_logger.log("Escaneando archivos...")
        archivos_en_carpetas = []
        for entry in os.scandir(dest_dir):
            if entry.is_dir() and len(entry.name) == 1 and 'A' <= entry.name.upper() <= 'Z':
                for sub_entry in os.scandir(entry.path):
                    if sub_entry.is_file():
                        archivos_en_carpetas.append(sub_entry.path)

        total_files = len(archivos_en_carpetas)
        archivos_para_mover = []
        personas_con_archivo = set()

        for i, ruta_archivo in enumerate(archivos_en_carpetas):
            if self.stop_requested:
                break
            
            if progress_callback:
                progress_callback((i + 1) / total_files)

            nombre_base, _ = os.path.splitext(os.path.basename(ruta_archivo))
            nombre_norm = self.normalizar_nombre(nombre_base)
            palabras_archivo = set(nombre_norm.split())

            mejor_match = None
            max_similitud = 0

            for persona in personas_validas:
                palabras_persona = set(persona["nombre_normalizado"].split())
                if not palabras_archivo or not palabras_persona: continue
                
                comunes = palabras_archivo.intersection(palabras_persona)
                similitud = len(comunes) / len(palabras_archivo) if palabras_archivo else 0
                
                if similitud > max_similitud:
                    max_similitud = similitud
                    mejor_match = persona

            if mejor_match and max_similitud >= 0.9:
                if mejor_match['nombre_completo'] in personas_con_archivo:
                    archivos_para_mover.append(ruta_archivo)
                    app_logger.log(f"Duplicado encontrado: {os.path.basename(ruta_archivo)}")
                else:
                    personas_con_archivo.add(mejor_match['nombre_completo'])
            else:
                archivos_para_mover.append(ruta_archivo)
                app_logger.log(f"Sin match (Sobrante): {os.path.basename(ruta_archivo)}")

        app_logger.log(f"Moviendo {len(archivos_para_mover)} archivos sobrantes...")
        for ruta in archivos_para_mover:
            try:
                shutil.move(ruta, carpeta_sobrantes)
            except Exception as e:
                app_logger.log(f"Error moviendo {os.path.basename(ruta)}: {e}", "ERROR")

        app_logger.log("Limpieza completada.")

    def stop(self):
        self.stop_requested = True

cleaner_service = Cleaner()
