"""Reproduce: cannot customize the ``code`` of the ValidationError raised by
BaseConstraint.validate (no ``violation_error_code`` argument).

Issue: "Allow to customize the code attribute of ValidationError raised by
BaseConstraint.validate".
"""
import django
from django.conf import settings

settings.configure(
    DEBUG=True,
    DATABASES={
        "default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}
    },
    INSTALLED_APPS=["django.contrib.contenttypes", "django.contrib.auth"],
    USE_TZ=True,
)
django.setup()

from django.core.exceptions import ValidationError  # noqa: E402
from django.db import connection, models  # noqa: E402


class Product(models.Model):
    price = models.IntegerField()
    name = models.CharField(max_length=32, default="")

    class Meta:
        app_label = "repro"


def base_constraint_scenario():
    """Return True if the reported problem shows up."""
    try:
        constraint = models.BaseConstraint(
            name="base_name", violation_error_code="invalid"
        )
    except TypeError as exc:
        print(
            "BaseConstraint(..., violation_error_code='invalid') raised TypeError: %s"
            % exc
        )
        return True
    print("BaseConstraint accepted violation_error_code=%r" % "invalid")
    print("  violation_error_code attribute: %r" % (
        getattr(constraint, "violation_error_code", "<missing>"),
    ))
    return getattr(constraint, "violation_error_code", None) != "invalid"


def check_constraint_scenario():
    """Return True if the reported problem shows up."""
    try:
        constraint = models.CheckConstraint(
            check=models.Q(price__gte=0),
            name="price_gte_0",
            violation_error_code="invalid_price",
        )
    except TypeError as exc:
        print(
            "CheckConstraint(..., violation_error_code='invalid_price') raised "
            "TypeError: %s" % exc
        )
        return True

    print("CheckConstraint accepted violation_error_code=%r" % "invalid_price")
    instance = Product(price=-1)
    try:
        constraint.validate(Product, instance)
    except ValidationError as exc:
        print("CheckConstraint.validate() raised ValidationError: %r" % exc.messages)
        print("  error code: %r (expected 'invalid_price')" % (exc.code,))
        return exc.code != "invalid_price"
    print("CheckConstraint.validate() did not raise ValidationError")
    return True


def unique_constraint_scenario():
    """Return True if the reported problem shows up."""
    try:
        constraint = models.UniqueConstraint(
            fields=["name"],
            name="unique_name",
            violation_error_code="duplicate_name",
        )
    except TypeError as exc:
        print(
            "UniqueConstraint(..., violation_error_code='duplicate_name') raised "
            "TypeError: %s" % exc
        )
        return True

    print("UniqueConstraint accepted violation_error_code=%r" % "duplicate_name")
    with connection.schema_editor() as editor:
        editor.create_model(Product)
    Product.objects.create(price=1, name="dup")
    instance = Product(price=2, name="dup")
    try:
        constraint.validate(Product, instance)
    except ValidationError as exc:
        print("UniqueConstraint.validate() raised ValidationError: %r" % exc.messages)
        print("  error code: %r (expected 'duplicate_name')" % (exc.code,))
        return exc.code != "duplicate_name"
    print("UniqueConstraint.validate() did not raise ValidationError")
    return True


def main():
    problems = []
    if base_constraint_scenario():
        problems.append("BaseConstraint")
    if check_constraint_scenario():
        problems.append("CheckConstraint")
    if unique_constraint_scenario():
        problems.append("UniqueConstraint")

    if problems:
        print(
            "The code of the ValidationError raised by %s cannot be customized "
            "through a violation_error_code argument." % ", ".join(problems)
        )
        print("BUG_REPRODUCED")
    else:
        print("BUG_NOT_REPRODUCED")


main()
