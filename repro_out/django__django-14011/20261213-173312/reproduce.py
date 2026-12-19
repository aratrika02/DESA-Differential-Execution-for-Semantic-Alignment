"""Reproduce: LiveServerTestCase's ThreadedWSGIServer doesn't close the database
connections opened by its request-handling threads.

The issue reports that at the end of a test run destroy_test_db() fails with
'OperationalError: database "test_myapp" is being accessed by other users'
because the connections opened by the live server's request threads are never
closed.

Here we start a real LiveServerThread (which uses ThreadedWSGIServer), make one
HTTP request whose view opens a database connection in the request thread, and
then check whether that connection was closed once the request finished.
"""
import time
import urllib.request

from django.conf import settings

settings.configure(
    DEBUG=True,
    DATABASES={
        'default': {
            'ENGINE': 'django.db.backends.sqlite3',
            'NAME': ':memory:',
        },
    },
    INSTALLED_APPS=[],
    MIDDLEWARE=[],
    ALLOWED_HOSTS=['*'],
    USE_TZ=False,
)

import django  # noqa: E402

django.setup()

from django.db import DEFAULT_DB_ALIAS, connections  # noqa: E402
from django.test.testcases import LiveServerThread  # noqa: E402

# Database connections used by the request-handling threads of the live server.
recorded = []


def app(environ, start_response):
    conn = connections[DEFAULT_DB_ALIAS]
    conn.ensure_connection()
    recorded.append(conn)
    start_response('200 OK', [('Content-Type', 'text/plain')])
    return [b'ok']


def static_handler(inner_app):
    # Ignore the real WSGIHandler; serve a tiny app that touches the database.
    return app


def main():
    thread = LiveServerThread('localhost', static_handler, port=0)
    thread.daemon = True
    thread.start()
    thread.is_ready.wait()
    if thread.error:
        raise thread.error

    url = 'http://localhost:%d/' % thread.port
    with urllib.request.urlopen(url, timeout=10) as response:
        body = response.read()
    print('request body: %r' % body)

    if not recorded:
        raise AssertionError('the request thread never touched the database')
    request_conn = recorded[0]
    print('request thread opened a connection: %s'
          % (request_conn.connection is not None))

    # Give the request thread time to finish (and, when fixed, to close the
    # database connections it opened).
    deadline = time.time() + 5
    while time.time() < deadline and request_conn.connection is not None:
        time.sleep(0.05)

    still_open = request_conn.connection is not None
    print('request thread connection still open after the request: %s' % still_open)

    thread.terminate()

    if still_open:
        print('BUG_REPRODUCED')
    else:
        print('BUG_NOT_REPRODUCED')


main()
