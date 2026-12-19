from desa_obs import case, observe
import socket
from http.server import HTTPServer
from socketserver import TCPServer
from unittest.mock import patch
from django.conf import settings

settings.configure(DEBUG=True, DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, INSTALLED_APPS=[], MIDDLEWARE=[], ALLOWED_HOSTS=['*'], USE_TZ=False)
import django
django.setup()
from django.test.testcases import LiveServerThread

def app(environ, start_response):
    body = environ['PATH_INFO'].encode()
    start_response('200 OK', [('Content-Length', str(len(body)))])
    return [body]

def bind(server):
    server.server_name, server.server_port = 'localhost', 0

def run():
    with patch.object(HTTPServer, 'server_bind', bind), patch.object(TCPServer, 'server_activate', lambda server: None):
        thread = LiveServerThread('localhost', lambda inner: app, port=0)
        with thread._create_server() as server:
            server.set_app(app)
            client, peer = socket.socketpair()
            with client, peer:
                client.settimeout(5)
                client.sendall(b'GET /first HTTP/1.1\r\nHost: localhost\r\n\r\nGET /second HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n')
                client.shutdown(socket.SHUT_WR)
                server.process_request(peer, ('127.0.0.1', 1))
                with client.makefile('rb') as stream:
                    data = stream.read()
                responses = data.split(b'HTTP/1.1 200 ')[1:]
                observe('responses_on_one_connection', [response.split(b'\r\n\r\n', 1)[1].decode() for response in responses])

case('keep_alive', lambda: run())