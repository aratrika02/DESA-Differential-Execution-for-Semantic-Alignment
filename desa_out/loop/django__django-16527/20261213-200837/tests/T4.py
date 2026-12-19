from desa_obs import case, observe

import django
from django.conf import settings

settings.configure(
    SECRET_KEY='not-secret',
    DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}},
    INSTALLED_APPS=['django.contrib.admin', 'django.contrib.auth', 'django.contrib.contenttypes', 'django.contrib.sessions', 'django.contrib.messages'],
)
django.setup()

from django.contrib.admin.templatetags.admin_modify import submit_row


def check_setting(prefix, save_as):
    row = submit_row(dict(add=False, change=True, is_popup=False, save_as=save_as,
                          has_add_permission=True, has_change_permission=True,
                          has_view_permission=True, has_delete_permission=False,
                          has_editable_inline_admin_formsets=False))
    observe(prefix + '_save_as_new', bool(row.get('show_save_as_new')))
    observe(prefix + '_add_another', bool(row.get('show_save_and_add_another')))


case('save_as_enabled', lambda: check_setting('enabled', True))
case('save_as_disabled', lambda: check_setting('disabled', False))
