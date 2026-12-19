from desa_obs import case, observe
from unittest import mock

import django
from django.conf import settings

settings.configure(DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, INSTALLED_APPS=[])
django.setup()

from django.core.management.base import CommandError
from django.core.management.commands import dbshell
from django.db.backends.mysql.client import DatabaseClient as MyClient
from django.db.backends.oracle.client import DatabaseClient as OraClient


def mysql_full():
    sd = {
        'NAME': 'ignored', 'USER': 'ignored', 'PASSWORD': 'ignored', 'HOST': 'ignored', 'PORT': '1',
        'OPTIONS': {
            'db': 'optdb', 'user': 'optuser', 'passwd': 'optpw', 'host': 'opthost', 'port': 3307,
            'read_default_file': '/etc/my.cnf',
            'ssl': {'ca': '/ca', 'cert': '/cert', 'key': '/key'},
        },
    }
    observe('mysql_full_args', [str(a) for a in MyClient.settings_to_cmd_args(sd)])


def oracle_wrapper():
    conn = mock.Mock()
    conn._connect_string.return_value = 'u/p@dsn'
    process = mock.MagicMock()
    process.__enter__.return_value = process
    process.communicate.return_value = (None, None)
    process.wait.return_value = process.poll.return_value = process.returncode = 0

    def popen(*args, **kwargs):
        argv = args[0] if args else kwargs['args']
        observe('oracle_wrapper_argv', [str(a) for a in argv])
        return process

    with mock.patch('shutil.which', return_value='/usr/bin/rlwrap'), mock.patch('subprocess.Popen', side_effect=popen):
        OraClient(conn).runshell()


def mysql_missing():
    conn = mock.Mock()
    conn.settings_dict = {'NAME': 'db', 'USER': '', 'PASSWORD': '', 'HOST': '', 'PORT': '', 'OPTIONS': {}}
    conn.client = MyClient(conn)
    with mock.patch.object(dbshell, 'connections', {'default': conn}), mock.patch('subprocess.Popen', side_effect=FileNotFoundError('mysql')):
        try:
            dbshell.Command().handle(database='default')
        except CommandError as exc:
            observe('mysql_missing_message', str(exc))
            raise


case('mysql_full', mysql_full)
case('oracle_wrapper', oracle_wrapper)
case('mysql_missing', mysql_missing)
