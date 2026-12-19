from desa_obs import case, observe
import xarray as xr


def run(label, policy):
    air = xr.DataArray([12, 13], dims='time', coords={
        'time': ('time', [0, 1], {'standard_name': 'time', 'long_name': 'Time'}),
    }, attrs={'long_name': 'air', 'units': 'degK'})
    result = xr.where(True, air, air, keep_attrs=policy)
    observe(label + '_data_attrs', dict(result.attrs))
    return dict(result.time.attrs)


case('drop_time_attrs', lambda: run('drop', False))
case('override_time_attrs', lambda: run('override', 'override'))
case('callable_time_attrs', lambda: run('callable', lambda attrs, context: {'seen': attrs[0]['long_name']}))
