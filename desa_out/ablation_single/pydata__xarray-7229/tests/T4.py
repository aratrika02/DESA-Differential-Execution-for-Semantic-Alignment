from desa_obs import case, observe
import xarray as xr


def run():
    air = xr.DataArray([12, 13], dims='time', coords={
        'time': ('time', [0, 1], {'standard_name': 'time', 'long_name': 'Time'}),
    }, attrs={'long_name': 'air', 'units': 'degK'})
    with xr.set_options(keep_attrs=True):
        result = xr.where(True, air, air)
    observe('global_option_data_attrs', dict(result.attrs))
    return dict(result.time.attrs)


case('global_option_time_attrs', lambda: run())
