"""What Briefcase's test mode starts inside the app (`briefcase run iOS --test` runs the module tests.<app>).
boot.main() ends with the line that test mode waits for; leaving with its code closes the app."""
import os
import sys

from pyprobe import about, boot

if __name__ == "__main__":
    about.main()
    if os.environ.get("PYPROBE_ONLY") == "servers":  # a start of its own: can the app serve itself over a socket
        about.servers()
        sys.exit(0)
    sys.exit(boot.main())
