from desa_obs import case, observe
import http.server
import io
import json
import os
import tempfile
import threading

from sphinx.application import Sphinx


class Handler(http.server.BaseHTTPRequestHandler):
    def do_HEAD(self):
        self.send_response(302)
        self.send_header('Location', '/')
        self.end_headers()

    def do_GET(self):
        if self.path == '/':
            self.send_response(302, 'Found')
            self.send_header('Location', '/landing')
        elif self.path == '/landing':
            self.send_response(204)
        else:
            self.send_response(404)
        self.end_headers()

    def log_message(self, *args):
        pass


def run():
    with http.server.HTTPServer(('localhost', 0), Handler) as server:
        url = 'http://localhost:%d/' % server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, kwargs={'poll_interval': 0.01}, daemon=True)
        thread.start()
        try:
            with tempfile.TemporaryDirectory(prefix='linkcheck-repro-') as root:
                src, out, trees = (os.path.join(root, part) for part in ('src', 'out', 'doctrees'))
                os.makedirs(src)
                with open(os.path.join(src, 'conf.py'), 'w') as f:
                    f.write("project = 'linkcheck-repro'\nmaster_doc = 'index'\n")
                with open(os.path.join(src, 'index.rst'), 'w') as f:
                    f.write('`local server <%s>`_\n' % url)
                app = Sphinx(src, src, out, trees, 'linkcheck', freshenv=True,
                             status=io.StringIO(), warning=io.StringIO())
                app.builder.build_all()
                with open(os.path.join(out, 'output.json')) as f:
                    row = json.loads(f.readline())
                observe('link_status', row['status'])
                observe('reports_get_destination', row['info'] == url + 'landing')
                observe('redirect_code', row['code'])
        finally:
            server.shutdown()
            thread.join()


case('head_loop_get_redirect', lambda: run())
