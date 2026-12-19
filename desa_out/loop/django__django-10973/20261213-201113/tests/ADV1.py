from desa_obs import case, observe
from unittest import mock

import django
from django.conf import settings

settings.configure(DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, INSTALLED_APPS=[])
django.setup()

from django.db.backends.mysql.client import DatabaseClient as MyClient
from django.db.backends.sqlite3.client import DatabaseClient as LiteClient
from django.db.backends.oracle.client import DatabaseClient as OraClient


def launch(name, fn):
    process = mock.MagicMock()
    process.__enter__.return_value = process
    process.communicate.return_value = (None, None)
    process.wait.return_value = process.poll.return_value = process.returncode = 0

    def popen(*args, **kwargs):
        argv = args[0] if args else kwargs['args']
        observe(name, [str(a) for a in argv])
        return process

    with mock.patch('subprocess.Popen', side_effect=popen):
        fn()


my_settings = {'NAME': 'db', 'USER': 'u', 'PASSWORD': 'p', 'HOST': 'h', 'PORT': '3306', 'OPTIONS': {}}
sock_settings = {'NAME': 'db', 'USER': '', 'PASSWORD': '', 'HOST': '/var/run/mysqld.sock', 'PORT': '', 'OPTIONS': {}}


def mysql_launch():
    conn = mock.Mock()
    conn.settings_dict = my_settings
    launch('mysql_launch_argv', lambda: MyClient(conn).runshell())


def sqlite_launch():
    conn = mock.Mock()
    conn.settings_dict = {'NAME': '/tmp/x.db'}
    launch('sqlite_launch_argv', lambda: LiteClient(conn).runshell())


def oracle_launch():
    conn = mock.Mock()
    conn._connect_string.return_value = 'u/p@dsn'
    with mock.patch('shutil.which', return_value=None):
        launch('oracle_launch_argv', lambda: OraClient(conn).runshell())


case('mysql_args', lambda: observe('mysql_args', MyClient.settings_to_cmd_args(my_settings)))
case('mysql_socket', lambda: observe('mysql_socket_args', MyClient.settings_to_cmd_args(sock_settings)))
case('mysql_launch', mysql_launch)
case('sqlite_launch', sqlite_launch)
case('oracle_launch', oracle_launch)
