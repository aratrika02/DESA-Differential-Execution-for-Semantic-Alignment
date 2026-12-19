from desa_obs import case, observe
from io import StringIO
import django
from django.conf import settings

settings.configure(DEBUG=True, DATABASES={}, INSTALLED_APPS=[], USE_TZ=False)
django.setup()

from django.core.management import call_command
from django.core.management.base import BaseCommand

class NestedCommand(BaseCommand):
    def add_arguments(self, parser):
        first = parser.add_subparsers(dest='subcommand_1').add_parser('foo_1')
        second = first.add_subparsers(dest='subcommand_2').add_parser('foo_2')
        second.add_argument('--bar', required=True)

    def handle(self, *args, **options):
        self.stdout.write('bar=%r' % options['bar'])

def run():
    out = StringIO()
    call_command(NestedCommand(), 'foo_1', 'foo_2', bar=12, stdout=out)
    return out.getvalue().rstrip('\n')

case('nested_required_keyword', lambda: run())
