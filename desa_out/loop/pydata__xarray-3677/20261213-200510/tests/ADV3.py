from desa_obs import case, observe
import xarray as xr

ds = xr.Dataset({'a': ('x', [10, 20])}, coords={'x': [0, 1]})
collide = xr.DataArray([1, 2], dims='x', coords={'x': [0, 1]}, name='x')
unnamed = xr.DataArray([1, 2], dims='x')

case('method_name_collision', lambda: ds.merge(collide))
case('toplevel_name_collision', lambda: xr.merge([ds, collide]))
case('toplevel_wrong_input', lambda: xr.merge([ds, 1]))
case('toplevel_unnamed', lambda: xr.merge([ds, unnamed]))
