from desa_obs import case, observe

from html.parser import HTMLParser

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
from django.urls import path, reverse


class GroupAdmin(admin.ModelAdmin):
    save_as = True

    def has_add_permission(self, request):
        return request.user.username == 'allowed'


class SubmitControls(HTMLParser):
    found = False

    def handle_starttag(self, tag, attrs):
        if tag in ('input', 'button') and dict(attrs).get('name') == '_saveasnew':
            self.found = True


site = admin.AdminSite(name='myadmin')
site.register(Group, GroupAdmin)
urlpatterns = [path('admin/', site.urls)]


def check_override():
    call_command('migrate', verbosity=0, interactive=False)
    group = Group.objects.create(name='Editors')
    url = reverse('myadmin:auth_group_change', args=[group.pk])
    change_perm = Permission.objects.get(codename='change_group')
    add_perm = Permission.objects.get(codename='add_group')
    for username, permissions in (('denied', (change_perm, add_perm)), ('allowed', (change_perm,))):
        user = User.objects.create_user(username, is_staff=True)
        user.user_permissions.add(*permissions)
        client = Client()
        client.force_login(user)
        response = client.get(url)
        controls = SubmitControls()
        controls.feed(response.content.decode(response.charset))
        observe(username + '_status', response.status_code)
        observe(username + '_button', controls.found)


case('admin_add_permission_override', lambda: check_override())
