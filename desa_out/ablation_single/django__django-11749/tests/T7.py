from desa_obs import case, observe
from io import StringIO
import django
from django.conf import settings

settings.configure(DEBUG=True, DATABASES={}, INSTALLED_APPS=[], USE_TZ=False)
django.setup()

from django.core.management import call_command
from django.core.management.base import BaseCommand

class RequiredOptionCommand(BaseCommand):
    def add_arguments(self, parser):
        parser.add_argument('-n', '--need-me', required=True)
        parser.add_argument('-t', '--need-me-too', required=True, dest='needme2')

    def handle(self, *args, **options):
        self.stdout.write('need_me=%s needme2=%s' % (options['need_me'], options['needme2']))

def run(*args, **kwargs):
    out = StringIO()
    call_command(RequiredOptionCommand(), *args, stdout=out, **kwargs)
    return out.getvalue().rstrip('\n')

case('all_keywords', lambda: run(need_me='foo', needme2='bar'))
case('mixed_inputs', lambda: run('--need-me=foo', needme2='bar'))
