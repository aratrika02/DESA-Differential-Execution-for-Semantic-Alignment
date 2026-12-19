from desa_obs import case, observe
from collections import Counter
from docutils import nodes
from sphinx.builders.gettext import Catalog


def count_references():
    catalog = Catalog()
    brush = ('physics/dynamic_paint/brush.rst', 0)
    canvas = ('physics/dynamic_paint/canvas.rst', 0)
    positions = ([('movie_clip/tracking/clip/toolbar/solve.rst', 96)]
                 + [brush, canvas] * 4 + [canvas] * 2
                 + [('physics/fluid/type/domain/cache.rst', 0)])
    for i, (source, line) in enumerate(positions):
        origin = nodes.paragraph()
        origin.source, origin.line, origin.uid = '../../manual/' + source, line, f'uid{i}'
        catalog.add('Shared label', origin)
    message, = catalog
    return dict(sorted(Counter(f'{source}:{line}' for source, line in message.locations).items()))


case('reference_counts', lambda: count_references())