from desa_obs import case, observe
import sys
sys.dont_write_bytecode = True
import django
from django.conf import settings

settings.configure(DEBUG=True, DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, INSTALLED_APPS=[], USE_TZ=False)
django.setup()

from django.core.management import call_command
from django.core.management.base import BaseCommand

class Command(BaseCommand):
    def add_arguments(self, parser):
        formats = parser.add_mutually_exclusive_group()
        formats.add_argument('--list', '-l', action='store_const', dest='format', const='list')
        formats.add_argument('--plan', '-p', action='store_const', dest='format', const='plan')
        parser.set_defaults(format='list')

    def handle(self, *args, **options):
        self.received = options['format']

def run(**kwargs):
    cmd = Command()
    call_command(cmd, **kwargs)
    return cmd.received

case('optional_group_default', lambda: run())
case('optional_group_override', lambda: run(format='plan'))
