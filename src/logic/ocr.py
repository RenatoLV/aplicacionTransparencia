import os
import shutil
import re
import numpy as np
import pandas as pd
import threading
import time
from pathlib import Path
from functools import partial
from concurrent.futures import ThreadPoolExecutor
from pdf2image import convert_from_bytes
import pytesseract
from PIL import Image
import cv2
import fitz  # PyMuPDF - Para extraer texto digital (capa de texto real del PDF)
from src.utils.logger import app_logger
from src.utils.config import app_config
import difflib

Image.MAX_IMAGE_PIXELS = None 

class OCRProcessor:
    def __init__(self):
        self.stop_requested = False
        self.patron_rut = re.compile(r'\b\d{1,2}[\.\s]?\d{3}[\.\s]?\d{3}[-][\dkK]\b')
        self.patron_fecha = re.compile(r'\b(?:\d{1,2}[-/]\d{1,2}[-/](\d{4})|(\d{4})[-/]\d{1,2}[-/]\d{1,2})\b')
        # Patrón teléfonos chilenos: +56 9 XXXX XXXX, 09XXXXXXXX, 2XXXXXXX, etc.
        self.patron_telefono = re.compile(
            r'(?:\+?56[\s\-]?)?(?:9[\s\-]?\d{4}[\s\-]?\d{4}|[2-9]\d{7,8})'
        )
        # Patrón correos electrónicos estándar
        self.patron_email = re.compile(
            r'\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b'
        )
        # Patrón para Patentes Chilenas (DESHABILITADO por falsos positivos)
        # self.patron_patente = re.compile(r'\b([BCDFGHJKLMNPQRSTVWXYZ]{2}[-.\s]?[BCDFGHJKLMNPQRSTVWXYZ]{2}[-.\s]?\d{2}|[A-Z]{2}[-.\s]?\d{2}[-.\s]?\d{2})\b')
        # Candado para evitar que dos hilos escriban en el Excel al mismo tiempo
        self.excel_lock = threading.Lock()
        self.poppler_error_shown = False
        self.poppler_error_callback = None

    def es_fecha_nacimiento(self, text):
        """Retorna (encontrado, año, texto_original) para la primera fecha de nacimiento hallada."""
        for m in self.patron_fecha.finditer(text):
            year_str = m.group(1) if m.group(1) else m.group(2)
            if year_str:
                try:
                    year = int(year_str)
                    if 1900 <= year <= 2009:
                        return True, year, m.group(0)
                except:
                    continue
        return False, None, None

    def detectar_telefono(self, text):
        """Retorna (encontrado, texto_original) para el primer teléfono hallado."""
        m = self.patron_telefono.search(text)
        if m:
            valor = m.group(0).strip()
            # Filtro mínimo: descartar coincidencias demasiado cortas o que sean parte de un RUT
            if len(re.sub(r'\D', '', valor)) >= 8:
                return True, valor
        return False, None

    def detectar_email(self, text):
        """Retorna (encontrado, texto_original) para el primer correo hallado."""
        m = self.patron_email.search(text)
        if m:
            return True, m.group(0)
        return False, None

    def _extraer_texto_fitz(self, pdf_path, max_pages=3):
        """
        Extrae el texto DIGITAL (capa real) del PDF usando PyMuPDF (fitz).
        A diferencia del OCR, esto lee el texto que realmente está en el código del documento,
        incluyendo texto que puede estar oculto debajo de bloques negros de redacción fallida.
        """
        try:
            doc = fitz.open(str(pdf_path))
            texto_completo = ""
            paginas_a_leer = min(len(doc), max_pages)
            for i in range(paginas_a_leer):
                page = doc[i]
                texto_completo += page.get_text("text") + "\n"
            doc.close()
            return texto_completo
        except Exception as e:
            app_logger.log(f"Error fitz en {pdf_path.name}: {e}", "ERROR")
            return ""

    def _limpiar_texto_para_busqueda(self, text):
        """
        Limpia texto OCR para mejorar la precisión de búsqueda de keywords.
        Elimina puntuación, signos especiales, y normaliza espacios.
        Convierte 'ABRIL,' o 'ABRIL.' en 'ABRIL' limpio.
        """
        # Eliminar todo lo que NO sea letra, número o espacio
        limpio = re.sub(r'[^\w\s]', '', text)
        # Colapsar espacios múltiples y saltos de línea
        limpio = re.sub(r'\s+', ' ', limpio)
        return limpio.strip()

    def _detectar_bloques_negros(self, gray_image):
        """
        Detecta rectángulos negros grandes en una imagen (posibles redacciones).
        Retorna True si encuentra bloques con aspecto de redacción.
        """
        # Invertimos: los píxeles muy oscuros (< 30) se convierten en blancos
        _, black_mask = cv2.threshold(gray_image, 30, 255, cv2.THRESH_BINARY_INV)
        contours, _ = cv2.findContours(black_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        
        for cnt in contours:
            x, y, w, h = cv2.boundingRect(cnt)
            # Bloques de redacción típicos: rectangulares, proporción > 1.5
            if 40 < w < 600 and 10 < h < 60 and (w / h) > 1.5:
                return True
        return False

    def actualizar_excel(self, nombre_archivo_pdf, mensaje_alerta):
        """
        Busca la persona en el Excel basándose en el nombre del archivo y actualiza su estado.
        Se ejecuta de manera segura con un Lock y Reintentos.
        Registra el nombre completo de la persona junto con el mensaje de alerta.
        """
        excel_path = app_config.get("excel_path")
        if not excel_path or not os.path.exists(excel_path):
            return

        # El nombre del archivo ahora DEBERÍA ser "APELLIDOS NOMBRES.pdf" (sin numeros si es el principal)
        # o "APELLIDOS NOMBRES (1).pdf". Limpiamos el contador.
        nombre_base = os.path.splitext(nombre_archivo_pdf)[0]
        nombre_busqueda = re.sub(r'\s*\(\d+\)$', '', nombre_base).strip().upper()

        with self.excel_lock:
            # 1. Leer Excel para encontrar la fila
            try:
                df = pd.read_excel(excel_path, engine='openpyxl')
                
                # Asegurar que REVISION_OCR sea tratada como texto (evita errores float64)
                if 'REVISION_OCR' in df.columns:
                    df['REVISION_OCR'] = df['REVISION_OCR'].astype(str).replace(['nan', 'None'], '')
                else:
                    df['REVISION_OCR'] = ""

                from src.utils.columns import obtener_columnas_mapeadas
                mapping = obtener_columnas_mapeadas(df)
                col_apellidos = mapping.get('apellidos')
                col_paterno = mapping.get('paterno')
                col_materno = mapping.get('materno')
                col_nombres = mapping.get('nombres')

                if col_nombres and (col_apellidos or (col_paterno and col_materno)):
                    if col_apellidos:
                        apellidos_series = df[col_apellidos].astype(str).str.strip()
                    else:
                        apellidos_series = df[col_paterno].astype(str).str.strip() + " " + df[col_materno].astype(str).str.strip()
                    
                    df['TEMP_FULL_NAME'] = apellidos_series + " " + df[col_nombres].astype(str).str.strip()
                    df['TEMP_FULL_NAME'] = df['TEMP_FULL_NAME'].str.upper()

                    mask = df['TEMP_FULL_NAME'] == nombre_busqueda
                    
                    if mask.any():
                        # Obtener nombre completo de la persona encontrada para incluirlo en el registro
                        fila_persona = df[mask].iloc[0]
                        if col_apellidos:
                            apellidos_str = fila_persona.get(col_apellidos, '').strip()
                        else:
                            apellidos_str = f"{fila_persona.get(col_paterno, '').strip()} {fila_persona.get(col_materno, '').strip()}".strip()
                        
                        nombre_persona = f"{apellidos_str} {fila_persona.get(col_nombres, '').strip()}".strip()
                        
                        # Construir mensaje con nombre para trazabilidad completa
                        mensaje_con_nombre = f"[{nombre_persona}] {mensaje_alerta}" if nombre_persona else mensaje_alerta
                        
                        # Actualizamos memoria
                        df.loc[mask, 'REVISION_OCR'] = mensaje_con_nombre
                        df.drop(columns=['TEMP_FULL_NAME'], inplace=True)
                        
                        app_logger.log(f"📋 Excel actualizado: {nombre_persona} → {mensaje_alerta}")
                        
                        # 2. Intentar Guardar con Retries
                        max_retries = 3
                        for attempt in range(max_retries):
                            try:
                                df.to_excel(excel_path, index=False, engine='openpyxl')
                                break # Éxito
                            except PermissionError:
                                app_logger.log(f"⚠️ Excel bloqueado al actualizar OCR. Reintento {attempt+1}...", "WARNING")
                                time.sleep(1)
                            except Exception as e:
                                app_logger.log(f"❌ Error guardando Excel OCR: {e}", "ERROR")
                                break
                    else:
                        df.drop(columns=['TEMP_FULL_NAME'], inplace=True)
                else:
                    pass # Columnas requeridas no encontradas

            except Exception as e:
                app_logger.log(f"Error proceso actualizar Excel: {e}", "ERROR")

    def procesar_pdf(self, pdf_path, output_base_dir, poppler_path, mode, keyword_string=""):
        if self.stop_requested: return (pdf_path.name, "STOPPED")
        if not os.path.exists(pdf_path): return (pdf_path.name, "SKIP (No encontrado)")

        # Validar tamaño del archivo
        try:
            if os.path.getsize(pdf_path) == 0:
                return (pdf_path.name, "ERROR: Archivo vacío (0 bytes)")
        except Exception:
            return (pdf_path.name, "ERROR: No se pudo leer tamaño")

        try:
            with open(pdf_path, "rb") as f: pdf_bytes = f.read()

            # ============================================================
            # PASO 1: Extraer texto digital con PyMuPDF (fitz) - RÁPIDO
            # Lee la capa de texto real del PDF (incluye texto bajo bloques negros)
            # ============================================================
            texto_fitz = self._extraer_texto_fitz(pdf_path, max_pages=3)
            texto_fitz_upper = texto_fitz.upper()

            # ============================================================
            # PASO 2: OCR visual con Tesseract sobre primeras 3 páginas
            # Convierte imágenes a texto para PDFs escaneados
            # ============================================================
            images = convert_from_bytes(pdf_bytes, poppler_path=poppler_path, first_page=1, last_page=3)
            
            if not images: return (pdf_path.name, "ERROR: PDF vacío o corrupto")
            
            text_ocr_all = ""
            gray_first_page = None  # Para detección de bloques negros (solo primera página)

            for idx, img in enumerate(images):
                # Convertir PIL a OpenCV
                open_cv_image = np.array(img)
                open_cv_image = cv2.cvtColor(open_cv_image, cv2.COLOR_RGB2BGR)
                gray = cv2.cvtColor(open_cv_image, cv2.COLOR_BGR2GRAY)
                
                # Guardar la primera página en escala de grises para detección de bloques
                if idx == 0:
                    gray_first_page = gray
                
                # Pre-procesamiento: thresholding adaptivo
                thresh = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 11, 2)
                
                # OCR sobre imagen original Y procesada
                text_orig = pytesseract.image_to_string(img, lang='spa')
                text_proc = pytesseract.image_to_string(thresh, lang='spa')
                
                text_ocr_all += text_orig + "\n" + text_proc + "\n"

            # ============================================================
            # PASO 3: Combinar textos (fitz + OCR) para máxima cobertura
            # ============================================================
            text_combined = texto_fitz + "\n" + text_ocr_all
            text_upper = text_combined.upper()

            # ============================================================
            # MODO KEYWORD: Búsqueda inteligente con limpieza y fuzzy match
            # ============================================================
            if mode == "keyword":
                keywords = [k.strip().upper() for k in keyword_string.split(',') if k.strip()]
                
                # Limpiar texto: eliminar puntuación para evitar falsos negativos
                # "ABRIL," -> "ABRIL", "ABRIL." -> "ABRIL"
                text_limpio = self._limpiar_texto_para_busqueda(text_upper)
                
                match_found = False
                for k in keywords:
                    # FASE 1: Búsqueda regex exacta con límites de palabra (más rápida y precisa)
                    patron_keyword = re.compile(r'\b' + re.escape(k) + r'\b')
                    if patron_keyword.search(text_limpio):
                        match_found = True
                        break
                    
                    # FASE 2: También buscar en el texto fitz limpio
                    fitz_limpio = self._limpiar_texto_para_busqueda(texto_fitz_upper)
                    if patron_keyword.search(fitz_limpio):
                        match_found = True
                        break
                    
                    # FASE 3: Fuzzy matching para errores de OCR (A8RIL, ABR1L, etc.)
                    palabras_texto = text_limpio.split()
                    # Solo comparar con palabras de longitud similar para optimizar
                    palabras_similares = [p for p in palabras_texto if abs(len(p) - len(k)) <= 2]
                    matches = difflib.get_close_matches(k, palabras_similares, n=1, cutoff=0.8)
                    if matches:
                        app_logger.log(f"Fuzzy match: '{matches[0]}' ≈ '{k}'")
                        match_found = True
                        break

                if match_found:
                    return (pdf_path.name, "MATCH")
                else:
                    # Detectar QUÉ mes SÍ contiene el informe para informar correctamente
                    TODOS_LOS_MESES = [
                        "ENERO", "FEBRERO", "MARZO", "ABRIL", "MAYO", "JUNIO",
                        "JULIO", "AGOSTO", "SEPTIEMBRE", "OCTUBRE", "NOVIEMBRE", "DICIEMBRE"
                    ]
                    meses_encontrados = []
                    for mes in TODOS_LOS_MESES:
                        if mes not in keywords:  # Solo buscar meses que NO son el objetivo
                            patron_mes = re.compile(r'\b' + mes + r'\b')
                            if patron_mes.search(text_limpio) or patron_mes.search(
                                self._limpiar_texto_para_busqueda(texto_fitz_upper)
                            ):
                                meses_encontrados.append(mes)

                    meses_buscados = ", ".join(keywords)
                    if meses_encontrados:
                        meses_reales = ", ".join(meses_encontrados)
                        mensaje_movido = f"NO CONTIENE {meses_buscados} - CONTIENE {meses_reales}"
                    else:
                        mensaje_movido = f"NO CONTIENE {meses_buscados} - mes no identificado"

                    self._mover(pdf_path, output_base_dir)
                    self.actualizar_excel(pdf_path.name, mensaje_movido)
                    return (pdf_path.name, f"MOVIDO: {mensaje_movido}")

            # ============================================================
            # MODO SENSITIVE: RUT + Fecha Nac + Patente + Redacción Fallida
            # ============================================================
            elif mode == "sensitive":
                hallazgos = []

                # ── TIPO 1: DATOS EXPUESTOS VISUALMENTE (el OCR los lee directo, sin ningún tachado) ──

                # RUT expuesto
                m_rut_exp = self.patron_rut.search(text_combined)
                if m_rut_exp:
                    hallazgos.append(f"DATO EXPUESTO (RUT: '{m_rut_exp.group(0)}') - visible en el documento, no tachado")

                # Fecha de nacimiento expuesta
                es_nac, anio, texto_fecha = self.es_fecha_nacimiento(text_combined)
                if es_nac:
                    hallazgos.append(f"DATO EXPUESTO (FECHA NACIMIENTO: '{texto_fecha}' año {anio}) - dato sin tachar")

                # Teléfono expuesto
                tiene_tel, texto_tel = self.detectar_telefono(text_combined)
                if tiene_tel:
                    hallazgos.append(f"DATO EXPUESTO (TELÉFONO: '{texto_tel}') - visible en el documento, no tachado")

                # Correo electrónico expuesto
                tiene_email, texto_email = self.detectar_email(text_combined)
                if tiene_email:
                    hallazgos.append(f"DATO EXPUESTO (CORREO: '{texto_email}') - visible en el documento, no tachado")

                # match_pat_exp = self.patron_patente.search(text_upper)
                # if match_pat_exp:
                #     hallazgos.append(f"DATO EXPUESTO (PATENTE: '{match_pat_exp.group(0)}') - sin tachar")

                # ── TIPO 2: TACHADO FALLIDO (PyMuPDF lee texto bajo los bloques negros de Nitro) ──
                m_rut_fitz = self.patron_rut.search(texto_fitz)
                fitz_tiene_rut = bool(m_rut_fitz)
                fitz_tiene_fecha, fitz_anio, fitz_texto_fecha = self.es_fecha_nacimiento(texto_fitz)
                fitz_tiene_tel, fitz_texto_tel = self.detectar_telefono(texto_fitz)
                fitz_tiene_email, fitz_texto_email = self.detectar_email(texto_fitz)
                # match_pat_fitz = self.patron_patente.search(texto_fitz_upper)
                # fitz_tiene_patente = bool(match_pat_fitz)

                hay_bloques = self._detectar_bloques_negros(gray_first_page) if gray_first_page is not None else False

                if hay_bloques:
                    rut_exp_msg = f"DATO EXPUESTO (RUT: '{m_rut_exp.group(0)}') - visible en el documento, no tachado" if m_rut_exp else None

                    if fitz_tiene_rut:
                        if rut_exp_msg not in hallazgos:
                            hallazgos.append(f"TACHADO FALLIDO (RUT: '{m_rut_fitz.group(0)}') - recuperable digitalmente bajo bloque negro")

                    if fitz_tiene_fecha:
                        hallazgos.append(f"TACHADO FALLIDO (FECHA NACIMIENTO: '{fitz_texto_fecha}' año {fitz_anio}) - recuperable digitalmente bajo bloque negro")

                    if fitz_tiene_tel:
                        hallazgos.append(f"TACHADO FALLIDO (TELÉFONO: '{fitz_texto_tel}') - recuperable digitalmente bajo bloque negro")

                    if fitz_tiene_email:
                        hallazgos.append(f"TACHADO FALLIDO (CORREO: '{fitz_texto_email}') - recuperable digitalmente bajo bloque negro")

                    # if fitz_tiene_patente:
                    #     hallazgos.append(f"TACHADO FALLIDO (PATENTE: '{match_pat_fitz.group(0)}') - recuperable digitalmente bajo bloque negro")

                    # Si no hay datos sensibles bajo los bloques, el tachado es correcto
                    # (firmas, sellos u otros elementos administrativos tapados = comportamiento normal)

                if hallazgos:
                    etiqueta = " | ".join(hallazgos)
                    self._mover(pdf_path, output_base_dir)

                    # Actualizar Excel con descripción detallada y autoexplicativa
                    self.actualizar_excel(pdf_path.name, f"REVISIÓN PENDIENTE: {etiqueta}")

                    return (pdf_path.name, f"ALERTA ({pdf_path.parent.name}): {etiqueta}")
                else:
                    return (pdf_path.name, "LIMPIO")

            return (pdf_path.name, "SKIP")

        except Exception as e:
            error_msg = str(e)
            # Detectar error específico de Poppler
            if "Unable to get page count" in error_msg or "poppler" in error_msg.lower():
                # Notificar error de Poppler solo una vez por sesión
                if not self.poppler_error_shown and self.poppler_error_callback:
                    self.poppler_error_shown = True
                    self.poppler_error_callback()
            return (pdf_path.name, f"ERROR: {error_msg}")


    def verificar_mes_en_pdf(self, pdf_path, mes_keyword):
        """
        Verificación rápida: ¿contiene este PDF la keyword del mes indicado?
        Usa fitz (texto digital) primero para velocidad, luego OCR visual.
        Retorna True si el PDF pertenece a ese mes, False si no.
        """
        tesseract_cmd = app_config.get("tesseract_cmd")
        poppler_path = app_config.get("poppler_path")
        
        if not mes_keyword:
            return True  # Sin mes configurado, asumir que pertenece
        
        keyword = mes_keyword.strip().upper()
        
        try:
            # FASE 1: Texto digital con fitz (más rápido)
            texto_fitz = self._extraer_texto_fitz(pdf_path, max_pages=3)
            fitz_limpio = self._limpiar_texto_para_busqueda(texto_fitz.upper())
            patron = re.compile(r'\b' + re.escape(keyword) + r'\b')
            if patron.search(fitz_limpio):
                return True
            
            # FASE 2: OCR visual con Tesseract (más lento pero más completo)
            if not os.path.exists(tesseract_cmd) or not poppler_path:
                return False  # Sin Tesseract/Poppler, usar solo fitz
            
            pytesseract.pytesseract.tesseract_cmd = tesseract_cmd
            
            with open(pdf_path, "rb") as f:
                pdf_bytes = f.read()
            
            images = convert_from_bytes(pdf_bytes, poppler_path=poppler_path, first_page=1, last_page=2)
            if not images:
                return False
            
            for img in images:
                text_ocr = pytesseract.image_to_string(img, lang='spa')
                text_limpio = self._limpiar_texto_para_busqueda(text_ocr.upper())
                if patron.search(text_limpio):
                    return True
                # Fuzzy match para errores de OCR
                palabras = text_limpio.split()
                similares = [p for p in palabras if abs(len(p) - len(keyword)) <= 2]
                if difflib.get_close_matches(keyword, similares, n=1, cutoff=0.8):
                    return True
            
            return False
            
        except Exception as e:
            app_logger.log(f"⚠️ Error verificando mes en {pdf_path.name}: {e}", "WARNING")
            return False  # En caso de error, asumir que NO pertenece al mes (conservador)

    def _mover(self, pdf_path, base_dir):
        # Función helper interna para mover manteniendo estructura
        carpeta_padre = pdf_path.parent.name 
        destino_final = base_dir / carpeta_padre
        os.makedirs(destino_final, exist_ok=True)
        dest_path = destino_final / pdf_path.name
        self.mover_archivo_seguro(pdf_path, dest_path)

    def mover_archivo_seguro(self, origen, destino):
        if not os.path.exists(origen): return
        contador = 1
        base = destino
        while os.path.exists(destino):
            destino = base.parent / f"{base.stem}_({contador}){base.suffix}"
            contador += 1
        shutil.move(str(origen), str(destino))

    def run(self, progress_callback=None, mode="keyword", custom_keyword="OCTUBRE"):
        self.stop_requested = False
        base_dir = Path(app_config.get("dest_dir"))
        tesseract_cmd = app_config.get("tesseract_cmd")
        poppler_path = app_config.get("poppler_path")
        
        if not base_dir.exists() or not os.path.exists(tesseract_cmd):
            app_logger.log("❌ Error de configuración (Rutas)", "ERROR")
            return

        pytesseract.pytesseract.tesseract_cmd = tesseract_cmd
        
        if mode == "keyword":
            # Usar la primera keyword para nombrar la carpeta, o "FILTRO" si hay muchas
            main_key = custom_keyword.split(',')[0].strip().replace(' ', '_')
            if not main_key: main_key = "FILTRO"
            target_dir = base_dir / f"NO_{main_key}_ETC"
        else:
            target_dir = base_dir / "ALERTA_DATOS_SENSIBLES"

        app_logger.log(f"Iniciando OCR ({mode.upper()})...")
        all_pdfs = list(base_dir.rglob("*.pdf"))
        total = len(all_pdfs)
        
        if total == 0:
            app_logger.log("No hay PDFs.")
            return

        stats = {"movidos": 0, "limpios": 0, "errores": 0}

        # NOTA: Reducimos max_workers a 1 o 2 para evitar saturar la escritura del Excel,
        # aunque el Lock maneja la concurrencia, escribir en disco es lento.
        with ThreadPoolExecutor(max_workers=2) as executor:
            process_func = partial(self.procesar_pdf, output_base_dir=target_dir, poppler_path=poppler_path, mode=mode, keyword_string=custom_keyword)
            results = executor.map(process_func, all_pdfs)
            
            for i, (fname, status) in enumerate(results):
                if self.stop_requested: break
                current = i + 1
                if progress_callback: progress_callback(current/total)
                
                # Reportar progreso detallado en el log de actividad
                if "ALERTA" in status or "MOVIDO" in status:
                    stats["movidos"] += 1
                    app_logger.log(f"[{current}/{total}] ⚠️ {fname} -> {status}")
                elif "ERROR" in status:
                    stats["errores"] += 1
                    app_logger.log(f"[{current}/{total}] ❌ Error {fname}: {status}", "ERROR")
                else:
                    stats["limpios"] += 1
                    # Log de archivos limpios para que el usuario vea el avance constante
                    app_logger.log(f"[{current}/{total}] ✓ {fname}: {status}")

        app_logger.log(f"=== Fin: {stats['movidos']} Alertas/Movidos, {stats['limpios']} Limpios ===")

    def extraer_nombre_completo(self, pdf_path):
        """
        Extrae el nombre completo de una persona desde un PDF usando OCR.
        Retorna: (nombre_sugerido: str, confianza: int) o (None, 0) si no se puede extraer
        """
        tesseract_cmd = app_config.get("tesseract_cmd")
        poppler_path = app_config.get("poppler_path")
        
        if not os.path.exists(tesseract_cmd):
            return None, 0
        
        pytesseract.pytesseract.tesseract_cmd = tesseract_cmd
        
        try:
            # Leer PDF y convertir primera página a imagen
            with open(pdf_path, "rb") as f:
                pdf_bytes = f.read()
            
            images = convert_from_bytes(pdf_bytes, poppler_path=poppler_path, first_page=1, last_page=1)
            
            if not images:
                return None, 0
            
            # Extraer texto de la imagen
            image = images[0]
            text = pytesseract.image_to_string(image, lang='spa')
            
            # Buscar patrones de nombre completo
            # Patrones comunes: "Nombre: APELLIDOS NOMBRES", "Trabajador: APELLIDOS NOMBRES", etc.
            lines = text.split('\n')
            
            nombre_candidato = None
            confianza = 0
            
            # Patrones a buscar (palabras clave que suelen preceder al nombre)
            keywords = ['NOMBRE', 'TRABAJADOR', 'EMPLEADO', 'FUNCIONARIO', 'APELLIDOS', 'NOMBRES']
            
            for i, line in enumerate(lines[:15]):  # Solo primeras 15 líneas
                line_upper = line.upper().strip()
                
                # Buscar líneas que contengan palabras clave
                for keyword in keywords:
                    if keyword in line_upper:
                        # Intentar extraer el nombre de la misma línea primero
                        # Formato: "Nombre: JUAN PEREZ GOMEZ"
                        if ':' in line:
                            partes = line.split(':', 1)
                            if len(partes) == 2:
                                posible_nombre = partes[1].strip()
                                if self._validar_nombre(posible_nombre):
                                    nombre_candidato = posible_nombre
                                    confianza = 85
                                    break
                        
                        # Si no está en la misma línea, revisar la siguiente
                        if i + 1 < len(lines):
                            posible_nombre = lines[i + 1].strip()
                            if self._validar_nombre(posible_nombre):
                                nombre_candidato = posible_nombre
                                confianza = 75
                                break
                
                if nombre_candidato:
                    break
            
            # Si no encontramos con keywords, buscar líneas que parezcan nombres completos
            if not nombre_candidato:
                for line in lines[:20]:
                    line_clean = line.strip()
                    if self._validar_nombre(line_clean, estricto=True):
                        nombre_candidato = line_clean
                        confianza = 60
                        break
            
            if nombre_candidato:
                # Limpiar y normalizar nombre
                nombre_limpio = re.sub(r'\s+', ' ', nombre_candidato).strip()
                # Capitalizar correctamente
                nombre_limpio = nombre_limpio.upper()
                return nombre_limpio, confianza
            
            return None, 0
            
        except Exception as e:
            app_logger.log(f"Error extrayendo nombre de {os.path.basename(pdf_path)}: {e}", "ERROR")
            return None, 0
    
    def _validar_nombre(self, texto, estricto=False):
        """
        Valida si un texto parece ser un nombre completo.
        Si estricto=True, requiere al menos 3 palabras (2 apellidos + 1 nombre)
        """
        if not texto or len(texto) < 5:
            return False
        
        # Remover caracteres no alfabéticos excepto espacios
        texto_limpio = re.sub(r'[^A-Za-zÁÉÍÓÚáéíóúÑñ\s]', '', texto)
        palabras = texto_limpio.split()
        
        # Debe tener al menos 2 palabras (o 3 si es estricto)
        min_palabras = 3 if estricto else 2
        if len(palabras) < min_palabras:
            return False
        
        # Cada palabra debe tener al menos 2 caracteres
        if any(len(p) < 2 for p in palabras):
            return False
        
        # No debe ser demasiado larga (máximo 100 caracteres)
        if len(texto_limpio) > 100:
            return False
        
        # Debe ser mayormente letras
        letras = sum(c.isalpha() for c in texto)
        if letras / len(texto) < 0.7:
            return False
        
        return True

    def stop(self):
        self.stop_requested = True

ocr_service = OCRProcessor()