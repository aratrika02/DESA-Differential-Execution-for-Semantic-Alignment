from desa_obs import case, observe
import xarray as xr

cond = xr.Dataset({'a': ('i', [True, False])}, attrs={'attr': 'cond'})

def run():
    result = xr.where(cond, 1, 0, keep_attrs=True)
    return {'is_dataset': isinstance(result, xr.Dataset), 'values': result['a'].values.tolist(), 'attrs': dict(result.attrs)}

case('dataset_condition', lambda: run())
