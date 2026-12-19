from desa_obs import case, observe
import xarray as xr


def scenario():
    source = xr.Dataset({'a': ('x', [5, 7]), 'b': ('x', [0.1, 2.4])},
                        coords={'x': ['a', 'b'], 'y': ('x', [0, 1])})
    before = source.copy(deep=True)
    first = source.swap_dims({'x': 'y'})
    second = source.swap_dims({'x': 'z'})
    expected_first = xr.Dataset({'a': ('y', [5, 7]), 'b': ('y', [0.1, 2.4])},
                                coords={'x': ('y', ['a', 'b']), 'y': [0, 1]})
    expected_second = xr.Dataset({'a': ('z', [5, 7]), 'b': ('z', [0.1, 2.4])},
                                 coords={'x': ('z', ['a', 'b']), 'y': ('z', [0, 1])})
    observe('existing_coordinate_result', bool(first.identical(expected_first)))
    observe('documented_source_unchanged', bool(source.identical(before)))
    return bool(second.identical(expected_second))


case('no_coordinate_result', lambda: scenario())
