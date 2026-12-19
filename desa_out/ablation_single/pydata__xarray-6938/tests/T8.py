from desa_obs import case, observe
import numpy as np
import xarray as xr


def extracted():
    lev = np.arange(11) * 10
    ds = xr.Dataset({'y': ('z', np.arange(11)), 'lev': ('z', lev)})
    source = ds.swap_dims(z='lev').rename_dims(lev='z').reset_index('lev').reset_coords()
    array = source['lev']
    swapped = array.swap_dims(z='lev')
    observe('parent_lev_dims', list(source['lev'].dims))
    observe('array_lev_dims', list(array.dims))
    return bool(swapped.identical(xr.DataArray(lev, dims='lev', name='lev')))


def promote_coordinate():
    array = xr.DataArray([0, 1], dims='x', coords={'x': ['a', 'b'], 'y': ('x', [0, 1])})
    expected = xr.DataArray([0, 1], dims='y', coords={'x': ('y', ['a', 'b']), 'y': [0, 1]})
    return bool(array.swap_dims({'x': 'y'}).identical(expected))


case('extracted_array_result', lambda: extracted())
case('array_coordinate_promotion', lambda: promote_coordinate())
