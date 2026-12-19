from desa_obs import case, observe
import socket
import sqlite3
from http.client import HTTPConnection
from http.server import HTTPServer
from threading import current_thread
from unittest.mock import Mock, patch
from django.conf import settings

settings.configure(DEBUG=True, DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:', 'CONN_MAX_AGE': None}}, INSTALLED_APPS=[], MIDDLEWARE=[], ALLOWED_HOSTS=['*'], USE_TZ=False, USE_I18N=False, ROOT_URLCONF=__name__, MEDIA_URL='/media/')
import django
django.setup()
from django.db import connections
from django.db.backends.sqlite3.base import DatabaseWrapper
from django.http import HttpResponse
from django.test.testcases import LiveServerThread
from django.urls import path

recorded = []

def view(request):
    db = connections['default']
    db.ensure_connection()
    recorded.append((current_thread(), db.connection))
    return HttpResponse('ok')

urlpatterns = [path('', view)]

def run():
    client, peer = socket.socketpair()
    ready, wake = socket.socketpair()

    def accept():
        ready.recv(1)
        return peer, ('127.0.0.1', 1)

    def bind(server):
        server.socket.close()
        server.socket = Mock(fileno=ready.fileno, accept=accept)
        server.server_name, server.server_port = 'localhost', 0

    # Keep SQLite in RAM but give the worker a connection the backend can close.
    with client, peer, ready, wake, patch.object(HTTPServer, 'server_bind', bind), patch.object(DatabaseWrapper, 'is_in_memory_db', return_value=False):
        server = LiveServerThread('localhost', lambda app: app, port=0)
        server.daemon = True
        server.start()
        try:
            if not server.is_ready.wait(5):
                raise RuntimeError('server not ready')
            if server.error:
                raise server.error
            client.settimeout(5)
            http = HTTPConnection('localhost')
            http.sock = client
            try:
                wake.sendall(b'x')
                http.request('GET', '/', headers={'Connection': 'close'})
                observe('response', http.getresponse().read().decode())
            finally:
                http.close()
            worker, raw = recorded[0]
            worker.join(5)
            if worker.is_alive():
                raise RuntimeError('request worker did not exit')
            try:
                raw.execute('SELECT 1').fetchone()
            except sqlite3.ProgrammingError:
                observe('worker_db_usable_after_exit', False)
            else:
                observe('worker_db_usable_after_exit', True)
        finally:
            if server.is_ready.is_set():
                server.terminate()

case('finished_worker', lambda: run())