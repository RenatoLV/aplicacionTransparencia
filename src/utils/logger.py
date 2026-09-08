import logging

class AppLogger:
    def __init__(self):
        self.listeners = []

    def add_listener(self, callback):
        """Adds a callback function that receives log messages."""
        self.listeners.append(callback)

    def log(self, message: str, level: str = "INFO"):
        """Emits a log message to all listeners."""
        full_msg = f"[{level}] {message}"
        try:
            print(full_msg)  # Print to console as well
        except UnicodeEncodeError:
            # Fallback para consolas de Windows que no soportan Unicode (como charmap/cp1252)
            try:
                print(full_msg.encode('utf-8').decode('utf-8'))
            except:
                print(full_msg.encode('ascii', 'replace').decode('ascii'))
        
        for listener in self.listeners:
            try:
                listener(full_msg)
            except:
                pass

# Global logger instance
app_logger = AppLogger()
