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
        foo = parser.add_subparsers().add_parser('foo')
        group = foo.add_mutually_exclusive_group(required=True)
        group.add_argument('--x')
        group.add_argument('--y')

    def handle(self, *args, **options):
        self.received = [options['x'], options['y']]

def run(*args, **kwargs):
    cmd = Command()
    call_command(cmd, 'foo', *args, **kwargs)
    return cmd.received

case('subparser_cli', lambda: run('--x=1'))
case('subparser_keyword', lambda: run(x='1'))
