from desa_obs import case, observe
import django
from django.conf import settings

settings.configure(DEBUG=True, DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, INSTALLED_APPS=['django.contrib.contenttypes', 'django.contrib.auth'], USE_TZ=True)
django.setup()

from django.db import connection, models

class FastCarManager(models.Manager):
    def get_queryset(self):
        return super().get_queryset().filter(top_speed__gt=150)

class Car(models.Model):
    top_speed = models.IntegerField()
    cars = models.Manager()
    fast_cars = FastCarManager()

    class Meta:
        app_label = 'contenttypes'
        default_manager_name = 'cars'
        base_manager_name = 'fast_cars'

class FavoriteCar(models.Model):
    car = models.ForeignKey(Car, on_delete=models.CASCADE)

    class Meta:
        app_label = 'contenttypes'

with connection.schema_editor() as editor:
    editor.create_model(Car)
    editor.create_model(FavoriteCar)

slow = Car.cars.create(top_speed=100)
fast = Car.cars.create(top_speed=200)
field = FavoriteCar._meta.get_field('car')
case('validate_slow_car', lambda: field.validate(slow.pk, FavoriteCar(car_id=slow.pk)))
case('validate_fast_car', lambda: field.validate(fast.pk, FavoriteCar(car_id=fast.pk)))
