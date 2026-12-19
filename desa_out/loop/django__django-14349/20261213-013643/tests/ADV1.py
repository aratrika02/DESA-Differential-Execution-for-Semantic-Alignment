from desa_obs import case, observe
import django
from django.conf import settings

settings.configure(DEBUG=True, USE_I18N=False, DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, INSTALLED_APPS=['django.contrib.contenttypes', 'django.contrib.auth', 'django.contrib.admin', 'django.contrib.sessions', 'django.contrib.messages'])
django.setup()

from django.contrib.admin import widgets
from django.db import models

w = widgets.AdminURLFieldWidget()
f = models.URLField()

case('widget_newline_url_valid', lambda: w.get_context('name', 'http://www.djangoproject.com/\n', {})['url_valid'])
case('widget_clean_url_valid', lambda: w.get_context('name', 'http://www.djangoproject.com/', {})['url_valid'])
case('widget_invalid_url_valid', lambda: w.get_context('name', '/not/a/full/url/', {})['url_valid'])
case('model_field_newline', lambda: f.run_validators('http://www.djangoproject.com/\n'))
case('model_field_clean', lambda: f.run_validators('http://www.djangoproject.com/'))
