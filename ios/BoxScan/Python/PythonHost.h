#import <Foundation/Foundation.h>

NS_ASSUME_NONNULL_BEGIN

/// The Python that the app carries (Python.xcframework), reached through its C interface. Swift calls two things:
/// start it once, then call a function of boxscan/server/phone.py with bytes and get bytes back. In Objective-C
/// because Python's C interface is made of macros that Swift does not read.
@interface PythonHost : NSObject

/// Starts Python and loads boxscan.server.phone. Call it once, on a thread with a large stack that stays alive
/// (Python takes that thread as its main one). `home` holds Python's standard library, `code` holds boxscan/, and
/// Python keeps the modules it has compiled under `cache`. With `console`, what Python prints goes to the app's
/// own output and not to the system log.
+ (BOOL)startWithHome:(NSString *)home
                 code:(NSString *)code
                cache:(NSString *)cache
              console:(BOOL)console
                error:(NSError **)error NS_SWIFT_NAME(start(home:code:cache:console:));

/// Calls boxscan.server.phone.<name>(input), or <name>(input, body) when there is a body, and gives the bytes it
/// returns. From any thread, also several at once. A Python error comes back as the error, with its traceback as the
/// description.
+ (nullable NSData *)call:(NSString *)name
                     with:(NSData *)input
                     body:(nullable NSData *)body
                    error:(NSError **)error NS_SWIFT_NAME(call(_:with:body:));

@end

NS_ASSUME_NONNULL_END
