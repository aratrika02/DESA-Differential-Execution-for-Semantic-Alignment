"""Builds a tiny repository for the tests."""
from pathlib import Path


def build(root: Path) -> Path:
    pkg = root / "shop"
    (pkg / "billing").mkdir(parents=True)
    (root / "tests").mkdir()
    (pkg / "__init__.py").write_text("")
    (pkg / "billing" / "__init__.py").write_text("")
    (pkg / "utils.py").write_text(
        "def round_money(x):\n    return round(x, 2)\n\n"
        "def helper():\n    return 1\n")
    (pkg / "billing" / "invoice.py").write_text(
        "from shop.utils import round_money\n\n"
        "TAX = 0.2\n\n"
        "class Invoice:\n"
        "    \"\"\"An invoice.\"\"\"\n"
        "    def total(self, items):\n"
        "        return round_money(sum(items) * (1 + TAX))\n\n"
        "    def render(self):\n"
        "        return 'inv'\n\n"
        "class Discount:\n"
        "    def apply(self, x):\n"
        "        return x\n\n"
        "async def fetch():\n    return None\n")
    # duplicate class name and duplicate method name in another file
    (pkg / "billing" / "legacy.py").write_text(
        "class Invoice:\n"
        "    def total(self, items):\n"
        "        return sum(items)\n\n"
        "def helper():\n    return 2\n")
    # a big class (>100 lines) and a big file (>200 lines)
    big = ["class Big:"]
    for i in range(60):
        big += [f"    def m{i}(self):", f"        return {i}"]
    big += [""] + [f"def f{i}():\n    return {i}\n" for i in range(50)]
    (pkg / "big.py").write_text("\n".join(big) + "\n")
    (root / "tests" / "test_x.py").write_text("def test_a():\n    pass\n")
    (root / "broken.py").write_text("def x(:\n")
    return root
