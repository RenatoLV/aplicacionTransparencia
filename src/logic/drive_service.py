import os
import pickle
from google_auth_oauthlib.flow import InstalledAppFlow
from google.auth.transport.requests import Request
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload
from src.utils.logger import app_logger
from src.utils.config import app_config

class DriveService:
    def __init__(self):
        self.SCOPES = ['https://www.googleapis.com/auth/drive']
        self.creds = None
        self.service = None
        self.stop_requested = False

    def authenticate(self):
        """Maneja el login y guarda el token.json"""
        from src.utils.config import BASE_DIR
        token_path = os.path.join(BASE_DIR, 'token.json')
        creds_path = os.path.join(BASE_DIR, 'credentials.json')

        try:
            # Cargar token si existe
            if os.path.exists(token_path):
                with open(token_path, 'rb') as token:
                    self.creds = pickle.load(token)

            # Si no hay credenciales válidas, loguear
            if not self.creds or not self.creds.valid:
                if self.creds and self.creds.expired and self.creds.refresh_token:
                    self.creds.refresh(Request())
                else:
                    if not os.path.exists(creds_path):
                        app_logger.log(f"❌ Falta el archivo credentials.json en la raíz: {creds_path}", "ERROR")
                        return False
                    
                    flow = InstalledAppFlow.from_client_secrets_file(
                        creds_path, self.SCOPES)
                    self.creds = flow.run_local_server(port=0)

                # Guardar token para la próxima
                with open(token_path, 'wb') as token:
                    pickle.dump(self.creds, token)
            
            self.service = build('drive', 'v3', credentials=self.creds)
            app_logger.log("✅ Conexión a Google Drive exitosa.")
            return True

        except Exception as e:
            app_logger.log(f"❌ Error de autenticación: {e}", "ERROR")
            return False

    def get_or_create_folder(self, folder_name, parent_id=None):
        """Busca una carpeta, si no existe la crea. Retorna su ID."""
        query = f"name='{folder_name}' and mimeType='application/vnd.google-apps.folder' and trashed=false"
        if parent_id:
            query += f" and '{parent_id}' in parents"
        
        results = self.service.files().list(q=query, fields="files(id, name)").execute()
        files = results.get('files', [])

        if files:
            return files[0]['id']
        else:
            file_metadata = {
                'name': folder_name,
                'mimeType': 'application/vnd.google-apps.folder'
            }
            if parent_id:
                file_metadata['parents'] = [parent_id]
            
            folder = self.service.files().create(body=file_metadata, fields='id').execute()
            return folder.get('id')

    def upload_recursive(self, local_path, parent_drive_id=None, progress_callback=None):
        """Sube carpetas y archivos recursivamente manteniendo estructura."""
        self.stop_requested = False
        
        if not self.service:
            if not self.authenticate():
                return

        if not os.path.exists(local_path):
            app_logger.log("❌ La ruta local a subir no existe.", "ERROR")
            return

        # Calcular total archivos para la barra de progreso
        total_files = sum([len(files) for r, d, files in os.walk(local_path)])
        processed_files = 0

        app_logger.log(f"Iniciando subida a Drive... ({total_files} archivos)")

        # Si no se define carpeta padre, crear una raíz con el nombre de la carpeta local
        if not parent_drive_id:
            root_name = os.path.basename(local_path)
            parent_drive_id = self.get_or_create_folder(root_name)

        for root, dirs, files in os.walk(local_path):
            if self.stop_requested: break

            # Calcular la ruta relativa para replicar estructura en Drive
            rel_path = os.path.relpath(root, local_path)
            
            current_parent_id = parent_drive_id
            
            # Si estamos en subcarpetas, navegar/crear en Drive
            if rel_path != ".":
                path_parts = rel_path.split(os.sep)
                for part in path_parts:
                    current_parent_id = self.get_or_create_folder(part, current_parent_id)

            # Subir archivos de la carpeta actual
            for file in files:
                if self.stop_requested: break
                
                file_path = os.path.join(root, file)
                
                # Verificar si ya existe para no duplicar (Opcional, consume tiempo)
                # query = f"name='{file}' and '{current_parent_id}' in parents and trashed=false"
                # res = self.service.files().list(q=query).execute()
                # if res.get('files'):
                #     app_logger.log(f"Saltado (ya existe): {file}")
                #     processed_files += 1
                #     continue

                try:
                    file_metadata = {'name': file, 'parents': [current_parent_id]}
                    media = MediaFileUpload(file_path, resumable=True)
                    
                    self.service.files().create(
                        body=file_metadata, 
                        media_body=media, 
                        fields='id'
                    ).execute()
                    
                    app_logger.log(f"⬆️ Subido: {file}")
                except Exception as e:
                    app_logger.log(f"❌ Error subiendo {file}: {e}", "ERROR")

                processed_files += 1
                if progress_callback:
                    progress_callback(processed_files / total_files if total_files > 0 else 0)

        app_logger.log("✅ Carga a Drive completada.")

    def stop(self):
        self.stop_requested = True

drive_service = DriveService()