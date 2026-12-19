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
        self.server.get_paths.append(self.path)
        self.send_response(200, 'OK')
        self.send_header('Content-Type', 'text/html')
        self.end_headers()
        self.wfile.write(b'<html><body><p id="top">ok</p></body></html>')

    def log_message(self, *args):
        pass


def run():
    with http.server.HTTPServer(('localhost', 0), Handler) as server:
        server.get_paths = []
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
                observe('get_reached_original_url', '/' in server.get_paths)
                observe('statuscode', app.statuscode)
                with open(os.path.join(out, 'output.txt')) as f:
                    observe('text_report', f.read().replace(url, '<local-url>'))
                with open(os.path.join(out, 'output.json')) as f:
                    observe('link_status', json.loads(f.readline())['status'])
        finally:
            server.shutdown()
            thread.join()


case('head_loop_get_ok', lambda: run())
