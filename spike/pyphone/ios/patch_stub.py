"""Adds a stopwatch to the app's launcher (the main.m that Briefcase generates): how long it takes from the start
of the process and of main() until the Python interpreter is ready to run the app's module. The app then prints
    PYPROBE {"kind":"host","what":"python start","seconds":...,"process_to_main":...,"main_to_initialize":...,
             "initialize":...}
where seconds = main_to_initialize + initialize, and process_to_main is the time before main() (loading the app).

python patch_stub.py PATH/main.m     exit 1, and no change, when the launcher does not look as expected.
"""
import sys
from pathlib import Path

MARK = "pyprobe_now"

INCLUDE = "#include <dlfcn.h>\n"
CLOCK = """#include <sys/sysctl.h>
#include <sys/time.h>
#include <unistd.h>

// Added for the probe (spike/pyphone/ios/patch_stub.py): the clock for the time the interpreter takes to start.
static double pyprobe_now(void) {
    struct timeval now;
    gettimeofday(&now, NULL);
    return (double) now.tv_sec + (double) now.tv_usec / 1000000.0;
}

// When the system made this process, or 0 when it does not say.
static double pyprobe_process_start(void) {
    struct kinfo_proc about;
    size_t size = sizeof(about);
    int name[4] = {CTL_KERN, KERN_PROC, KERN_PROC_PID, getpid()};
    if (sysctl(name, 4, &about, &size, NULL, 0) != 0 || size == 0) {
        return 0;
    }
    return (double) about.kp_proc.p_starttime.tv_sec + (double) about.kp_proc.p_starttime.tv_usec / 1000000.0;
}
"""

MAIN = "int main(int argc, char *argv[]) {\n    int ret = 0;\n"
AT_MAIN = "    double pyprobe_main = pyprobe_now();\n    double pyprobe_init = pyprobe_main;\n"

INITIALIZE = '        NSLog(@"Initializing Python runtime...");\n'
AT_INITIALIZE = "        pyprobe_init = pyprobe_now();\n"

RUN = "            // Invoke the app module\n            result = PyObject_Call(module_attr, method_args, NULL);\n"
AT_RUN = """            {
                double pyprobe_ready = pyprobe_now();
                double pyprobe_process = pyprobe_process_start();
                NSString *pyprobe_line = [NSString stringWithFormat:
                    @"PYPROBE {\\"kind\\":\\"host\\",\\"what\\":\\"python start\\",\\"seconds\\":%.3f,"
                    @"\\"process_to_main\\":%.3f,\\"main_to_initialize\\":%.3f,\\"initialize\\":%.3f}",
                    pyprobe_ready - pyprobe_main,
                    pyprobe_process > 0 ? pyprobe_main - pyprobe_process : -1.0,
                    pyprobe_init - pyprobe_main,
                    pyprobe_ready - pyprobe_init];
                if (console_output) {
                    printf("%s\\n", [pyprobe_line UTF8String]);
                    fflush(stdout);
                } else {
                    NSLog(@"%@", pyprobe_line);
                }
            }
"""


def patched(text: str) -> str:
    for anchor in (INCLUDE, MAIN, INITIALIZE, RUN, "    BOOL console_output;\n"):
        if text.count(anchor) != 1:
            raise ValueError(f"expected exactly one {anchor.strip().splitlines()[0]!r}, found {text.count(anchor)}")
    text = text.replace(INCLUDE, INCLUDE + CLOCK)
    text = text.replace(MAIN, MAIN + AT_MAIN)
    text = text.replace(INITIALIZE, AT_INITIALIZE + INITIALIZE)
    return text.replace(RUN, AT_RUN + RUN)


if __name__ == "__main__":
    path = Path(sys.argv[1])
    source = path.read_bytes().decode("utf-8")  # bytes: the line ends stay as they are
    if MARK in source:
        print(f"{path.name}: the stopwatch is already there")
        sys.exit(0)
    try:
        path.write_bytes(patched(source).encode("utf-8"))
    except ValueError as problem:
        print(f"{path.name}: not changed, {problem}")
        sys.exit(1)
    print(f"{path.name}: stopwatch added")
