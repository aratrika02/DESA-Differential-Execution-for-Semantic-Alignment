"""Reproduce the issue: an async View subclass that only defines an async
``post()`` method raises, on a GET request, the error reported in the issue:

    TypeError: object HttpResponseNotAllowed can't be used in 'await' expression

The request is sent through Django's WSGI handler, i.e. the same code path the
development server (``manage.py runserver``) uses, so the failure shows up as a
500 response plus the traceback logged by the ``django.request`` logger, exactly
as in the issue report.
"""
import io
import logging
import sys
import types

import django
from django.conf import settings

settings.configure(
    DEBUG=False,
    SECRET_KEY="repro",
    ALLOWED_HOSTS=["*"],
    ROOT_URLCONF="repro_urlconf",
    DATABASES={},
    MIDDLEWARE=[],
    INSTALLED_APPS=[],
)
django.setup()

from django.http import HttpResponse  # noqa: E402
from django.urls import path  # noqa: E402
from django.views import View  # noqa: E402


class Demo(View):
    """This basic view supports only POST requests."""

    async def post(self, request):
        return HttpResponse("ok")


urlconf = types.ModuleType("repro_urlconf")
urlconf.urlpatterns = [path("demo", Demo.as_view())]
sys.modules["repro_urlconf"] = urlconf

from django.core.handlers.wsgi import WSGIHandler  # noqa: E402

EXPECTED = "object HttpResponseNotAllowed can't be used in 'await' expression"


class Collector(logging.Handler):
    def __init__(self):
        super().__init__()
        self.records = []

    def emit(self, record):
        self.records.append(record)


collector = Collector()
request_logger = logging.getLogger("django.request")
request_logger.addHandler(collector)
request_logger.setLevel(logging.ERROR)
request_logger.propagate = False

print("python:", sys.version.split()[0])
print("django:", django.get_version())
print("Demo.view_is_async:", Demo.view_is_async)

environ = {
    "REQUEST_METHOD": "GET",
    "PATH_INFO": "/demo",
    "SCRIPT_NAME": "",
    "QUERY_STRING": "",
    "SERVER_NAME": "127.0.0.1",
    "SERVER_PORT": "8000",
    "SERVER_PROTOCOL": "HTTP/1.1",
    "wsgi.version": (1, 0),
    "wsgi.url_scheme": "http",
    "wsgi.input": io.BytesIO(b""),
    "wsgi.errors": sys.stderr,
    "wsgi.multithread": False,
    "wsgi.multiprocess": False,
    "wsgi.run_once": False,
    "CONTENT_TYPE": "text/plain",
    "CONTENT_LENGTH": "0",
    "HTTP_HOST": "127.0.0.1:8000",
}

statuses = []


def start_response(status, headers):
    statuses.append(status)


handler = WSGIHandler()
raised = None
try:
    handler(environ, start_response)
except TypeError as exc:
    raised = exc

print("response status:", statuses[0] if statuses else "<none>")

logged = []
for record in collector.records:
    print("logged:", record.getMessage())
    if record.exc_info:
        traceback_text = logging.Formatter().formatException(record.exc_info)
        logged.append(traceback_text)
        print("logged traceback (last line):", traceback_text.strip().splitlines()[-1])

if raised is not None:
    print("TypeError:", raised)
    if str(raised) != EXPECTED:
        raise raised
    print("BUG_REPRODUCED")
elif statuses and statuses[0].startswith("500") and any(EXPECTED in t for t in logged):
    print("BUG_REPRODUCED")
else:
    print("GET /demo was handled without the reported TypeError")
    print("BUG_NOT_REPRODUCED")
