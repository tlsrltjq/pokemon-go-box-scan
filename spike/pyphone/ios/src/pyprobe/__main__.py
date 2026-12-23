"""A plain start of the app (`briefcase run iOS`): unpacks the repository it carries and runs the probe."""
import sys

from pyprobe import boot

if __name__ == "__main__":
    sys.exit(boot.main())
