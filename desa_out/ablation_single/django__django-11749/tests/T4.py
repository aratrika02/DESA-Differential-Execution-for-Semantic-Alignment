from desa_obs import case, observe
from io import StringIO
import django
from django.conf import settings

settings.configure(DEBUG=True, DATABASES={}, INSTALLED_APPS=[], USE_TZ=False)
django.setup()

from django.core.management import call_command
from django.core.management.base import BaseCommand

class AppendCommand(BaseCommand):
    def add_arguments(self, parser):
        group = parser.add_mutually_exclusive_group(required=True)
        group.add_argument('--tag', action='append', dest='tags', default=None)
        group.add_argument('--all', action='store_true', dest='all_')

    def handle(self, *args, **options):
        self.stdout.write('tags=%r all_=%r' % (options['tags'], options['all_']))

def run(*args, **kwargs):
    out = StringIO()
    call_command(AppendCommand(), *args, stdout=out, **kwargs)
    return out.getvalue().rstrip('\n')

case('keyword_tags', lambda: run(tags=['a', 'b']))
case('keyword_flag', lambda: run(all_=True))
case('cli_tags', lambda: run('--tag=a', '--tag=b'))
