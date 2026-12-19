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
        self.send_header('Location', self.path)
        self.end_headers()

    def do_GET(self):
        self.send_response(200, 'OK')
        self.send_header('Content-Type', 'text/html')
        self.end_headers()
        self.wfile.write(b'<html><body>ok</body></html>')

    def log_message(self, *args):
        pass


def run():
    with http.server.HTTPServer(('localhost', 0), Handler) as server:
        url = 'http://localhost:%d/page' % server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, kwargs={'poll_interval': 0.01}, daemon=True)
        thread.start()
        try:
            with tempfile.TemporaryDirectory(prefix='linkcheck-mix-') as root:
                src, out, trees = (os.path.join(root, part) for part in ('src', 'out', 'doctrees'))
                os.makedirs(src)
                with open(os.path.join(src, 'conf.py'), 'w') as f:
                    f.write("project = 'linkcheck-mix'\nmaster_doc = 'index'\n"
                            "linkcheck_ignore = [r'http://localhost:1/.*']\n")
                with open(os.path.join(src, 'index.rst'), 'w') as f:
                    f.write('`loop <%s>`_\n\n`mail <mailto:someone@example.org>`_\n\n'
                            '`skip <http://localhost:1/skipped>`_\n' % url)
                app = Sphinx(src, src, out, trees, 'linkcheck', freshenv=True,
                             status=io.StringIO(), warning=io.StringIO())
                app.builder.build_all()
                observe('statuscode', app.statuscode)
                txt = os.path.join(out, 'output.txt')
                text = ''
                if os.path.exists(txt):
                    with open(txt) as f:
                        text = f.read().replace(url, '<url>')
                observe('text_report', text)
                by_uri = {}
                with open(os.path.join(out, 'output.json')) as f:
                    for line in f:
                        if line.strip():
                            row = json.loads(line)
                            by_uri[row['uri']] = row['status']
                observe('loop_status', by_uri.get(url))
                observe('mailto_status', by_uri.get('mailto:someone@example.org'))
                observe('ignored_status', by_uri.get('http://localhost:1/skipped'))
        finally:
            server.shutdown()
            thread.join()


case('head_loop_with_unchecked_and_ignored', lambda: run())
