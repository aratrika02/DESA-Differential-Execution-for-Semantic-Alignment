from desa_obs import case, observe
from io import StringIO
import django
from django.conf import settings

settings.configure(DEBUG=True, DATABASES={}, INSTALLED_APPS=[], USE_TZ=False)
django.setup()

from django.core.management import call_command
from django.core.management.base import BaseCommand

class SubCommand(BaseCommand):
    def add_arguments(self, parser):
        child = parser.add_subparsers().add_parser('foo')
        group = child.add_mutually_exclusive_group(required=True)
        group.add_argument('--x')
        group.add_argument('--y')

    def handle(self, *args, **options):
        self.stdout.write('x=%r y=%r' % (options['x'], options['y']))

def run(*args, **kwargs):
    out = StringIO()
    call_command(SubCommand(), 'foo', *args, stdout=out, **kwargs)
    return out.getvalue().rstrip('\n')

case('subparser_keyword', lambda: run(x='1'))
case('subparser_cli', lambda: run('--x=1'))
