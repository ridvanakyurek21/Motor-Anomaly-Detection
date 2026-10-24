#ifndef APP_DEBUG_H
#define APP_DEBUG_H
void AppLog(const char *tag, const char *format, ...) __attribute__((format(printf, 2, 3)));
void AppFault(const char *reason) __attribute__((noreturn));
#endif
