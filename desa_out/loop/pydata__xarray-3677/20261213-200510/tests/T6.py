from desa_obs import case, observe
import xarray as xr


def merge_left():
    ds = xr.Dataset({'a': ('x', [10, 20])}, coords={'x': [0, 1]})
    da = xr.DataArray([30, 40], dims='x', coords={'x': [1, 2]}, name='b')
    expected = xr.Dataset({'a': ('x', [10, 20]), 'b': ('x', [-9, 30])}, coords={'x': [0, 1]})
    return ds.merge(da, join='left', fill_value=-9).equals(expected)


case('left_join_with_fill', lambda: merge_left())
