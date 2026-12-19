from desa_obs import case, observe
import xarray as xr


def scenario():
    source = xr.Dataset({'x': [1, 2, 3], 'y': ('x', list('abc')), 'z': 42})
    before = source.copy(deep=True)
    expected = xr.Dataset({'z': 42}, coords={'x': ('y', [1, 2, 3]), 'y': list('abc')})
    result = source.swap_dims({'x': 'y'})
    observe('source_unchanged', source.identical(before))
    observe('result_matches_expected', result.identical(expected))
    observe('roundtrip_matches_expected', result.swap_dims({'y': 'x'}).identical(before.set_coords('y')))


case('plain_data_variable_swap', lambda: scenario())
