from desa_obs import case, observe
import xarray as xr


ds = xr.Dataset({'a': 0})
da = xr.DataArray(1, name='b')
expected = xr.Dataset({'a': 0, 'b': 1})
case('top_level_merge', lambda: xr.merge([ds, da]).equals(expected))
