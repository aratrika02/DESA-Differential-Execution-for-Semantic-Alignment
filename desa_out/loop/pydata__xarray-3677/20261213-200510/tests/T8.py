from desa_obs import case, observe
import xarray as xr


ds = xr.Dataset({'a': 0})
right = xr.Dataset({'b': 1})
conflicting = xr.Dataset({'a': 1})
expected = xr.Dataset({'a': 0, 'b': 1})
case('dataset_merge', lambda: ds.merge(right).equals(expected))
case('dataset_conflict', lambda: ds.merge(conflicting))
