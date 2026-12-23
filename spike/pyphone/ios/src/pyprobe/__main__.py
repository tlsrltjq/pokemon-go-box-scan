"""A plain start of the app (`briefcase run iOS`): unpacks the repository it carries and runs the probe."""
import os
import sys

from pyprobe import about, boot

if __name__ == "__main__":
    about.main()
    if os.environ.get("PYPROBE_ONLY") == "servers":  # a start of its own: can the app serve itself over a socket
        about.servers()
        sys.exit(0)
    sys.exit(boot.main())
