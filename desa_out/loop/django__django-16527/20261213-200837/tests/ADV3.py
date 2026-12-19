from desa_obs import case, observe

import django
from django.conf import settings

settings.configure(
    SECRET_KEY='not-secret', ALLOWED_HOSTS=['testserver'], ROOT_URLCONF=__name__,
    DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}},
    INSTALLED_APPS=['django.contrib.admin', 'django.contrib.auth', 'django.contrib.contenttypes', 'django.contrib.sessions', 'django.contrib.messages'],
    TEMPLATES=[{'BACKEND': 'django.template.backends.django.DjangoTemplates', 'APP_DIRS': True, 'OPTIONS': {'context_processors': ['django.template.context_processors.request', 'django.contrib.auth.context_processors.auth', 'django.contrib.messages.context_processors.messages']}}],
    USE_TZ=True, DEFAULT_AUTO_FIELD='django.db.models.AutoField',
)
django.setup()

from types import SimpleNamespace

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


def make_request(username, codenames):
    user = User.objects.create_user(username, is_staff=True)
    user.user_permissions.add(*[Permission.objects.get(codename=c) for c in codenames])
    user = User.objects.get(pk=user.pk)
    request = RequestFactory().get('/admin/auth/group/%d/change/' % state['group'].pk)
    request.user = user
    return request


def render(request, add, change):
    ma = site._registry[Group]
    context = {
        'is_popup': False,
        'inline_admin_formsets': [],
        'adminform': SimpleNamespace(form=SimpleNamespace(is_multipart=lambda: False)),
    }
    response = ma.render_change_form(
        request, context, add=add, change=change, obj=None if add else state['group']
    )
    return ma, response.context_data


def change_only():
    request = make_request('chg', ['change_group'])
    ma, ctx = render(request, False, True)
    observe('change_only_has_add', bool(ma.has_add_permission(request)))
    observe('change_only_ctx_add_perm', bool(ctx['has_add_permission']))
    row = submit_row(ctx)
    observe('change_only_flag', bool(row.get('show_save_as_new')))
    observe('change_only_show_save', bool(row.get('show_save')))


def both():
    request = make_request('both', ['change_group', 'add_group'])
    ma, ctx = render(request, False, True)
    row = submit_row(ctx)
    observe('both_flag', bool(row.get('show_save_as_new')))


def add_mode():
    request = make_request('adder', ['change_group', 'add_group'])
    ma, ctx = render(request, True, False)
    row = submit_row(ctx)
    observe('add_mode_flag', bool(row.get('show_save_as_new')))


case('setup', setup)
case('change_only', change_only)
case('both', both)
case('add_mode', add_mode)
