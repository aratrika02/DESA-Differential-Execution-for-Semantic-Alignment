from desa_obs import case, observe
from docutils import nodes
from sphinx.builders.gettext import Catalog


def collect():
    catalog = Catalog()
    origin = nodes.paragraph()
    origin.source, origin.line, origin.uid = 'index.rst', 4, ''
    for text in ('First label', 'Second label'):
        catalog.add(text, origin)
    return {message.text: [list(location) for location in message.locations]
            for message in sorted(catalog, key=lambda item: item.text)}


case('locations_by_message', lambda: collect())