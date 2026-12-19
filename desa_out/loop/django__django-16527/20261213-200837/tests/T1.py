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


def submit():
    row = submit_row(dict(add=False, change=True, is_popup=False, save_as=True,
                          has_add_permission=False, has_change_permission=True,
                          has_view_permission=True, has_delete_permission=False,
                          has_editable_inline_admin_formsets=False))
    for name in ('show_save_as_new', 'show_save', 'show_save_and_continue'):
        observe(name, bool(row.get(name)))


case('change_only_submit_row', lambda: submit())
