from desa_obs import case, observe
import xarray as xr


def scenario():
    source = xr.DataArray([0, 1], dims='x', coords={'x': ['a', 'b'], 'y': ('x', [0, 1])})
    before = source.copy(deep=True)
    expected = xr.DataArray([0, 1], dims='y', coords={'x': ('y', ['a', 'b']), 'y': [0, 1]})
    observe('mapping_result_matches_expected', source.swap_dims({'x': 'y'}).identical(expected))
    observe('keyword_result_matches_expected', source.swap_dims(x='y').identical(expected))
    observe('source_unchanged', source.identical(before))


case('dataarray_swap_forms', lambda: scenario())
