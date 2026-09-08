import os
import re
import shutil
import unicodedata
import pandas as pd
import time
from pathlib import Path
from src.utils.logger import app_logger
from src.utils.config import app_config
from src.utils.columns import obtener_columnas_mapeadas

class PayrollOrganizer:
    def __init__(self):
        self.stop_requested = False
        self.columnas_requeridas = ['RUT', 'APELLIDOS', 'NOMBRES'] 


    def normalizar_nombre(self, nombre):
        nombre = str(nombre).upper()
        
        # Limpieza de extensiones múltiples
        nombre = re.sub(r'(\.PDF)+', ' ', nombre, flags=re.IGNORECASE)
        # Reemplazar puntos, guiones y guiones bajos por espacios
        nombre = nombre.replace('.', ' ').replace('-', ' ').replace('_', ' ')
        
        nfkd_form = unicodedata.normalize('NFKD', nombre)
        nombre_sin_tildes = "".join([c for c in nfkd_form if not unicodedata.combining(c)])
        
        meses = [
            'ENERO', 'FEBRERO', 'MARZO', 'ABRIL', 'MAYO', 'JUNIO',
            'JULIO', 'AGOSTO', 'SEPTIEMBRE', 'OCTUBRE', 'NOVIEMBRE', 'DICIEMBRE'
        ]
        otras_palabras = [
            'REDACTED', 'EXTERNO', 'SEPT', 'SEP2', 'PDF', 'NOMINA', 
            'LIQUIDACION', 'DOCUMENTO', 'INFORME', 'SUELDO'
        ]
        numeros_romanos = ['I', 'II', 'III', 'IV', 'V', 'VI', 'VII', 'VIII', 'IX', 'X']
        
        palabras_a_eliminar = meses + otras_palabras + numeros_romanos
        patron_palabras = r'\b(' + '|'.join(palabras_a_eliminar) + r')\b'
        
        # Remover palabras basura, meses y romanos
        nombre_limpio = re.sub(patron_palabras, ' ', nombre_sin_tildes)
        
        # Remover cualquier dígito (números)
        nombre_limpio = re.sub(r'\d+', ' ', nombre_limpio)
        # Remover cualquier carácter que no sea letra o espacio
        nombre_limpio = re.sub(r'[^A-Z\s]', ' ', nombre_limpio)
        
        # Colapsar espacios múltiples
        return " ".join(nombre_limpio.split())
    
    def limpiar_nombre_archivo_agresivo(self, nombre_archivo):
        """
        Limpieza AGRESIVA de nombres de archivo para subsanación.
        Ahora utiliza la misma función robusta que la organización principal.
        """
        return self.normalizar_nombre(nombre_archivo)

    def obtener_letra_carpeta(self, apellido):
        if not apellido:
            return None
        letra = apellido[0].upper()
        if 'A' <= letra <= 'Z':
            return letra
        return None

    def calcular_similitud(self, palabras_archivo, palabras_persona):
        import difflib
        if not palabras_archivo or not palabras_persona:
            return 0
            
        comunes_count = 0
        palabras_usadas = set()
        
        for p_per in palabras_persona:
            if p_per in palabras_archivo and p_per not in palabras_usadas:
                comunes_count += 1
                palabras_usadas.add(p_per)
            else:
                matches = difflib.get_close_matches(p_per, [p for p in palabras_archivo if p not in palabras_usadas], n=1, cutoff=0.8)
                if matches:
                    comunes_count += 1
                    palabras_usadas.add(matches[0])
                    
        cobertura_persona = comunes_count / len(palabras_persona)
        cobertura_archivo = comunes_count / len(palabras_archivo)
        
        # Fórmula híbrida: 80% cobertura persona (tolera texto extra), 20% cobertura archivo (desempate)
        return (cobertura_persona * 0.8) + (cobertura_archivo * 0.2)

    def procesar_nomina_excel(self, excel_path):
        app_logger.log(f"Leyendo la nómina desde: {excel_path}")
        try:
            df = pd.read_excel(excel_path, engine='openpyxl')
            
            # Validación flexible y dinámica de columnas
            mapping = obtener_columnas_mapeadas(df)
            col_rut = mapping.get('rut')
            col_apellidos = mapping.get('apellidos')
            col_paterno = mapping.get('paterno')
            col_materno = mapping.get('materno')
            col_nombres = mapping.get('nombres')
            
            faltantes = []
            if not col_rut: faltantes.append("RUT")
            if not col_nombres: faltantes.append("NOMBRES / NOMBRE COMPLETO")
            if not col_apellidos and not (col_paterno and col_materno):
                faltantes.append("APELLIDOS (o APELLIDO PATERNO y APELLIDO MATERNO)")
                
            if faltantes:
                app_logger.log(f"ERROR: El archivo Excel no tiene las columnas necesarias. Faltan: {', '.join(faltantes)}", "ERROR")
                return None, None
            
            # Asegurar columna ESTADO si no existe
            if 'ESTADO' not in df.columns:
                df['ESTADO'] = "No Encontrado"
                # Guardar inicialización en el Excel físico para no dejar celdas vacías
                try:
                    df.to_excel(excel_path, index=False, engine='openpyxl')
                except Exception as e:
                    app_logger.log(f"AVISO: No se pudo escribir 'No Encontrado' inicial en el Excel: {e}", "WARNING")
        except FileNotFoundError:
            app_logger.log(f"ERROR: No se pudo encontrar el archivo Excel en: {excel_path}", "ERROR")
            return None, None
        except Exception as e:
            app_logger.log(f"ERROR: No se pudo leer el archivo Excel. Detalle: {e}", "ERROR")
            return None, None

        # Limpiar valores nulos de las columnas mapeadas
        cols_to_fill = [col_rut, col_nombres]
        if col_apellidos: cols_to_fill.append(col_apellidos)
        if col_paterno: cols_to_fill.append(col_paterno)
        if col_materno: cols_to_fill.append(col_materno)
        for col in cols_to_fill:
            df[col] = df[col].fillna('')
        
        # Contar cuántas veces aparece cada RUT en el Excel
        rut_counts = df[col_rut].astype(str).str.strip().value_counts().to_dict()
        
        personas_dict = {}
        for index, row in df.iterrows():
            if col_apellidos:
                apellidos_completos = str(row[col_apellidos]).strip()
            else:
                paterno = str(row[col_paterno]).strip()
                materno = str(row[col_materno]).strip()
                apellidos_completos = f"{paterno} {materno}".strip()
                
            nombres = str(row[col_nombres]).strip()
            rut = str(row[col_rut]).strip()
            
            # Usar RUT como clave, o nombre si no hay RUT
            key_agrupacion = rut if rut and rut.lower() != 'nan' else f"{apellidos_completos} {nombres}"
            
            partes_apellido = apellidos_completos.split()
            primer_apellido = partes_apellido[0] if len(partes_apellido) > 0 else ""
            segundo_apellido = " ".join(partes_apellido[1:]) if len(partes_apellido) > 1 else ""
            
            nombre_completo_busqueda = " ".join(f"{primer_apellido} {segundo_apellido} {nombres}".split())
            nombre_final_archivo = f"{apellidos_completos} {nombres}".strip()
            
            if nombre_completo_busqueda:
                if key_agrupacion not in personas_dict:
                    personas_dict[key_agrupacion] = {
                        "index": index,
                        "indices": [index],
                        "nombre_completo_limpio": nombre_completo_busqueda, 
                        "nombre_final_archivo": nombre_final_archivo,
                        "primer_apellido": primer_apellido, 
                        "nombre_normalizado": self.normalizar_nombre(nombre_completo_busqueda),
                        "rut": rut,
                        "archivos_esperados": 1,
                        "contador_archivos": 0,  
                        "tamanos_archivos": [],
                        "encontrado": False 
                    }
                else:
                    personas_dict[key_agrupacion]["indices"].append(index)
                    personas_dict[key_agrupacion]["archivos_esperados"] += 1
                    
        personas = list(personas_dict.values())
        app_logger.log(f"OK: Se agruparon {len(personas)} registros únicos desde la nómina.")
        
        # Loggear RUTs duplicados
        ruts_duplicados = {rut: count for rut, count in rut_counts.items() if count > 1}
        if ruts_duplicados:
            app_logger.log(f"ℹ️ Se encontraron {len(ruts_duplicados)} RUTs con múltiples entradas (doble informe):")
            for rut, count in ruts_duplicados.items():
                app_logger.log(f"  - RUT {rut}: {count} entradas")
        
        return personas, df

    def actualizar_estado_excel(self, excel_path, indice_fila, nuevo_estado):
        """
        Actualiza una celda específica del Excel de forma inmediata y robusta.
        """
        max_retries = 3
        for attempt in range(max_retries):
            try:
                # Cargar solo para escribir (mantenemos df en memoria para lectura, pero escribimos directo)
                # NOTA: Para ser atómico y evitar sobreescritura de otros procesos, lo ideal sería bloquear.
                # Aquí confiamos en relectura o write-only mode si fuera posible, pero pandas sobreescribe todo.
                # Para robustez real fila a fila: openpyxl directo.
                
                from openpyxl import load_workbook
                wb = load_workbook(excel_path)
                ws = wb.active
                
                # Asumimos que la columna ESTADO es la que queremos. Buscamos su índice si no es fijo.
                # Pero más fácil: asumimos headers en fila 1. Pandas index + 2 es la fila en Excel (header=1 + 1-based)
                fila_excel = indice_fila + 2
                
                # Buscar columna ESTADO
                col_estado = None
                for cell in ws[1]:
                    if cell.value == "ESTADO":
                        col_estado = cell.column
                        break
                
                if not col_estado:
                    # Si no existe, la creamos al final
                    col_estado = ws.max_column + 1
                    ws.cell(row=1, column=col_estado, value="ESTADO")

                ws.cell(row=fila_excel, column=col_estado, value=nuevo_estado)
                wb.save(excel_path)
                return True

            except PermissionError:
                app_logger.log(f"AVISO: Excel abierto/bloqueado. Reintento {attempt+1}/{max_retries}...", "WARNING")
                time.sleep(1)
            except Exception as e:
                app_logger.log(f"ERROR: Error actualizando Excel fila {indice_fila}: {e}", "ERROR")
                return False
        return False

    def mover_archivo_seguro(self, ruta_origen, carpeta_destino, nombre_base_destino):
        """Mueve y renombra manejando colisiones seguras (conteo)"""
        if not os.path.exists(carpeta_destino):
            os.makedirs(carpeta_destino, exist_ok=True)
            
        _, extension = os.path.splitext(os.path.basename(ruta_origen))
        # Limpiar nombre destino
        nombre_limpio = re.sub(r'[\\/*?:"<>|]', '', nombre_base_destino)
        nombre_archivo = f"{nombre_limpio}{extension}"
        
        ruta_final = os.path.join(carpeta_destino, nombre_archivo)
        
        contador = 1
        while os.path.exists(ruta_final):
            nombre_archivo = f"{nombre_limpio} ({contador}){extension}"
            ruta_final = os.path.join(carpeta_destino, nombre_archivo)
            contador += 1
            
        try:
            shutil.move(ruta_origen, ruta_final)
            return True, None
        except Exception as e:
            return False, e

    def run(self, progress_callback=None, error_callback=None, mes_filtro=None):
        self.stop_requested = False
        excel_path = app_config.get("excel_path")
        source_dir = app_config.get("source_dir")
        dest_dir = app_config.get("dest_dir")
        match_threshold = float(app_config.get("match_threshold") or 0.6)

        if not all([excel_path, source_dir, dest_dir]):
            app_logger.log("ERROR: Faltan configuraciones.", "ERROR")
            return

        app_logger.log("Iniciando organización robusta...")
        
        # 1. Preparar directorios base
        try:
            os.makedirs(dest_dir, exist_ok=True)
            ruta_no_listados = os.path.join(dest_dir, "NO LISTADOS EN NOMINA")
            ruta_duplicados = os.path.join(dest_dir, "DUPLICADOS")
            os.makedirs(ruta_no_listados, exist_ok=True)
            os.makedirs(ruta_duplicados, exist_ok=True)
            
            # Carpetas A-Z se crean bajo demanda o pre-creadas
            for i in range(ord('A'), ord('Z') + 1):
                os.makedirs(os.path.join(dest_dir, chr(i)), exist_ok=True)
        except Exception as e:
            app_logger.log(f"ERROR: Error creando directorios: {e}", "ERROR")
            return

        # 2. Cargar datos
        personas_lista, _ = self.procesar_nomina_excel(excel_path)
        if not personas_lista:
            return

        # Escanear archivos
        archivos_a_mover = []
        for dp, dn, fn in os.walk(source_dir):
            for f in fn:
                ruta_completa = os.path.join(dp, f)
                # Ignorar el propio excel si está ahí y temporales
                if not f.startswith('~') and os.path.normpath(ruta_completa) != os.path.normpath(excel_path):
                    archivos_a_mover.append(ruta_completa)

        total_files = len(archivos_a_mover)
        app_logger.log(f"Se encontraron {total_files} archivos.")

        stats = {"nomina": 0, "duplicados": 0, "no_listados": 0, "ocr_mes_no_match": 0}
        
        # Importar OCR service para validar duplicados por mes
        from src.logic.ocr import ocr_service as _ocr_service

        for i, ruta_archivo in enumerate(archivos_a_mover):
            if self.stop_requested:
                app_logger.log("🛑 Detenido por usuario.")
                break

            if progress_callback:
                progress_callback((i + 1) / total_files)

            nombre_archivo_base = os.path.splitext(os.path.basename(ruta_archivo))[0]
            nombre_norm = self.normalizar_nombre(nombre_archivo_base)
            palabras_archivo = set(nombre_norm.split())
            
            mejor_match = None
            max_similitud = 0

            # Búsqueda de match
            for persona in personas_lista:
                palabras_persona = set(persona["nombre_normalizado"].split())
                if not palabras_archivo or not palabras_persona: continue

                similitud = self.calcular_similitud(palabras_archivo, palabras_persona)

                if similitud > max_similitud:
                    max_similitud = similitud
                    mejor_match = persona


            # --- DECISIÓN ---
            if mejor_match and max_similitud >= match_threshold:
                # Caso: Encontrado en nómina
                # Verificar si ya alcanzamos el límite de archivos esperados para este RUT
                if mejor_match["contador_archivos"] >= mejor_match["archivos_esperados"]:
                    # YA SE ALCANZÓ EL LÍMITE -> DUPLICADO
                    tamano_actual = os.path.getsize(ruta_archivo)
                    
                    # --- NUEVO: Detección de duplicado idéntico por peso ---
                    if tamano_actual in mejor_match["tamanos_archivos"]:
                        try:
                            os.remove(ruta_archivo)
                            app_logger.log(f"🗑️ ELIMINADO (Duplicado idéntico por peso: {tamano_actual} bytes): {os.path.basename(ruta_archivo)}")
                            continue # Pasar al siguiente archivo
                        except Exception as e:
                            app_logger.log(f"Error eliminando duplicado: {e}", "ERROR")

                    # Si no es idéntico por peso, verificar con OCR si pertenece al mes
                    if mes_filtro:
                        pdf_path_obj = Path(ruta_archivo)
                        app_logger.log(f"🔍 Verificando mes '{mes_filtro}' en duplicado: {os.path.basename(ruta_archivo)}")
                        pertenece_al_mes = _ocr_service.verificar_mes_en_pdf(pdf_path_obj, mes_filtro)
                    else:
                        pertenece_al_mes = True  # Sin filtro, asumir que es duplicado real
                    
                    if pertenece_al_mes:
                        # Contiene el mes correcto -> DUPLICADO REAL (mismo mes, archivo extra)
                        exito, err = self.mover_archivo_seguro(ruta_archivo, ruta_duplicados, os.path.basename(ruta_archivo))
                        if exito:
                            stats["duplicados"] += 1
                            app_logger.log(f"⚠️ DUPLICADO (mes {mes_filtro or 'N/A'} confirmado): {os.path.basename(ruta_archivo)} → carpeta DUPLICADOS")
                        else:
                            app_logger.log(f"Error moviendo duplicado: {err}", "ERROR")
                    else:
                        # NO contiene el mes -> es de otro mes -> NO LISTADO
                        exito, err = self.mover_archivo_seguro(ruta_archivo, ruta_no_listados, os.path.basename(ruta_archivo))
                        if exito:
                            stats["ocr_mes_no_match"] += 1
                            stats["no_listados"] += 1
                            app_logger.log(f"📤 OTRO MES (sin '{mes_filtro}'): {os.path.basename(ruta_archivo)} → NO LISTADOS")
                        else:
                            app_logger.log(f"Error moviendo archivo otro mes: {err}", "ERROR")
                else:
                    # AÚN NO SE ALCANZA EL LÍMITE -> ORGANIZAR
                    letra = self.obtener_letra_carpeta(mejor_match["primer_apellido"])
                    carpeta_destino = os.path.join(dest_dir, letra) if letra else ruta_no_listados
                    
                    nuevo_nombre = mejor_match["nombre_final_archivo"] # "APELLIDOS NOMBRES"
                    
                    exito, err = self.mover_archivo_seguro(ruta_archivo, carpeta_destino, nuevo_nombre)
                    if exito:
                        stats["nomina"] += 1
                        mejor_match["contador_archivos"] += 1  
                        # Guardar el tamaño del archivo organizado para detectar futuros duplicados idénticos
                        try:
                            mejor_match["tamanos_archivos"].append(os.path.getsize(ruta_archivo if os.path.exists(ruta_archivo) else os.path.join(carpeta_destino, nuevo_nombre + os.path.splitext(ruta_archivo)[1])))
                        except:
                            pass
                        
                        # Marcar como encontrado solo la primera vez
                        if not mejor_match["encontrado"]:
                            mejor_match["encontrado"] = True
                        
                        # Log indicando si es archivo adicional
                        if mejor_match["contador_archivos"] > 1:
                            app_logger.log(f"Organizado [{mejor_match['contador_archivos']}/{mejor_match['archivos_esperados']}]: {nuevo_nombre}")
                        else:
                            app_logger.log(f"Organizado: {nuevo_nombre}")
                        
                        # --- ACTUALIZACIÓN INMEDIATA DE EXCEL ---
                        # Evitar IndexError si por alguna razón hay más archivos que los esperados (aunque no debería pasar)
                        idx_lista = min(mejor_match["contador_archivos"] - 1, len(mejor_match["indices"]) - 1)
                        indice_a_actualizar = mejor_match["indices"][idx_lista]
                        self.actualizar_estado_excel(excel_path, indice_a_actualizar, "Encontrado")
                    else:
                        app_logger.log(f"Error organizando: {err}", "ERROR")

            else:
                # Caso: No Listado
                exito, err = self.mover_archivo_seguro(ruta_archivo, ruta_no_listados, os.path.basename(ruta_archivo))
                if exito:
                    stats["no_listados"] += 1
                    app_logger.log(f"No listado: {os.path.basename(ruta_archivo)}")

        app_logger.log(f"=== Fin: {stats['nomina']} Nómina, {stats['duplicados']} Dups (mismo mes), {stats['no_listados']} No Listados, {stats.get('ocr_mes_no_match', 0)} OCR Otro Mes ===")

    def stop(self):
        self.stop_requested = True

    def re_auditar(self, progress_callback=None):
        """
        Re-audita archivos ya organizados:
        - Resetea estados del Excel
        - Re-valida todos los archivos en carpeta destino contra la nómina
        - Reorganiza lo que no coincida
        - Usa limpieza agresiva de nombres para mejorar matches
        """
        excel_path = app_config.get("excel_path")
        dest_dir = app_config.get("dest_dir")
        match_threshold = float(app_config.get("match_threshold") or 0.6)
        
        if not all([excel_path, dest_dir]):
            app_logger.log("ERROR: Faltan configuraciones para re-auditoría.", "ERROR")
            return {"total": 0, "validados": 0, "reorganizados": 0, "no_listados": 0}
        
        if not os.path.exists(dest_dir):
            app_logger.log("ERROR: Carpeta de destino no existe.", "ERROR")
            return {"total": 0, "validados": 0, "reorganizados": 0, "no_listados": 0}
        
        app_logger.log("🔍 Iniciando RE-AUDITORÍA de archivos organizados...")
        
        # 1. RESETEAR ESTADOS DEL EXCEL
        app_logger.log("📝 Reseteando estados del Excel...")
        try:
            df = pd.read_excel(excel_path, engine='openpyxl')
            # Siempre asegurar que existe y está en "No Encontrado"
            df['ESTADO'] = "No Encontrado"
            df.to_excel(excel_path, index=False, engine='openpyxl')
            app_logger.log(f"OK: Estados reseteados: {len(df)} registros")
        except Exception as e:
            app_logger.log(f"ERROR: Error reseteando Excel: {e}", "ERROR")
            return {"total": 0, "validados": 0, "reorganizados": 0, "no_listados": 0}
        
        # 2. CARGAR DATOS
        personas_lista, _ = self.procesar_nomina_excel(excel_path)
        if not personas_lista:
            return {"total": 0, "validados": 0, "reorganizados": 0, "no_listados": 0}
        
        # 3. ESCANEAR SOLO CARPETAS A-Z (excluir carpetas especiales)
        archivos_a_validar = []
        carpetas_excluidas = {
            "NO LISTADOS EN NOMINA", "NO LISTADOS", "NO_LISTADOS", "NOLISTADOS", "SIN ASIGNAR",
            "DUPLICADOS", "ALERTA_DATOS_SENSIBLES"
        }
        
        letras_az = set("ABCDEFGHIJKLMNOPQRSTUVWXYZ")
        
        for item in os.listdir(dest_dir):
            item_path = os.path.join(dest_dir, item)
            
            # Solo procesar carpetas A-Z, excluir carpetas especiales y NO_*
            if os.path.isdir(item_path):
                # Excluir carpetas especiales
                if item in carpetas_excluidas or item.startswith("NO_"):
                    continue
                
                # Solo procesar carpetas de una letra A-Z
                if item in letras_az:
                    for file in os.listdir(item_path):
                        if file.lower().endswith('.pdf') and not file.startswith('~'):
                            archivos_a_validar.append(os.path.join(item_path, file))
        
        total = len(archivos_a_validar)
        app_logger.log(f"📂 Encontrados {total} archivos en carpetas A-Z para re-validar")
        
        stats = {"total": total, "validados": 0, "reorganizados": 0, "no_listados": 0}
        ruta_no_listados = os.path.join(dest_dir, "NO LISTADOS EN NOMINA")
        os.makedirs(ruta_no_listados, exist_ok=True)
        
        # Tracking por RUT en vez de por persona para manejar duplicados correctamente
        archivos_por_rut = {}  # {rut: [lista de rutas de archivos ya procesados]}
        
        # 4. PROCESAR CADA ARCHIVO
        for i, ruta_archivo in enumerate(archivos_a_validar):
            if self.stop_requested:
                app_logger.log("🛑 Re-auditoría detenida por usuario.")
                break
            
            if progress_callback:
                progress_callback((i + 1) / total)
            
            nombre_archivo_base = os.path.splitext(os.path.basename(ruta_archivo))[0]
            
            # Usar limpieza AGRESIVA para maximizar coincidencias
            nombre_limpio = self.limpiar_nombre_archivo_agresivo(nombre_archivo_base)
            palabras_archivo = set(nombre_limpio.split())
            
            # Buscar TODOS los matches posibles y elegir el mejor
            candidatos = []
            
            for persona in personas_lista:
                palabras_persona = set(persona["nombre_normalizado"].split())
                if not palabras_archivo or not palabras_persona:
                    continue
                
                similitud = self.calcular_similitud(palabras_archivo, palabras_persona)
                
                # Solo considerar como candidato si supera el umbral
                if similitud >= match_threshold:
                    candidatos.append({
                        'persona': persona,
                        'similitud': similitud
                    })
            
            # Elegir el MEJOR candidato (mayor similitud)
            mejor_match = None
            max_similitud = 0
            
            if candidatos:
                # Ordenar por similitud descendente
                candidatos.sort(key=lambda x: x['similitud'], reverse=True)
                mejor_candidato = candidatos[0]
                mejor_match = mejor_candidato['persona']
                max_similitud = mejor_candidato['similitud']
            
            # DECISIÓN DE REORGANIZACIÓN
            if mejor_match and max_similitud >= match_threshold:
                # COINCIDE CON NÓMINA
                rut = mejor_match["rut"]
                archivos_esperados = mejor_match["archivos_esperados"]
                
                # Verificar cuántos archivos ya tiene este RUT
                if rut not in archivos_por_rut:
                    archivos_por_rut[rut] = []
                
                archivos_actuales_rut = len(archivos_por_rut[rut])
                
                # Verificar si ya está en la carpeta correcta
                letra = self.obtener_letra_carpeta(mejor_match["primer_apellido"])
                carpeta_correcta = os.path.join(dest_dir, letra) if letra else ruta_no_listados
                carpeta_actual = os.path.dirname(ruta_archivo)
                
                # Verificar si excede el límite de archivos esperados
                if archivos_actuales_rut >= archivos_esperados:
                    # Ya se alcanzó el límite para este RUT
                    if os.path.normpath(carpeta_actual) != os.path.normpath(ruta_no_listados):
                        try:
                            nueva_ruta = os.path.join(ruta_no_listados, os.path.basename(ruta_archivo))
                            if not os.path.exists(nueva_ruta):
                                shutil.move(ruta_archivo, nueva_ruta)
                                stats["reorganizados"] += 1
                                app_logger.log(f"⚠️ Excede límite ({archivos_actuales_rut}/{archivos_esperados}): {mejor_match['nombre_final_archivo']} (RUT: {rut})")
                        except Exception as e:
                            app_logger.log(f"Error moviendo archivo extra: {e}", "ERROR")
                    stats["validados"] += 1
                else:
                    # Aún dentro del límite, procesar normalmente
                    if os.path.normpath(carpeta_actual) != os.path.normpath(carpeta_correcta):
                        # Está en carpeta incorrecta, reorganizar
                        nombre_destino = mejor_match["nombre_final_archivo"]
                        exito, err = self.mover_archivo_seguro(ruta_archivo, carpeta_correcta, nombre_destino)
                        if exito:
                            stats["reorganizados"] += 1
                            archivos_por_rut[rut].append(ruta_archivo)
                            app_logger.log(f"REORGANIZADO [{archivos_actuales_rut+1}/{archivos_esperados}]: {nombre_destino} (sim: {int(max_similitud*100)}%)")
                        else:
                            app_logger.log(f"Error reorganizando: {err}", "ERROR")
                    else:
                        # Está en la carpeta correcta
                        stats["validados"] += 1
                        archivos_por_rut[rut].append(ruta_archivo)
                        if archivos_actuales_rut + 1 == archivos_esperados:
                            app_logger.log(f"✓ Validado [{archivos_actuales_rut+1}/{archivos_esperados}]: {mejor_match['nombre_final_archivo']}")
                    
                    # Actualizar Excel solo si no estaba encontrado
                    if not mejor_match["encontrado"]:
                        mejor_match["encontrado"] = True
                        self.actualizar_estado_excel(excel_path, mejor_match["index"], "Encontrado")
                        
            else:
                # NO COINCIDE CON NÓMINA -> Mover a NO LISTADOS
                if os.path.normpath(os.path.dirname(ruta_archivo)) != os.path.normpath(ruta_no_listados):
                    try:
                        nueva_ruta = os.path.join(ruta_no_listados, os.path.basename(ruta_archivo))
                        contador = 1
                        while os.path.exists(nueva_ruta):
                            nombre_base, ext = os.path.splitext(os.path.basename(ruta_archivo))
                            nueva_ruta = os.path.join(ruta_no_listados, f"{nombre_base}_({contador}){ext}")
                            contador += 1
                        shutil.move(ruta_archivo, nueva_ruta)
                        stats["reorganizados"] += 1
                        stats["no_listados"] += 1
                        app_logger.log(f"📤 Movido a NO LISTADOS (sim: {int(max_similitud*100) if max_similitud > 0 else 0}%): {os.path.basename(ruta_archivo)}")
                    except Exception as e:
                        app_logger.log(f"Error moviendo a NO LISTADOS: {e}", "ERROR")
                else:
                    stats["no_listados"] += 1
                    stats["validados"] += 1
        
        app_logger.log(f"OK: RE-AUDITORÍA COMPLETA: Total={stats['total']}, Validados={stats['validados']}, Reorganizados={stats['reorganizados']}, NO LISTADOS={stats['no_listados']}")
        return stats

    # ============= MÉTODOS PARA SUBSANACIÓN MANUAL =============
    
    def cargar_personas_desde_excel(self, excel_path):
        """Carga la lista de personas del Excel para uso externo (UI)"""
        personas, _ = self.procesar_nomina_excel(excel_path)
        return personas if personas else []
    
    def buscar_coincidencias_flexibles(self, nombre_archivo, umbral=0.5):
        """
        Busca coincidencias con un umbral personalizado.
        Retorna lista de tuplas: (persona_dict, similitud)
        """
        excel_path = app_config.get("excel_path")
        if not excel_path or not os.path.exists(excel_path):
            return []
        
        personas = self.cargar_personas_desde_excel(excel_path)
        if not personas:
            return []
        
        nombre_norm = self.normalizar_nombre(nombre_archivo)
        palabras_archivo = set(nombre_norm.split())
        
        resultados = []
        for persona in personas:
            palabras_persona = set(persona["nombre_normalizado"].split())
            if not palabras_archivo or not palabras_persona:
                continue
            
            similitud = self.calcular_similitud(palabras_archivo, palabras_persona)
            
            if similitud >= umbral:
                resultados.append((persona, similitud))
        
        # Ordenar por similitud descendente
        resultados.sort(key=lambda x: x[1], reverse=True)
        return resultados
    
    def asignar_manualmente(self, ruta_archivo, persona_dict):
        """
        Asigna manualmente un archivo a una persona.
        Retorna (exito: bool, mensaje: str)
        """
        dest_dir = app_config.get("dest_dir")
        excel_path = app_config.get("excel_path")
        
        if not all([dest_dir, excel_path, os.path.exists(ruta_archivo)]):
            return False, "Configuración incompleta o archivo no existe"
        
        try:
            # Determinar carpeta destino
            letra = self.obtener_letra_carpeta(persona_dict["primer_apellido"])
            if letra:
                carpeta_destino = os.path.join(dest_dir, letra)
            else:
                carpeta_destino = os.path.join(dest_dir, "NO LISTADOS EN NOMINA")
            
            # Renombrar al formato estándar
            nuevo_nombre = persona_dict["nombre_final_archivo"]
            
            # Mover y renombrar
            exito, err = self.mover_archivo_seguro(ruta_archivo, carpeta_destino, nuevo_nombre)
            
            if not exito:
                return False, f"Error moviendo archivo: {err}"
            
            # Actualizar Excel
            if self.actualizar_estado_excel(excel_path, persona_dict["index"], "Encontrado"):
                return True, f"Asignado a {nuevo_nombre}"
            else:
                return True, f"Archivo movido pero Excel no se pudo actualizar (podría estar abierto)"
                
        except Exception as e:
            return False, f"Error: {e}"
    
    def subsanar_automatico(self, progress_callback=None):
        """
        Subsana automáticamente archivos de NO LISTADOS con limpieza agresiva.
        Umbral fijo: 80%
        """
        dest_dir = app_config.get("dest_dir")
        excel_path = app_config.get("excel_path")
        
        if not all([dest_dir, excel_path]):
            app_logger.log("ERROR: Configuración incompleta", "ERROR")
            return {"procesados": 0, "asignados": 0, "sin_match": 0}
        
        ruta_no_listados = os.path.join(dest_dir, "NO LISTADOS EN NOMINA")
        
        if not os.path.exists(ruta_no_listados):
            app_logger.log("No existe carpeta NO LISTADOS", "WARNING")
            return {"procesados": 0, "asignados": 0, "sin_match": 0}
        
        # Cargar personas del Excel
        personas = self.cargar_personas_desde_excel(excel_path)
        if not personas:
            return {"procesados": 0, "asignados": 0, "sin_match": 0}
        
        # Escanear archivos
        archivos = []
        for archivo in os.listdir(ruta_no_listados):
            ruta_completa = os.path.join(ruta_no_listados, archivo)
            if os.path.isfile(ruta_completa):
                archivos.append(ruta_completa)
        
        total = len(archivos)
        stats = {"procesados": 0, "asignados": 0, "sin_match": 0}
        
        app_logger.log(f"🔧 Subsanación automática: {total} archivos")
        
        for i, ruta_archivo in enumerate(archivos):
            if progress_callback:
                progress_callback((i + 1) / total if total > 0 else 1)
            
            nombre_archivo = os.path.basename(ruta_archivo)
            nombre_sin_ext = os.path.splitext(nombre_archivo)[0]
            
            # LIMPIEZA AGRESIVA
            nombre_limpio = self.limpiar_nombre_archivo_agresivo(nombre_sin_ext)
            palabras_archivo = set(nombre_limpio.split())
            
            mejor_match = None
            max_similitud = 0
            
            # Buscar coincidencia
            for persona in personas:
                palabras_persona = set(persona["nombre_normalizado"].split())
                if not palabras_archivo or not palabras_persona:
                    continue
                
                similitud = self.calcular_similitud(palabras_archivo, palabras_persona)
                
                if similitud > max_similitud:
                    max_similitud = similitud
                    mejor_match = persona
            
            stats["procesados"] += 1
            
            # Asignar si cumple umbral 80%
            if mejor_match and max_similitud >= 0.80:
                exito, mensaje = self.asignar_manualmente(ruta_archivo, mejor_match)
                if exito:
                    stats["asignados"] += 1
                    app_logger.log(f"OK: Auto-asignado ({max_similitud:.0%}): {mejor_match['nombre_final_archivo']}")
                else:
                    app_logger.log(f"ERROR: Error auto-asignando: {mensaje}", "ERROR")
                    stats["sin_match"] += 1
            else:
                stats["sin_match"] += 1
        
        app_logger.log(f"=== Subsanación: {stats['asignados']} asignados, {stats['sin_match']} sin match ===")
        return stats
    
    def generar_resumen_auditoria(self):
        """
        Genera un resumen de auditoría basado en el Excel y carpetas físicas.
        Retorna dict con estadísticas expandidas.
        """
        excel_path = app_config.get("excel_path")
        dest_dir = app_config.get("dest_dir")
        
        if not excel_path or not os.path.exists(excel_path):
            return None
        
        try:
            df = pd.read_excel(excel_path, engine='openpyxl')
            
            # Incidencias OCR: contar las que tienen "ALERTA" o "PENDIENTE" (REVISIÓN PENDIENTE:)
            incidencias_ocr = 0
            if 'REVISION_OCR' in df.columns:
                # Usar una búsqueda más flexible para capturar tanto 'ALERTA:' como 'REVISIÓN PENDIENTE:'
                mask_ocr = df['REVISION_OCR'].astype(str).str.contains('ALERTA|PENDIENTE', case=False, na=False)
                incidencias_ocr = mask_ocr.sum()
            
            total_registros = len(df)
            
            # Estadísticas por ESTADO (más robusto)
            if 'ESTADO' in df.columns:
                # Normalizar estados para conteo
                estados_serie = df['ESTADO'].astype(str).str.strip().str.lower()
                
                encontrados = (estados_serie == 'encontrado').sum()
                # Considerar 'no encontrado', 'nan', '', 'none', 'null' como No Encontrado
                mask_no_enc = estados_serie.isin(['no encontrado', 'nan', '', 'none', 'null'])
                no_encontrados = mask_no_enc.sum()
                
                # Otros estados: registros que tienen algo escrito que no es ninguna de las anteriores
                otros_estados = total_registros - encontrados - no_encontrados
            else:
                encontrados = 0
                no_encontrados = total_registros
                otros_estados = 0
            
            # --- NUEVAS ESTADÍSTICAS: Análisis por Carpetas A-Z ---
            archivos_por_letra = {}
            personas_por_letra = {}
            
            # Carpetas especiales
            archivos_no_listados = 0
            archivos_duplicados = 0
            archivos_datos_sensibles = 0
            archivos_ocr_filtrados = 0
            
            if dest_dir and os.path.exists(dest_dir):
                # Contar archivos por letra en carpetas
                for letra in "ABCDEFGHIJKLMNOPQRSTUVWXYZ":
                    carpeta_letra = os.path.join(dest_dir, letra)
                    if os.path.exists(carpeta_letra) and os.path.isdir(carpeta_letra):
                        # Contar archivos PDF en la carpeta
                        archivos = [f for f in os.listdir(carpeta_letra) if f.lower().endswith('.pdf')]
                        archivos_por_letra[letra] = len(archivos)
                        
                        # Contar personas del Excel que pertenecen a esta letra
                        mapping = obtener_columnas_mapeadas(df)
                        col_ape = mapping.get('apellidos') or mapping.get('paterno')
                        if col_ape and col_ape in df.columns:
                            personas_letra = df[df[col_ape].astype(str).str.upper().str.strip().str[0] == letra]
                            personas_por_letra[letra] = len(personas_letra)
                        else:
                            personas_por_letra[letra] = 0
                    else:
                        archivos_por_letra[letra] = 0
                        personas_por_letra[letra] = 0
                
                # Buscar carpeta NO LISTADOS EN NOMINA (nombre exacto del sistema)
                carpeta_no_listados = os.path.join(dest_dir, "NO LISTADOS EN NOMINA")
                if os.path.exists(carpeta_no_listados) and os.path.isdir(carpeta_no_listados):
                    archivos_nl = [f for f in os.listdir(carpeta_no_listados) if f.lower().endswith('.pdf')]
                    archivos_no_listados = len(archivos_nl)
                
                # Buscar carpeta DUPLICADOS
                carpeta_duplicados = os.path.join(dest_dir, "DUPLICADOS")
                if os.path.exists(carpeta_duplicados) and os.path.isdir(carpeta_duplicados):
                    archivos_dup = [f for f in os.listdir(carpeta_duplicados) if f.lower().endswith('.pdf')]
                    archivos_duplicados = len(archivos_dup)
                
                # Buscar carpeta ALERTA_DATOS_SENSIBLES (recursivo)
                carpeta_sensibles = os.path.join(dest_dir, "ALERTA_DATOS_SENSIBLES")
                if os.path.exists(carpeta_sensibles) and os.path.isdir(carpeta_sensibles):
                    for root, dirs, files in os.walk(carpeta_sensibles):
                        archivos_pdf = [f for f in files if f.lower().endswith('.pdf')]
                        archivos_datos_sensibles += len(archivos_pdf)
                
                # Buscar carpetas de OCR filtrado (NO_OCTUBRE_ETC, NO_NOVIEMBRE_ETC, etc.)
                for item in os.listdir(dest_dir):
                    item_path = os.path.join(dest_dir, item)
                    # Detectar carpetas que empiezan con NO_ o que contienen la palabra del mes
                    # pero NO son las de la nómina normal
                    if os.path.isdir(item_path):
                        item_upper = item.upper()
                        if item_upper.startswith("NO_") or "FILTRO" in item_upper:
                            for root, dirs, files in os.walk(item_path):
                                archivos_pdf = [f for f in files if f.lower().endswith('.pdf')]
                                archivos_ocr_filtrados += len(archivos_pdf)
            
            return {
                "total": total_registros,
                "encontrados": int(encontrados),
                "no_encontrados": int(no_encontrados),
                "otros_estados": int(otros_estados),
                "incidencias_ocr": int(incidencias_ocr),
                # Nuevas estadísticas
                "archivos_por_letra": archivos_por_letra,
                "personas_por_letra": personas_por_letra,
                "archivos_no_listados": archivos_no_listados,
                "archivos_duplicados": archivos_duplicados,
                "archivos_datos_sensibles": archivos_datos_sensibles,
                "archivos_ocr_filtrados": archivos_ocr_filtrados
            }
        except Exception as e:
            app_logger.log(f"Error generando resumen: {e}", "ERROR")
            return None
    
    def limpiar_nombres_con_ocr(self, progress_callback=None):
        """
        Procesa archivos NO LISTADOS usando OCR para extraer nombres completos.
        Retorna lista de sugerencias: [(ruta_archivo, nombre_actual, nombre_sugerido, confianza)]
        """
        dest_dir = app_config.get("dest_dir")
        if not dest_dir or not os.path.exists(dest_dir):
            app_logger.log("ERROR: No hay carpeta destino configurada", "ERROR")
            return []
        
        # Buscar carpeta NO LISTADOS
        no_listados_folders = ["NO LISTADOS EN NOMINA", "NO LISTADOS", "NO_LISTADOS", "NOLISTADOS", "SIN ASIGNAR"]
        carpeta_no_listados = None
        
        for folder_name in no_listados_folders:
            carpeta_test = os.path.join(dest_dir, folder_name)
            if os.path.exists(carpeta_test) and os.path.isdir(carpeta_test):
                carpeta_no_listados = carpeta_test
                break
        
        if not carpeta_no_listados:
            app_logger.log("ℹ️ No se encontró carpeta NO LISTADOS", "INFO")
            return []
        
        # Obtener todos los archivos PDF
        archivos_pdf = []
        for root, dirs, files in os.walk(carpeta_no_listados):
            for file in files:
                if file.lower().endswith('.pdf'):
                    archivos_pdf.append(os.path.join(root, file))
        
        if not archivos_pdf:
            app_logger.log("ℹ️ No hay archivos PDF en NO LISTADOS", "INFO")
            return []
        
        app_logger.log(f"🔍 Analizando {len(archivos_pdf)} archivos con OCR...")
        
        sugerencias = []
        total = len(archivos_pdf)
        
        # Importar OCR service para extraer texto
        from src.logic.ocr import ocr_service
        
        for i, archivo_path in enumerate(archivos_pdf):
            if self.stop_requested:
                break
            
            if progress_callback:
                progress_callback((i + 1) / total)
            
            try:
                # Extraer nombre sugerido usando OCR
                nombre_sugerido, confianza = ocr_service.extraer_nombre_completo(archivo_path)
                
                if nombre_sugerido:
                    nombre_actual = os.path.basename(archivo_path)
                    nombre_actual_sin_ext = os.path.splitext(nombre_actual)[0]
                    
                    # VALIDACIÓN: El nombre sugerido debe tener al menos 25% similitud con el original
                    # Esto evita renombrados completamente erróneos
                    palabras_original = set(self.limpiar_nombre_archivo_agresivo(nombre_actual_sin_ext).split())
                    palabras_sugerido = set(self.limpiar_nombre_archivo_agresivo(nombre_sugerido).split())
                    
                    if palabras_original and palabras_sugerido:
                        comunes = palabras_original.intersection(palabras_sugerido)
                        similitud_con_original = len(comunes) / len(palabras_original) if palabras_original else 0
                        
                        # Solo agregar si tiene al menos 25% de similitud
                        if similitud_con_original >= 0.25:
                            sugerencias.append({
                                'ruta': archivo_path,
                                'nombre_actual': nombre_actual,
                                'nombre_sugerido': nombre_sugerido,
                                'confianza': confianza,
                                'similitud_original': int(similitud_con_original * 100)
                            })
                            app_logger.log(f"✓ {nombre_actual} → {nombre_sugerido} ({confianza}%, sim: {int(similitud_con_original*100)}%)")
                        else:
                            app_logger.log(f"⚠️ Descartado (similitud {int(similitud_con_original*100)}% < 25%): {nombre_actual} → {nombre_sugerido}")
                    else:
                        # Si no hay palabras para comparar, agregar de todos modos
                        sugerencias.append({
                            'ruta': archivo_path,
                            'nombre_actual': nombre_actual,
                            'nombre_sugerido': nombre_sugerido,
                            'confianza': confianza,
                            'similitud_original': 0
                        })
                        app_logger.log(f"✓ {nombre_actual} → {nombre_sugerido} ({confianza}%)")
                else:
                    app_logger.log(f"⚠️ No se pudo extraer nombre de: {os.path.basename(archivo_path)}")
                    
            except Exception as e:
                app_logger.log(f"❌ Error procesando {os.path.basename(archivo_path)}: {e}", "ERROR")
        
        app_logger.log(f"✅ Análisis completado: {len(sugerencias)} sugerencias generadas")
        return sugerencias
    
    def aplicar_renombrado(self, sugerencia_dict):
        """
        Aplica un renombrado de archivo basado en una sugerencia.
        Retorna (éxito: bool, mensaje: str)
        """
        try:
            ruta_original = sugerencia_dict['ruta']
            nombre_sugerido = sugerencia_dict['nombre_sugerido']
            
            # Asegurarse de que tenga extensión .pdf
            if not nombre_sugerido.lower().endswith('.pdf'):
                nombre_sugerido += '.pdf'
            
            # Normalizar nombre
            nombre_sugerido = self.normalizar_nombre(nombre_sugerido)
            
            # Nueva ruta en la misma carpeta
            carpeta_padre = os.path.dirname(ruta_original)
            nueva_ruta = os.path.join(carpeta_padre, nombre_sugerido)
            
            # Manejar colisiones
            contador = 1
            ruta_final = nueva_ruta
            while os.path.exists(ruta_final):
                nombre_base, ext = os.path.splitext(nombre_sugerido)
                ruta_final = os.path.join(carpeta_padre, f"{nombre_base} ({contador}){ext}")
                contador += 1
            
            # Renombrar archivo
            os.rename(ruta_original, ruta_final)
            
            # LOG MEJORADO: Incluir ruta completa para que sea clickeable
            nombre_final = os.path.basename(ruta_final)
            app_logger.log(f"📝 Renombrado: {os.path.basename(ruta_original)} → {nombre_final}")
            app_logger.log(f"   📂 Ruta: {ruta_final}")  # Ruta completa para ser clickeable
            
            return True, f"Archivo renombrado exitosamente a: {nombre_final}"
            
        except Exception as e:
            error_msg = f"Error al renombrar: {e}"
            app_logger.log(f"❌ {error_msg}", "ERROR")
            return False, error_msg

organizer_service = PayrollOrganizer()