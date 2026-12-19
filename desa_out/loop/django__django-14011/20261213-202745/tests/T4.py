from desa_obs import case, observe
import sqlite3
from unittest.mock import patch
from django.conf import settings

settings.configure(DEBUG=True, DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, INSTALLED_APPS=[], MIDDLEWARE=[], ALLOWED_HOSTS=['*'], USE_TZ=False)
import django
django.setup()
from django.db import connections
from django.db.backends.sqlite3.base import DatabaseWrapper
from django.test.testcases import LiveServerThread

class IdleServer:
    def __init__(self, address, *args, **kwargs):
        self.server_address = address

    def set_app(self, app):
        pass

    def serve_forever(self):
        pass

    def shutdown(self):
        pass

    def server_close(self):
        pass

class IdleThread(LiveServerThread):
    server_class = IdleServer

def run():
    with patch.object(DatabaseWrapper, 'is_in_memory_db', return_value=False):
        db = connections['default']
        db.connect()
        raw = db.connection
        db.inc_thread_sharing()
        try:
            thread = IdleThread('localhost', lambda app: app, connections_override={'default': db}, port=0)
            thread.daemon = True
            thread.start()
            if not thread.is_ready.wait(5):
                raise RuntimeError('server not ready')
            thread.terminate()
            if thread.error:
                raise thread.error
            try:
                raw.execute('SELECT 1').fetchone()
            except sqlite3.ProgrammingError:
                observe('override_db_usable_after_terminate', False)
            else:
                observe('override_db_usable_after_terminate', True)
        finally:
            db.dec_thread_sharing()

case('server_thread_override', lambda: run())