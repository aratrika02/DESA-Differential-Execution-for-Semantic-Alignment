from desa_obs import case, observe
import xarray as xr


def run(label, x, y):
    cond = xr.DataArray([True, False], dims='x', attrs={'attr': 'cond'})
    result = xr.where(cond, x, y, keep_attrs=True)
    observe(label + '_values', result.values.tolist())
    return dict(result.attrs)


case('array_data_attrs', lambda: run(
    'array', xr.DataArray([1, 1], dims='x', attrs={'attr': 'x'}),
    xr.DataArray([0, 0], dims='x', attrs={'attr': 'y'}),
))
case('scalar_data_attrs', lambda: run('scalar', 1, 0))
