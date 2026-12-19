from desa_obs import case, observe
import socket
import sqlite3
from http.server import HTTPServer
from socketserver import TCPServer
from threading import current_thread
from unittest.mock import patch
from django.conf import settings

settings.configure(DEBUG=True, DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:', 'CONN_MAX_AGE': None}}, INSTALLED_APPS=[], MIDDLEWARE=[], ALLOWED_HOSTS=['*'], USE_TZ=False, USE_I18N=False, ROOT_URLCONF=__name__)
import django
django.setup()
from django.db import connections
from django.db.backends.sqlite3.base import DatabaseWrapper
from django.http import HttpResponse
from django.core.handlers.wsgi import WSGIHandler
from django.test.testcases import LiveServerThread
from django.urls import path

recorded = []


def view(request):
    db = connections['default']
    db.ensure_connection()
    recorded.append((current_thread(), db.connection))
    return HttpResponse('ok')


urlpatterns = [path('', view)]


def bind(server):
    server.server_name, server.server_port = 'localhost', 0


def run():
    with patch.object(HTTPServer, 'server_bind', bind), patch.object(TCPServer, 'server_activate', lambda s: None), patch.object(DatabaseWrapper, 'is_in_memory_db', return_value=False):
        thread = LiveServerThread('localhost', lambda a: a, port=0)
        with thread._create_server() as server:
            server.set_app(WSGIHandler())
            # First: malformed request line -> parse_request failure path.
            c1, p1 = socket.socketpair()
            with c1, p1:
                c1.settimeout(5)
                c1.sendall(b'BADREQUEST\r\n\r\n')
                c1.shutdown(socket.SHUT_WR)
                server.process_request(p1, ('127.0.0.1', 1))
                try:
                    while c1.recv(65536):
                        pass
                except OSError:
                    pass
            # Second: two keep-alive requests handled by one worker thread.
            c2, p2 = socket.socketpair()
            with c2, p2:
                c2.settimeout(5)
                c2.sendall(b'GET / HTTP/1.1\r\nHost: localhost\r\n\r\nGET / HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n')
                c2.shutdown(socket.SHUT_WR)
                server.process_request(p2, ('127.0.0.1', 2))
                with c2.makefile('rb') as stream:
                    data = stream.read()
            observe('ok_responses', data.count(b'HTTP/1.1 200 OK'))
            observe('view_calls', len(recorded))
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


case('malformed_then_keepalive', lambda: run())
