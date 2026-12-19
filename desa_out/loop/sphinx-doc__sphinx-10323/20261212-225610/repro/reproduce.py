"""Reproduce: literalinclude :prepend: loses its leading whitespace.

The issue reports that the leading whitespace of the ``:prepend:`` (and
``:append:``) option value is stripped, so the prepended line cannot be
aligned with the included code.
"""
import os
import shutil
import tempfile

from docutils import nodes

from sphinx.application import Sphinx

POM = """<?xml version="1.0" encoding="UTF-8"?>
<project>
  <build>
    <plugins>
      <plugin>
        <groupId>org.apache.maven.plugins</groupId>
        <artifactId>maven-compiler-plugin</artifactId>
      </plugin>
      <plugin>
        <groupId>com.github.ekryd.sortpom</groupId>
        <artifactId>sortpom-maven-plugin</artifactId>
        <version>2.15.0</version>
      </plugin>
    </plugins>
  </build>
</project>
"""

INDEX = """hello world
===========

Code examples:

.. literalinclude:: pom.xml
   :language: xml
   :prepend:       <plugin>
   :start-at: <groupId>com.github.ekryd.sortpom</groupId>
   :end-at: </plugin>
"""

tmp = tempfile.mkdtemp()
try:
    srcdir = os.path.join(tmp, 'src')
    outdir = os.path.join(tmp, 'out')
    doctreedir = os.path.join(tmp, 'doctrees')
    os.makedirs(srcdir)

    with open(os.path.join(srcdir, 'conf.py'), 'w') as f:
        f.write("master_doc = 'index'\n")
    with open(os.path.join(srcdir, 'pom.xml'), 'w') as f:
        f.write(POM)
    with open(os.path.join(srcdir, 'index.rst'), 'w') as f:
        f.write(INDEX)

    app = Sphinx(srcdir, srcdir, outdir, doctreedir, 'text',
                 status=None, warning=None)
    app.build()

    doctree = app.env.get_doctree('index')
    blocks = list(doctree.findall(nodes.literal_block))
    assert len(blocks) == 1, blocks
    content = blocks[0].astext()
    lines = content.splitlines()

    print('--- literalinclude output (repr of each line) ---')
    for line in lines:
        print(repr(line))
    print('--- end ---')

    first = lines[0]
    expected = '      <plugin>'  # 6 spaces, as requested by the issue
    print('first line of the included block: %r' % first)
    print('expected first line:              %r' % expected)

    if first != expected:
        print('BUG_REPRODUCED')
    else:
        print('BUG_NOT_REPRODUCED')
finally:
    shutil.rmtree(tmp)
