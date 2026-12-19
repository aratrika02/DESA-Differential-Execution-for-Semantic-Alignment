from desa_obs import case, observe
from docutils import nodes
from sphinx.builders.gettext import Catalog


def collect():
    catalog = Catalog()
    hair = ('../../manual/modeling/hair.rst', 0)
    positions = [hair, hair, hair, ('../../manual/modeling/metas/properties.rst', 92)]
    for i, (source, line) in enumerate(positions, 1):
        origin = nodes.paragraph()
        origin.source, origin.line, origin.uid = source, line, f'uid{i}'
        catalog.add('Type', origin)
    message, = catalog
    observe('locations', sorted([source, line] for source, line in message.locations))
    observe('uuids', sorted(message.uuids))


case('catalog_type', lambda: collect())