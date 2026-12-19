from desa_obs import case, observe
import numpy as np
import xarray as xr


def run():
    time = xr.DataArray(np.arange(3), dims='time', attrs={'standard_name': 'time', 'long_name': 'Time'})
    air = xr.DataArray(np.arange(3.0), dims='time', coords={'time': time}, name='air', attrs={
        'long_name': '4xDaily Air temperature at sigma level 995', 'units': 'degK', 'GRIB_name': 'TMP',
    })
    result = xr.where(True, air, air, keep_attrs=True)
    observe('time_attrs', dict(result.time.attrs))
    observe('data_attrs', dict(result.attrs))
    result.time.attrs['long_name'] = 'Edited coordinate label'
    observe('data_attrs_after_coord_edit', dict(result.attrs))
    observe('input_attrs_after_coord_edit', dict(air.attrs))


case('reported_dataarray_call', lambda: run())
