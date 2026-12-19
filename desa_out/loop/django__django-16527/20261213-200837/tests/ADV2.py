from desa_obs import case, observe

import django
from django.conf import settings

settings.configure(
    SECRET_KEY='not-secret', ALLOWED_HOSTS=['testserver'], ROOT_URLCONF=__name__,
    DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}},
    INSTALLED_APPS=['django.contrib.admin', 'django.contrib.auth', 'django.contrib.contenttypes', 'django.contrib.sessions', 'django.contrib.messages'],
    MIDDLEWARE=['django.contrib.sessions.middleware.SessionMiddleware', 'django.middleware.common.CommonMiddleware', 'django.middleware.csrf.CsrfViewMiddleware', 'django.contrib.auth.middleware.AuthenticationMiddleware', 'django.contrib.messages.middleware.MessageMiddleware'],
    TEMPLATES=[{'BACKEND': 'django.template.backends.django.DjangoTemplates', 'APP_DIRS': True, 'OPTIONS': {'context_processors': ['django.template.context_processors.request', 'django.contrib.auth.context_processors.auth', 'django.contrib.messages.context_processors.messages']}}],
    USE_TZ=True, DEFAULT_AUTO_FIELD='django.db.models.AutoField',
)
django.setup()

from django.contrib import admin
from django.contrib.auth.models import Group, Permission, User
from django.core.management import call_command
from django.test import Client
from django.test.utils import setup_test_environment
from django.urls import path, reverse


class GroupAdmin(admin.ModelAdmin):
    save_as = True


site = admin.AdminSite(name='myadmin')
site.register(Group, GroupAdmin)
urlpatterns = [path('admin/', site.urls)]

state = {}


def setup():
    call_command('migrate', verbosity=0, interactive=False)
    setup_test_environment()
    state['group'] = Group.objects.create(name='Editors')


def get(username, codenames, url_name, args):
    user = User.objects.create_user(username, is_staff=True)
    user.user_permissions.add(*[Permission.objects.get(codename=c) for c in codenames])
    client = Client()
    client.force_login(user)
    return client.get(reverse(url_name, args=args))


def change_only():
    r = get('chg', ['change_group'], 'myadmin:auth_group_change', [state['group'].pk])
    observe('change_only_status', r.status_code)
    observe('change_only_flag', bool(r.context['show_save_as_new']))


def add_page():
    r = get('adder', ['add_group', 'change_group'], 'myadmin:auth_group_add', [])
    observe('add_page_status', r.status_code)
    observe('add_page_flag', bool(r.context['show_save_as_new']))


def view_only():
    r = get('viewer', ['view_group'], 'myadmin:auth_group_change', [state['group'].pk])
    observe('view_only_flag', bool(r.context['show_save_as_new']))


def both():
    r = get('both', ['add_group', 'change_group'], 'myadmin:auth_group_change', [state['group'].pk])
    observe('both_flag', bool(r.context['show_save_as_new']))


case('setup', setup)
case('change_only', change_only)
case('add_page', add_page)
case('view_only', view_only)
case('both', both)
