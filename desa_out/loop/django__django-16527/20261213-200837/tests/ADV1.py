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
from django.contrib.admin.templatetags.admin_modify import submit_row
from django.contrib.auth.models import Group, Permission, User
from django.core.management import call_command
from django.test import RequestFactory
from django.urls import path


class GroupAdmin(admin.ModelAdmin):
    save_as = True


site = admin.AdminSite(name='myadmin')
site.register(Group, GroupAdmin)
urlpatterns = [path('admin/', site.urls)]

state = {}


def setup():
    call_command('migrate', verbosity=0, interactive=False)
    state['group'] = Group.objects.create(name='Editors')


def run(prefix, username, codenames):
    user = User.objects.create_user(username, is_staff=True)
    user.user_permissions.add(*[Permission.objects.get(codename=c) for c in codenames])
    user = User.objects.get(pk=user.pk)
    ma = site._registry[Group]
    request = RequestFactory().get('/admin/auth/group/%d/change/' % state['group'].pk)
    request.user = user
    response = ma.change_view(request, str(state['group'].pk))
    row = submit_row(response.context_data)
    observe(prefix + '_flag', bool(row.get('show_save_as_new')))
    response.render()
    html = response.content.decode()
    observe(prefix + '_html_button', 'name="_saveasnew"' in html)


case('setup', setup)
case('change_only', lambda: run('change_only', 'chg', ['change_group']))
case('add_change', lambda: run('add_change', 'both', ['change_group', 'add_group']))
