from desa_obs import case, observe
import xarray as xr


def scenario():
    source = xr.Dataset(
        {'v': ('x', [1, 2, 3])},
        coords={'y1': ('x', list('aab')), 'y2': ('x', list('yzz'))},
    ).set_index(x=['y1', 'y2'])
    result = source.swap_dims({'x': 'y1'})
    observe('source_level_dims', list(source['y1'].dims))
    observe('result_sizes', dict(result.sizes))


case('swap_to_multiindex_level', lambda: scenario())
