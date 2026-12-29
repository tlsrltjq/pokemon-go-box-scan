#import "PythonHost.h"

#import <Python/Python.h>

/// boxscan.server.phone, kept for as long as the app lives.
static PyObject *phone = NULL;

static void Fail(NSError **error, NSString *text) {
    if (error != NULL) {
        *error = [NSError errorWithDomain:@"app.boxscan.python" code:1 userInfo:@{NSLocalizedDescriptionKey: text}];
    }
}

/// The Python error that is set, with its traceback, as text; the error is cleared. The caller holds the GIL.
static NSString *Raised(void) {
    PyObject *raised = PyErr_GetRaisedException();
    if (raised == NULL) {
        return @"Python이 까닭 없이 실패했습니다.";
    }
    NSString *text = nil;
    PyObject *traceback = PyImport_ImportModule("traceback");
    PyObject *lines = traceback ? PyObject_CallMethod(traceback, "format_exception", "O", raised) : NULL;
    PyObject *empty = PyUnicode_FromString("");
    PyObject *joined = (lines && empty) ? PyUnicode_Join(empty, lines) : NULL;
    const char *utf8 = joined ? PyUnicode_AsUTF8(joined) : NULL;
    if (utf8 != NULL) {
        text = [NSString stringWithUTF8String:utf8];
    }
    PyErr_Clear();
    if (text == nil) {
        PyObject *shown = PyObject_Repr(raised);
        utf8 = shown ? PyUnicode_AsUTF8(shown) : NULL;
        text = utf8 ? [NSString stringWithUTF8String:utf8] : nil;
        Py_XDECREF(shown);
        PyErr_Clear();
    }
    Py_XDECREF(joined);
    Py_XDECREF(empty);
    Py_XDECREF(lines);
    Py_XDECREF(traceback);
    Py_DECREF(raised);
    return text ?: @"Python의 오류를 글로 옮기지 못했습니다.";
}

@implementation PythonHost

+ (BOOL)startWithHome:(NSString *)home
                 code:(NSString *)code
                cache:(NSString *)cache
              console:(BOOL)console
                error:(NSError **)error {
    if (Py_IsInitialized()) {
        Fail(error, @"Python은 한 번만 켭니다.");
        return NO;
    }
    // The steps of "Adding Python to an iOS project" in the Python documentation: a Python of its own, which
    // reads no settings of the phone or of the environment.
    PyPreConfig preconfig;
    PyConfig config;
    PyPreConfig_InitIsolatedConfig(&preconfig);
    PyConfig_InitIsolatedConfig(&config);
    preconfig.utf8_mode = 1;
    config.use_system_logger = console ? 0 : 1;
    config.buffered_stdio = 0;
    // The app is not Python's to interrupt: signals stay with the app.
    config.install_signal_handlers = 0;
    // A signed app cannot be written into, so the compiled modules go to the app's cache folder. Without them
    // every start compiles each module anew.
    config.write_bytecode = 1;

    PyStatus status = Py_PreInitialize(&preconfig);
    if (!PyStatus_Exception(status)) {
        status = PyConfig_SetBytesString(&config, &config.home, home.fileSystemRepresentation);
    }
    if (!PyStatus_Exception(status)) {
        status = PyConfig_SetBytesString(&config, &config.pycache_prefix, cache.fileSystemRepresentation);
    }
    if (!PyStatus_Exception(status)) {
        status = Py_InitializeFromConfig(&config);
    }
    PyConfig_Clear(&config);
    if (PyStatus_Exception(status)) {
        Fail(error, [NSString stringWithFormat:@"Python을 켜지 못했습니다: %s", status.err_msg ?: "?"]);
        return NO;
    }

    // This thread holds the GIL now. It is given up at the end, and each call takes it for itself.
    //
    // The app's own code goes first on sys.path, now that Python has worked its own paths out. (A path put into
    // the configuration before that is thrown away: since Python 3.11 the paths are worked out only when Python
    // starts, and a list that is not marked as complete is replaced. Seen in the simulator, 2026-12-24.)
    NSString *failed = nil;
    PyObject *paths = PySys_GetObject("path");  // borrowed
    PyObject *own = PyUnicode_DecodeFSDefault(code.fileSystemRepresentation);
    if (paths == NULL || own == NULL || PyList_Insert(paths, 0, own) < 0) {
        failed = PyErr_Occurred() ? Raised() : @"Python의 sys.path를 찾지 못했습니다.";
    }
    Py_XDECREF(own);
    if (failed == nil) {
        phone = PyImport_ImportModule("boxscan.server.phone");
        failed = phone ? nil : Raised();
    }
    PyEval_SaveThread();
    if (failed != nil) {
        Fail(error, failed);
        return NO;
    }
    return YES;
}

+ (nullable NSData *)call:(NSString *)name
                     with:(NSData *)input
                     body:(nullable NSData *)body
                    error:(NSError **)error {
    if (phone == NULL) {
        Fail(error, @"Python이 켜지지 않았습니다.");
        return nil;
    }
    PyGILState_STATE held = PyGILState_Ensure();
    NSData *output = nil;
    NSString *failed = nil;
    PyObject *given = PyBytes_FromStringAndSize(input.bytes, (Py_ssize_t)input.length);
    PyObject *sent = body ? PyBytes_FromStringAndSize(body.bytes, (Py_ssize_t)body.length) : NULL;
    PyObject *answer = NULL;
    if (given != NULL && sent != NULL) {
        answer = PyObject_CallMethod(phone, name.UTF8String, "OO", given, sent);
    } else if (given != NULL && body == nil) {
        answer = PyObject_CallMethod(phone, name.UTF8String, "O", given);
    }
    if (answer == NULL) {
        failed = Raised();
    } else if (PyBytes_Check(answer)) {
        output = [NSData dataWithBytes:PyBytes_AsString(answer) length:(NSUInteger)PyBytes_Size(answer)];
    } else {
        failed = [NSString stringWithFormat:@"boxscan.server.phone.%@이 바이트를 돌려주지 않았습니다.", name];
    }
    Py_XDECREF(answer);
    Py_XDECREF(sent);
    Py_XDECREF(given);
    PyGILState_Release(held);
    if (failed != nil) {
        Fail(error, failed);
    }
    return output;
}

@end
