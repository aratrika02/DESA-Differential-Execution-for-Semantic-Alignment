from desa_obs import case, observe
import numpy as np
import xarray as xr


def run():
    ds = xr.Dataset({'v': (('a', 'c'), [[0, 1, 2], [3, 4, 5]])},
                    coords={'a': np.array([2, 7], dtype='i4'), 'c': [10, 20, 30]})
    restored = ds.stack(z=('a', 'c')).unstack('z')
    observe('roundtrip_labels', {name: restored[name].values.tolist() for name in ('a', 'c')})
    observe('roundtrip_a_dtype', str(restored['a'].values.dtype))
    v = restored['v']
    observe('roundtrip_data', {'dims': list(v.dims), 'values': v.values.tolist()})


case('roundtrip', lambda: run())
