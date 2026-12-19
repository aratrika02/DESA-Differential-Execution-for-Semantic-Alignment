from desa_obs import case, observe
import logging
import sys
import types

from django.conf import settings
settings.configure(DEBUG=False, SECRET_KEY='repro', ALLOWED_HOSTS=['*'], ROOT_URLCONF='repro_urls', MIDDLEWARE=['repro_mw.SkipSync'], DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, INSTALLED_APPS=[])
import django
django.setup()

from django.core.exceptions import MiddlewareNotUsed
from django.http import HttpResponse
from django.test import Client
from django.urls import path

urls = types.ModuleType('repro_urls')
urls.urlpatterns = [path('', lambda request: HttpResponse('OK'))]
sys.modules[urls.__name__] = urls

reason = 'test middleware opt-out reason'


class SkipSync:
    def __init__(self, get_response):
        raise MiddlewareNotUsed(reason)


mw = types.ModuleType('repro_mw')
mw.SkipSync = SkipSync
sys.modules[mw.__name__] = mw


def logged_reason(debug):
    messages = []

    class Capture(logging.Handler):
        def emit(self, record):
            if record.name == 'django.request' and record.levelno == logging.DEBUG:
                messages.append(record.getMessage())

    settings.DEBUG = debug
    logger = logging.getLogger('django.request')
    previous_level = logger.level
    capture = Capture()
    logger.setLevel(logging.DEBUG)
    logger.addHandler(capture)
    try:
        Client().get('/')
    finally:
        logger.removeHandler(capture)
        logger.setLevel(previous_level)
    return any(reason in message for message in messages)


case('debug_on', lambda: logged_reason(True))
case('debug_off', lambda: logged_reason(False))
