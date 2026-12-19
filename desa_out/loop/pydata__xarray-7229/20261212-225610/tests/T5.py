from desa_obs import case, observe
import xarray as xr

def run():
    time = xr.DataArray([0, 1], dims='time', attrs={'standard_name': 'time'})
    cond = xr.DataArray([True, False], dims='time', coords={'time': time}, attrs={'role': 'mask'})
    y = xr.DataArray([7, 8], dims='time', coords={'time': time, 'height': ('time', [100, 200], {'units': 'm'})}, attrs={'role': 'fallback'})
    result = xr.where(cond, 1, y, keep_attrs=True)
    observe('time_attrs', dict(result.coords['time'].attrs))
    observe('height_attrs', dict(result.coords['height'].attrs))
    observe('data_attrs', dict(result.attrs))

case('scalar_x_with_labeled_condition_and_y', lambda: run())
