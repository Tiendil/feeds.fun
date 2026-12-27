<!-- [[[cog
from pathlib import Path

import cog

from harness_tools.agents_md import embedded_specifications
from harness_tools.project import discover_checkout

cog.out(embedded_specifications(discover_checkout(Path.cwd())))
]]] -->
<!-- [[[end]]] -->
