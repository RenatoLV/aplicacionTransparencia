import unicodedata
from src.utils.config import app_config

def normalizar_columna(col):
    norm = str(col).strip().upper()
    nfkd_form = unicodedata.normalize('NFKD', norm)
    return "".join([c for c in nfkd_form if not unicodedata.combining(c)])

def detectar_columnas(df_columns):
    cols = {normalizar_columna(c): c for c in df_columns}
    
    # RUT
    rut_col = None
    for possible in ['RUT', 'R.U.T.', 'R.U.T']:
        if possible in cols:
            rut_col = cols[possible]
            break
    if not rut_col:
        for norm_col, orig_col in cols.items():
            if 'RUT' in norm_col:
                rut_col = orig_col
                break
                
    # Surnames (Paterno + Materno or combined)
    paterno_col = None
    materno_col = None
    for possible in ['APELLIDO PATERNO', 'APELLIDO_PATERNO', 'PATERNO', 'PRIMER APELLIDO']:
        if possible in cols:
            paterno_col = cols[possible]
            break
    for possible in ['APELLIDO MATERNO', 'APELLIDO_MATERNO', 'MATERNO', 'SEGUNDO APELLIDO']:
        if possible in cols:
            materno_col = cols[possible]
            break
            
    apellidos_col = None
    if not (paterno_col and materno_col):
        for possible in ['APELLIDOS', 'APELLIDO', 'SURNAMES', 'SURNAME']:
            if possible in cols:
                apellidos_col = cols[possible]
                break
                
    # Names
    nombres_col = None
    if paterno_col or materno_col:
        for possible in ['NOMBRE COMPLETO', 'NOMBRE_COMPLETO', 'NOMBRES', 'NOMBRE', 'NAMES', 'NAME']:
            if possible in cols:
                nombres_col = cols[possible]
                break
    else:
        for possible in ['NOMBRES', 'NOMBRE', 'NAMES', 'NAME']:
            if possible in cols:
                nombres_col = cols[possible]
                break
                
    return {
        'rut': rut_col,
        'apellidos': apellidos_col,
        'paterno': paterno_col,
        'materno': materno_col,
        'nombres': nombres_col
    }

def obtener_columnas_mapeadas(df):
    # Try reading from config first
    cfg_rut = app_config.get("col_rut")
    cfg_apellidos = app_config.get("col_apellidos")
    cfg_paterno = app_config.get("col_paterno")
    cfg_materno = app_config.get("col_materno")
    cfg_nombres = app_config.get("col_nombres")
    
    # Verify if they are set and exist in df.columns
    mapped = {}
    valid = True
    
    # RUT is required
    if cfg_rut and cfg_rut in df.columns:
        mapped['rut'] = cfg_rut
    else:
        valid = False
        
    if cfg_nombres and cfg_nombres in df.columns:
        mapped['nombres'] = cfg_nombres
    else:
        valid = False
        
    # We need either combined surnames or split surnames
    if cfg_apellidos and cfg_apellidos in df.columns:
        mapped['apellidos'] = cfg_apellidos
        mapped['paterno'] = None
        mapped['materno'] = None
    elif cfg_paterno and cfg_paterno in df.columns and cfg_materno and cfg_materno in df.columns:
        mapped['apellidos'] = None
        mapped['paterno'] = cfg_paterno
        mapped['materno'] = cfg_materno
    else:
        valid = False
        
    if valid:
        return mapped
        
    # If not valid, auto-detect
    auto_mapped = detectar_columnas(df.columns)
    
    # Store auto-detected in config if they are valid
    if auto_mapped['rut'] and auto_mapped['nombres'] and (auto_mapped['apellidos'] or (auto_mapped['paterno'] and auto_mapped['materno'])):
        app_config.set("col_rut", auto_mapped['rut'])
        app_config.set("col_apellidos", auto_mapped['apellidos'] or "")
        app_config.set("col_paterno", auto_mapped['paterno'] or "")
        app_config.set("col_materno", auto_mapped['materno'] or "")
        app_config.set("col_nombres", auto_mapped['nombres'])
        
    return auto_mapped
