"""Reproduce: linkcheck does not fall back to GET when HEAD raises TooManyRedirects.

A local server answers HEAD with an endless redirect loop (302 -> itself) and
answers GET with 200 OK.  Sphinx's linkcheck builder should fall back to GET
when the HEAD request fails, but it only does so for HTTPError, so the
TooManyRedirects exception is reported as a broken link.
"""
import http.server
import io
import os
import tempfile
import threading

import requests
from requests.exceptions import TooManyRedirects

from sphinx.application import Sphinx


class RedirectLoopHandler(http.server.BaseHTTPRequestHandler):
    def do_HEAD(self):
        port = self.server.server_address[1]
        self.send_response(302)
        self.send_header('Location', 'http://localhost:%d/' % port)
        self.end_headers()

    def do_GET(self):
        self.send_response(200, 'OK')
        self.send_header('Content-Type', 'text/html')
        self.end_headers()
        self.wfile.write(b'<html><body><p id="top">ok</p></body></html>')

    def log_message(self, format, *args):
        pass


def main():
    server = http.server.HTTPServer(('localhost', 0), RedirectLoopHandler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever,
                              kwargs={'poll_interval': 0.01}, daemon=True)
    thread.start()

    url = 'http://localhost:%d/' % port
    try:
        # sanity check 1: a plain GET request to this URL works fine
        get_response = requests.get(url)
        print('direct GET status: %s' % get_response.status_code)
        assert get_response.status_code == 200

        # sanity check 2: a HEAD request to this URL raises TooManyRedirects
        try:
            requests.head(url, allow_redirects=True)
        except TooManyRedirects as exc:
            print('direct HEAD raised %s: %s' % (type(exc).__name__, exc))
        else:
            raise AssertionError('HEAD request did not raise TooManyRedirects')

        tmpdir = tempfile.mkdtemp(prefix='linkcheck-repro-')
        srcdir = os.path.join(tmpdir, 'src')
        outdir = os.path.join(tmpdir, 'out')
        doctreedir = os.path.join(tmpdir, 'doctrees')
        os.makedirs(srcdir)

        with open(os.path.join(srcdir, 'conf.py'), 'w') as f:
            f.write("project = 'linkcheck-repro'\nmaster_doc = 'index'\n")
        with open(os.path.join(srcdir, 'index.rst'), 'w') as f:
            f.write('`local server <%s>`_\n' % url)

        status = io.StringIO()
        warning = io.StringIO()
        app = Sphinx(srcdir, srcdir, outdir, doctreedir, 'linkcheck',
                     freshenv=True, status=status, warning=warning)
        app.builder.build_all()

        with open(os.path.join(outdir, 'output.txt')) as f:
            content = f.read()

        print('--- output.txt ---')
        print(content, end='')
        print('--- end output.txt ---')
        print('builder statuscode: %s' % app.statuscode)

        # The reported problem: the link is reported broken because the HEAD
        # request raised TooManyRedirects and no GET fallback was attempted,
        # even though a GET request to the same URL succeeds.
        if '[broken]' in content and url in content:
            print('BUG_REPRODUCED')
        else:
            print('BUG_NOT_REPRODUCED')
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


if __name__ == '__main__':
    main()
