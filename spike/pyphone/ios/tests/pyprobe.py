"""What Briefcase's test mode starts inside the app (`briefcase run iOS --test` runs the module tests.<app>).
boot.main() ends with the line that test mode waits for; leaving with its code closes the app."""
import sys

from pyprobe import about, boot

if __name__ == "__main__":
    about.main()
    sys.exit(boot.main())
