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


class BoomServer:
    def __init__(self, address, *args, **kwargs):
        self.server_address = address

    def set_app(self, app):
        pass

    def serve_forever(self):
        raise RuntimeError('boom')

    def shutdown(self):
        pass

    def server_close(self):
        pass


class CreateFailsThread(LiveServerThread):
    def _create_server(self, *args, **kwargs):
        raise ValueError('create failed')


class ServeFailsThread(LiveServerThread):
    server_class = BoomServer


def run_thread(cls, name):
    with patch.object(DatabaseWrapper, 'is_in_memory_db', return_value=False):
        db = connections['default']
        db.connect()
        raw = db.connection
        db.inc_thread_sharing()
        try:
            t = cls('localhost', lambda app: app, connections_override={'default': db}, port=0)
            t.daemon = True
            t.start()
            ready = t.is_ready.wait(5)
            t.join(5)
            observe(name + '_ready', bool(ready))
            observe(name + '_alive', t.is_alive())
            observe(name + '_error', type(t.error).__name__ + ':' + str(t.error))
            try:
                raw.execute('SELECT 1').fetchone()
            except sqlite3.ProgrammingError:
                observe(name + '_db_usable', False)
            else:
                observe(name + '_db_usable', True)
        finally:
            db.dec_thread_sharing()


case('create_fails', lambda: run_thread(CreateFailsThread, 'create'))
case('serve_fails', lambda: run_thread(ServeFailsThread, 'serve'))
