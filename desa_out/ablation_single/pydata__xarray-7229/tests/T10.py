from desa_obs import case, observe
import xarray as xr


def run(as_dataset):
    air = xr.DataArray([12, 13], dims='time', coords={
        'time': ('time', [0, 1], {'standard_name': 'time', 'long_name': 'Time'}),
    }, name='air', attrs={'long_name': 'air', 'units': 'degK'})
    obj = xr.Dataset({'air': air}) if as_dataset else air
    return dict(obj.where(True, other=obj).time.attrs)


case('dataarray_method_time_attrs', lambda: run(False))
case('dataset_method_time_attrs', lambda: run(True))
