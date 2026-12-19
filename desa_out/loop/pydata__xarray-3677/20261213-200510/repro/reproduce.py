import xarray as xr

ds = xr.Dataset({"a": 0})
da = xr.DataArray(1, name="b")

expected = xr.merge([ds, da])
print("xr.merge([ds, da]) works:")
print(expected)
print()

try:
    actual = ds.merge(da)
except AttributeError as e:
    print("ds.merge(da) raised AttributeError: {}".format(e))
    print("BUG_REPRODUCED")
else:
    print("ds.merge(da) returned:")
    print(actual)
    print("BUG_NOT_REPRODUCED")
