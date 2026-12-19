from desa_obs import case, observe
import socket
from http.client import HTTPResponse
from http.server import HTTPServer
from socketserver import TCPServer
from unittest.mock import patch
from django.conf import settings

settings.configure(DEBUG=True, DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, INSTALLED_APPS=[], MIDDLEWARE=[], ALLOWED_HOSTS=['*'], USE_TZ=False)
import django
django.setup()
from django.core.servers.basehttp import WSGIServer
from django.test import LiveServerTestCase
from django.test.testcases import LiveServerThread, QuietWSGIRequestHandler

class SingleThread(LiveServerThread):
    def _create_server(self):
        server = WSGIServer((self.host, self.port), QuietWSGIRequestHandler, allow_reuse_address=False)
        def app(environ, start_response):
            start_response('200 OK', [('Content-Length', '6')])
            return [b'custom']
        server.set_app(app)
        return server

class CustomCase(LiveServerTestCase):
    server_thread_class = SingleThread

def bind(server):
    server.server_name, server.server_port = 'localhost', 0

def run():
    with patch.object(HTTPServer, 'server_bind', bind), patch.object(TCPServer, 'server_activate', lambda server: None):
        thread = CustomCase._create_server_thread({})
        with thread._create_server() as server:
            client, peer = socket.socketpair()
            with client, peer:
                client.settimeout(5)
                client.sendall(b'GET / HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n')
                client.shutdown(socket.SHUT_WR)
                server.process_request(peer, ('127.0.0.1', 1))
                with HTTPResponse(client) as response:
                    response.begin()
                    observe('custom_server_response', response.read().decode())

case('single_thread_customization', lambda: run())