from desa_obs import case, observe
import xarray as xr

def run():
    time = xr.DataArray([0, 1, 2], dims='time', attrs={'standard_name': 'time', 'long_name': 'Time'})
    air = xr.DataArray([0.0, 1.0, 2.0], dims='time', coords={'time': time}, attrs={'long_name': 'air', 'units': 'degK'}, name='air')
    result = xr.where(True, air, air, keep_attrs=False)
    observe('time_attrs', dict(result.time.attrs))
    observe('data_attrs', dict(result.attrs))

case('explicit_keep_attrs_false', lambda: run())
