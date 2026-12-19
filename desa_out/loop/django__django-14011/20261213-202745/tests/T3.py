from desa_obs import case, observe
from django.conf import settings

settings.configure(DEBUG=True, DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, INSTALLED_APPS=[], MIDDLEWARE=[], ALLOWED_HOSTS=['*'], USE_TZ=False)
import django
django.setup()
from django.test.testcases import LiveServerThread

class ChosenServer:
    def __init__(self, *args, **kwargs):
        pass

class CustomThread(LiveServerThread):
    server_class = ChosenServer

def run():
    thread = CustomThread('localhost', lambda app: app, port=0)
    observe('configured_server_used', isinstance(thread._create_server(), ChosenServer))

case('custom_server_class', lambda: run())