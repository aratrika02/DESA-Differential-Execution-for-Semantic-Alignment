from fault_localization.codegraph import CodeGraph, NO_PATH
from fault_localization.search_api import SearchManager
from fault_localization.tests.fixture_repo import build


def make(tmp_path):
    return CodeGraph(str(build(tmp_path)))


def test_nodes_edges_excludes(tmp_path):
    g = make(tmp_path)
    assert g.ntype("shop/billing/invoice.py::Invoice::total") == "method"
    assert g.ntype("shop/billing/invoice.py::fetch") == "function"          # async included
    assert g.ntype("shop/billing/invoice.py::TAX") == "global_variable"
    assert not any(n.startswith("tests/") for n in g.graph)                  # OrcaLoca exclude
    assert g.parse_failures == ["broken.py"]
    # plain-name call resolved through the import: total -> round_money
    assert g.graph.has_edge("shop/billing/invoice.py::Invoice::total", "shop/utils.py::round_money")
    assert set(g.inverted_index) >= {"Invoice", "total", "helper", "__init__.py"}
    assert "Discount" not in g.inverted_index                               # unique names are not indexed


def test_distance(tmp_path):
    g = make(tmp_path)
    a, b = "shop/billing/invoice.py::Invoice", "shop/billing/invoice.py::Invoice::total"
    assert g.hops(a, b) == 1 and g.hops(b, a) == 1
    m = g.hops_from(b)
    assert m[a] == 1 and m["shop/utils.py::round_money"] == 1
    # siblings are not connected in the directed graph (as in OrcaLoca)
    assert g.hops("shop/billing/invoice.py::Invoice::render", b) == NO_PATH


def test_search_tools(tmp_path):
    sm = SearchManager(make(tmp_path))
    r = sm.search_class("Invoice")
    assert r.startswith("<Disambiguation>") and "legacy.py" in r
    assert sm.frame("search_class", "Invoice").query_type == "disambiguation"
    r = sm.search_class("Invoice", "shop/billing/invoice.py")
    assert "Class Content" in r
    r = sm.search_class("Big")
    assert "Class Skeleton" in r and sm.frame("search_class", "Big").is_skeleton
    r = sm.search_file_contents("big.py")
    assert "File Skeleton" in r
    r = sm.search_method_in_class("Discount", "apply")
    assert "Method Content" in r
    r = sm.search_method_in_class("Invoice", "total")
    assert "Disambiguation" in r
    r = sm.search_callable("round_money")
    assert "Query Type: function" in r
    r = sm.search_callable("Discount")
    assert "Class Content" in r and sm.frame("search_callable", "Discount").search_query.endswith("::Discount")
    r = sm.search_source_code("shop/utils.py", "round(x,   2)")
    assert "def round_money" in r
    assert "shop" in sm.search_file_tree()
    assert sm.call("nope", {}).startswith("Error")


def test_decomposition_inputs(tmp_path):
    sm = SearchManager(make(tmp_path))
    names, codes = sm.class_methods("shop/big.py::Big")
    assert len(names) == 60
    names, _ = sm.file_functions("shop/billing/invoice.py")
    assert "shop/billing/invoice.py::Invoice" in names and "shop/billing/invoice.py::fetch" in names
    names, _ = sm.disambiguous_methods("total", class_name="Invoice")
    assert len(names) == 2
