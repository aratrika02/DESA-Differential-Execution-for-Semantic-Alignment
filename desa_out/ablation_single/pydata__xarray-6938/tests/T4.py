from desa_obs import case, observe
import pandas as pd
import xarray as xr


def scenario():
    idx = pd.MultiIndex.from_arrays([list('aab'), list('yzz')], names=['y1', 'y2'])
    source = xr.Dataset({'v': ('x', [10, 20, 30])}, coords={'x': idx})
    swapped = source.swap_dims(x='y1')
    observe('source_level_dims', list(source.coords['y1'].dims))
    observe('source_sizes', dict(source.sizes))
    observe('result_sizes', dict(swapped.sizes))
    return {name: list(swapped[name].dims) for name in ('v', 'x', 'y1', 'y2')}


case('result_variable_dims', lambda: scenario())
