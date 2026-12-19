from desa_obs import case, observe
import numpy as np
import xarray as xr


def run():
    ds = xr.Dataset(coords={'a': np.array([12, -3], dtype='i4'),
                            'c': np.array([7, 4, 9], dtype='i2')})
    st = ds.stack(b=('a', 'c'))
    a, c = st['a'].values, st['c'].values
    observe('a_dtype', a.dtype.name)
    observe('c_dtype', c.dtype.name)
    observe('level_pairs', [list(pair) for pair in zip(a.tolist(), c.tolist())])


case('two_levels', lambda: run())
