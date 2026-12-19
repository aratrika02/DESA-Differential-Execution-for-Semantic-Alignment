from desa_obs import case, observe
import xarray as xr


def run(label, attrs):
    ds = xr.Dataset({'air': ('time', [12, 13], {'units': 'degK'})}, coords={
        'time': ('time', [0, 1], {'standard_name': 'time', 'long_name': 'Time'}),
    }, attrs=attrs)
    result = xr.where(True, ds, ds, keep_attrs=True)
    observe(label + '_dataset_time_attrs', dict(result.time.attrs))
    observe(label + '_dataset_attrs', dict(result.attrs))


case('dataset_without_attrs', lambda: run('empty', {}))
case('dataset_with_attrs', lambda: run('tagged', {'source': 'station'}))
