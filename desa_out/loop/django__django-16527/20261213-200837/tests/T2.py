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


class SubmitControls(HTMLParser):
    found = False

    def handle_starttag(self, tag, attrs):
        if tag in ('input', 'button') and dict(attrs).get('name') == '_saveasnew':
            self.found = True


site = admin.AdminSite(name='myadmin')
site.register(Group, GroupAdmin)
urlpatterns = [path('admin/', site.urls)]


def change_page():
    call_command('migrate', verbosity=0, interactive=False)
    user = User.objects.create_user('staff', is_staff=True)
    user.user_permissions.add(Permission.objects.get(codename='change_group'))
    group = Group.objects.create(name='Editors')
    client = Client()
    client.force_login(user)
    response = client.get(reverse('myadmin:auth_group_change', args=[group.pk]))
    controls = SubmitControls()
    controls.feed(response.content.decode(response.charset))
    observe('get_status', response.status_code)
    observe('save_as_new_rendered', controls.found)


case('change_only_page', lambda: change_page())
