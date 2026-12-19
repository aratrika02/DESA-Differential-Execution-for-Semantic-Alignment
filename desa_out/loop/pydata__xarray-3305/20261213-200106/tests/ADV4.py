from desa_obs import case, observe
import numpy as np
from xarray import Variable


def make():
    return Variable(("x", "y"), np.arange(6.0).reshape(2, 3), {"units": "K"})


def keep():
    return dict(make().quantile(0.5, dim="x", keep_attrs=True).attrs)


def default():
    out = make().quantile(0.5, dim="x")
    observe("var_default_dims", list(out.dims))
    observe("var_default_values", out.values.tolist())
    return dict(out.attrs)


def vector():
    out = make().quantile([0.25, 0.75], dim="x")
    return list(out.dims)


case("var_keep_attrs", keep)
case("var_default_attrs", default)
case("var_vector_dims", vector)
