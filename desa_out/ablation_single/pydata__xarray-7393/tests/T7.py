from desa_obs import case, observe
import numpy as np
import xarray as xr


def source():
    ds = xr.Dataset({'b': (('x', 'y'), [[0, 1], [2, 3]])},
                    coords={'x': np.array([0, 1], dtype='i8'), 'y': ['a', 'b']})
    ds['x'].attrs['foo'] = 'bar'
    return ds


def with_index():
    stacked = source().stack(z=('x', 'y'))
    observe('stacked_tuples', [[int(x), str(y)] for x, y in stacked['z'].values.tolist()])
    observe('x_attrs', dict(stacked['x'].attrs))
    observe('index_names', list(stacked.xindexes))


def without_index():
    stacked = source().stack(z=('x', 'y'), create_index=False)
    return {'indexes': list(stacked.xindexes), 'values': stacked['b'].values.tolist()}


case('with_index', lambda: with_index())
case('without_index', lambda: without_index())
