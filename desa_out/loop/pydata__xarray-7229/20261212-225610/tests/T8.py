from desa_obs import case, observe
import xarray as xr

def run():
    time = xr.DataArray([0, 1, 2], dims='time', attrs={'standard_name': 'time', 'long_name': 'Time'})
    air = xr.DataArray([0.0, 1.0, 2.0], dims='time', coords={'time': time}, attrs={'long_name': 'air', 'units': 'degK'}, name='air')
    result = xr.where(True, air, 0, keep_attrs=True)
    observe('time_attrs', dict(result.time.attrs))

case('one_labeled_branch', lambda: run())
