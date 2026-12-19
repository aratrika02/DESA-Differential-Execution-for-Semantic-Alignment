import django
from django.conf import settings

settings.configure(
    DEBUG=True,
    DATABASES={
        'default': {
            'ENGINE': 'django.db.backends.sqlite3',
            'NAME': ':memory:',
        }
    },
    INSTALLED_APPS=[
        'django.contrib.contenttypes',
        'django.contrib.auth',
    ],
    SECRET_KEY='test-secret-key-for-reproduction',
    USE_TZ=True,
    PASSWORD_RESET_TIMEOUT=259200,
)

django.setup()

from django.contrib.auth.models import User
from django.contrib.auth.tokens import default_token_generator
from django.db import connection


def main():
    # Create the tables for the auth models in the in-memory database.
    with connection.schema_editor() as schema_editor:
        schema_editor.create_model(User)

    user = User.objects.create_user(
        username='alice',
        email='foo@example.com',
        password='initial-password',
    )

    # 1. Password reset request for foo@example.com (token unused).
    token = default_token_generator.make_token(user)
    print('token generated for email %r: %s' % (user.email, token))
    print('token valid before email change:', default_token_generator.check_token(user, token))

    # 2. The account changes its email address.
    user.email = 'bar@example.com'
    user.save()
    print('email changed to %r' % user.email)

    # 3. The password reset email is used with the old token.
    still_valid = default_token_generator.check_token(user, token)
    print('token valid after email change:', still_valid)

    if still_valid:
        print('BUG: password reset token generated for the old email address is '
              'still accepted after the user changed their email address.')
        print('BUG_REPRODUCED')
    else:
        print('Token was correctly rejected after the email address changed.')
        print('BUG_NOT_REPRODUCED')


main()
