"""Zero-config root entry point for the Pathos MCP server."""

import os
import sys

_ROOT = os.path.dirname(os.path.abspath(__file__))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from pathos_mcp.server import main, mcp  # noqa: E402

__all__ = ["main", "mcp"]

if __name__ == "__main__":
    main()
