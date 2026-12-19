from desa_obs import case, observe
import xarray as xr


def merge_with_coordinates():
    ds = xr.Dataset({'a': ('x', [10, 20])}, coords={'x': [0, 1]})
    coords = {'x': [0, 1], 'tag': ('x', [7, 8])}
    da = xr.DataArray([1, 2], dims='x', coords=coords, name='b')
    expected = xr.Dataset({'a': ('x', [10, 20]), 'b': ('x', [1, 2])}, coords=coords)
    return ds.merge(da).equals(expected)


case('coordinate_merge', lambda: merge_with_coordinates())
