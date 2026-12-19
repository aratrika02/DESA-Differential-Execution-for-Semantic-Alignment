from desa_obs import case, observe
import numpy as np
import xarray as xr

def run2d():
    lat = xr.DataArray([0, 1], dims='lat', attrs={'units': 'deg_n'})
    lon = xr.DataArray([0, 1, 2], dims='lon', attrs={'units': 'deg_e'})
    x = xr.DataArray(np.ones((2, 3)), dims=('lat', 'lon'), coords={'lat': lat, 'lon': lon}, attrs={'long_name': 'x'})
    cond = xr.DataArray([True, False], dims='lat', coords={'lat': lat})
    res = xr.where(cond, x, x, keep_attrs=True)
    observe('lat_attrs', dict(res.coords['lat'].attrs))
    observe('lon_attrs', dict(res.coords['lon'].attrs))
    observe('data2d_attrs', dict(res.attrs))

def runvar():
    cond = xr.Variable(('x',), np.array([True, False]), attrs={'a': 'cond'})
    x = xr.Variable(('x',), np.array([1, 1]), attrs={'a': 'x'})
    y = xr.Variable(('x',), np.array([0, 0]), attrs={'a': 'y'})
    res = xr.where(cond, x, y, keep_attrs=True)
    observe('variable_attrs', dict(res.attrs))

def runmethod():
    time = xr.DataArray([0, 1], dims='time', attrs={'standard_name': 'time'})
    air = xr.DataArray([0.0, 1.0], dims='time', coords={'time': time}, attrs={'long_name': 'air'})
    res = air.where(air > 0.5)
    observe('method_time_attrs', dict(res.time.attrs))
    observe('method_data_attrs', dict(res.attrs))

case('two_d_coords', lambda: run2d())
case('variable_inputs', lambda: runvar())
case('dataarray_where_method', lambda: runmethod())
