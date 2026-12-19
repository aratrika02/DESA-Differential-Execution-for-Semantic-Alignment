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


def check_form(name, **overrides):
    context = dict(add=False, change=True, is_popup=False, save_as=True,
                   has_add_permission=True, has_change_permission=True,
                   has_view_permission=True, has_delete_permission=False,
                   has_editable_inline_admin_formsets=False)
    context.update(overrides)
    observe(name, bool(submit_row(context).get('show_save_as_new')))


case('popup_form', lambda: check_form('popup', is_popup=True))
case('add_permission_only', lambda: check_form('no_change_permission', has_change_permission=False))
case('new_object_form', lambda: check_form('add_form', add=True, change=False))
