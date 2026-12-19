from desa_obs import case, observe
import xarray as xr


def scenario():
    original = xr.Dataset({'x': [1, 2, 3], 'y': ('x', list('abc')), 'z': 42})
    before = original.copy(deep=True)
    expected = xr.Dataset({'z': 42}, coords={'x': ('y', [1, 2, 3]), 'y': list('abc')})
    actual = original.swap_dims({'x': 'y'})
    observe('plain_source_unchanged', bool(original.identical(before)))
    observe('plain_result_identical', bool(actual.identical(expected)))
    observe('plain_index_matches', bool(actual.xindexes['y'].equals(expected.xindexes['y'])))
    return bool(actual.swap_dims({'y': 'x'}).identical(before.set_coords('y')))


case('round_trip', lambda: scenario())
