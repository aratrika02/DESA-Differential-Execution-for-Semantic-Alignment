from desa_obs import case, observe
import numpy as np
import xarray as xr

def run():
    time = xr.DataArray(np.arange(3), dims='time', attrs={'standard_name': 'time', 'long_name': 'Time'})
    air = xr.DataArray(np.arange(3.0), dims='time', coords={'time': time}, attrs={'long_name': '4xDaily Air temperature at sigma level 995', 'units': 'degK', 'GRIB_name': 'TMP'}, name='air')
    result = xr.where(True, air, air, keep_attrs=True)
    observe('time_attrs', dict(result.time.attrs))
    observe('air_attrs', dict(result.attrs))

case('same_dataarray_in_both_branches', lambda: run())
