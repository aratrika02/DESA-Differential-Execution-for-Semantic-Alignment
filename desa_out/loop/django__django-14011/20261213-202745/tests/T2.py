from desa_obs import case, observe
import socket
import sqlite3
from http.client import HTTPConnection
from http.server import HTTPServer
from threading import current_thread
from unittest.mock import Mock, patch
from django.conf import settings

settings.configure(DEBUG=True, DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:', 'CONN_MAX_AGE': None}}, INSTALLED_APPS=[], MIDDLEWARE=[], ALLOWED_HOSTS=['*'], USE_TZ=False, USE_I18N=False, ROOT_URLCONF=__name__, STATIC_URL='/static/', MEDIA_URL='/media/')
import django
django.setup()
from django.db import connections
from django.db.backends.sqlite3.base import DatabaseWrapper
from django.http import HttpResponse
from django.test import LiveServerTestCase
from django.urls import path

recorded = []

def view(request):
    db = connections['default']
    with db.cursor() as cursor:
        cursor.execute('SELECT 1')
        value = cursor.fetchone()[0]
    recorded.append((current_thread(), db.connection))
    return HttpResponse(str(value))

urlpatterns = [path('', view)]

class LiveCase(LiveServerTestCase):
    pass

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

    # Model a closeable request-local database without creating a file.
    with client, peer, ready, wake, patch.object(HTTPServer, 'server_bind', bind), patch.object(DatabaseWrapper, 'is_in_memory_db', return_value=False):
        LiveCase.setUpClass()
        try:
            client.settimeout(5)
            http = HTTPConnection('localhost')
            http.sock = client
            try:
                wake.sendall(b'x')
                http.request('GET', '/', headers={'Connection': 'close'})
                if http.getresponse().read() != b'1':
                    raise AssertionError('view did not complete its query')
            finally:
                http.close()
            worker, raw = recorded[0]
            worker.join(5)
            if worker.is_alive():
                raise RuntimeError('request worker did not exit')
        finally:
            LiveCase.tearDownClass()
        try:
            raw.execute('SELECT 1').fetchone()
        except sqlite3.ProgrammingError:
            observe('request_db_usable_after_teardown', False)
        else:
            observe('request_db_usable_after_teardown', True)

case('class_teardown', lambda: run())