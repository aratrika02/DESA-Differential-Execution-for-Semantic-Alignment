from desa_obs import case, observe
from io import StringIO
import django
from django.conf import settings

settings.configure(DEBUG=True, DATABASES={}, INSTALLED_APPS=[], USE_TZ=False)
django.setup()

from django.core.management import call_command
from django.core.management.base import BaseCommand

class FormatCommand(BaseCommand):
    def add_arguments(self, parser):
        formats = parser.add_mutually_exclusive_group()
        formats.add_argument('--list', '-l', action='store_const', dest='format', const='list')
        formats.add_argument('--plan', '-p', action='store_const', dest='format', const='plan')
        parser.set_defaults(format='list')

    def handle(self, *args, **options):
        self.stdout.write(options['format'])

def run(**kwargs):
    out = StringIO()
    call_command(FormatCommand(), stdout=out, **kwargs)
    return out.getvalue().rstrip('\n')

case('optional_group_omitted', lambda: run())
case('optional_group_list', lambda: run(format='list'))
case('optional_group_plan', lambda: run(format='plan'))
