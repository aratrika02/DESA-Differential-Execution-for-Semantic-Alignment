from desa_obs import case, observe
import xarray as xr


def run():
    air = xr.DataArray([12, 13], dims='time', coords={
        'time': ('time', [0, 1], {'standard_name': 'time', 'long_name': 'Time'}),
    }, attrs={'long_name': 'air', 'units': 'degK'})
    result = xr.where(True, air, 0, keep_attrs=True)
    observe('single_source_data_attrs', dict(result.attrs))
    return dict(result.time.attrs)


case('single_source_time_attrs', lambda: run())
