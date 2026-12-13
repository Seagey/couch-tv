// vremote: a virtual TV remote for measuring couch-tv on a real Android TV over ADB.
//
// `input keyevent` starts a Java process for every key (about a second on a Shield), so a press
// lands at an unknown moment. vremote is one small native process that registers a remote through
// /dev/uinput (the adb shell user may use it) and presses keys the moment it reads them, printing
// the CLOCK_MONOTONIC time of each press, the same clock SurfaceFlinger's frame times use.
//
// stdin, one command per line:
//   k NAME        press and release a key (up down left right ok enter back home menu play)
//   s MS          sleep MS milliseconds
//   t             print the current monotonic time
//   q             quit
// stdout: "key NAME <ns>" per press (time of the key down), "now <ns>" for t.
//
// Build (static aarch64): zig cc -target aarch64-linux-musl -O2 -o vremote vremote.c
#include <fcntl.h>
#include <linux/uinput.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <time.h>
#include <unistd.h>

static int fd;

static long long now_ns(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (long long)ts.tv_sec * 1000000000LL + ts.tv_nsec;
}

static void emit(int type, int code, int val) {
    struct input_event ie;
    memset(&ie, 0, sizeof ie);
    ie.type = type;
    ie.code = code;
    ie.value = val;
    if (write(fd, &ie, sizeof ie) < 0) perror("write");
}

static void sleep_ms(long ms) {
    struct timespec ts = { ms / 1000, (ms % 1000) * 1000000L };
    nanosleep(&ts, NULL);
}

static const struct { const char *name; int code; } KEYS[] = {
    {"up", KEY_UP}, {"down", KEY_DOWN}, {"left", KEY_LEFT}, {"right", KEY_RIGHT},
    {"ok", KEY_SELECT}, {"enter", KEY_ENTER}, {"back", KEY_BACK}, {"home", KEY_HOMEPAGE},
    {"menu", KEY_MENU}, {"play", KEY_PLAYPAUSE},
};
#define NKEYS (int)(sizeof KEYS / sizeof KEYS[0])

int main(void) {
    setvbuf(stdout, NULL, _IOLBF, 0);
    fd = open("/dev/uinput", O_WRONLY | O_NONBLOCK);
    if (fd < 0) { perror("open /dev/uinput"); return 1; }
    ioctl(fd, UI_SET_EVBIT, EV_KEY);
    ioctl(fd, UI_SET_EVBIT, EV_SYN);
    for (int i = 0; i < NKEYS; i++) ioctl(fd, UI_SET_KEYBIT, KEYS[i].code);
    struct uinput_setup us;
    memset(&us, 0, sizeof us);
    us.id.bustype = BUS_VIRTUAL;
    us.id.vendor = 0x1209;
    us.id.product = 0xc7f0;
    strcpy(us.name, "couch-tv vremote");
    if (ioctl(fd, UI_DEV_SETUP, &us) < 0) { perror("UI_DEV_SETUP"); return 1; }
    if (ioctl(fd, UI_DEV_CREATE) < 0) { perror("UI_DEV_CREATE"); return 1; }
    sleep_ms(800);   // Android's InputReader picks the new device up
    printf("ready %lld\n", now_ns());

    char line[128];
    while (fgets(line, sizeof line, stdin)) {
        char cmd = line[0];
        char *arg = line + 1;
        while (*arg == ' ') arg++;
        arg[strcspn(arg, "\r\n")] = 0;
        if (cmd == 'q') break;
        if (cmd == 's') { sleep_ms(atol(arg)); continue; }
        if (cmd == 't') { printf("now %lld\n", now_ns()); continue; }
        if (cmd == 'k') {
            int code = -1;
            for (int i = 0; i < NKEYS; i++) if (!strcmp(arg, KEYS[i].name)) code = KEYS[i].code;
            if (code < 0) { printf("err unknown key %s\n", arg); continue; }
            long long t = now_ns();
            emit(EV_KEY, code, 1); emit(EV_SYN, SYN_REPORT, 0);
            sleep_ms(40);
            emit(EV_KEY, code, 0); emit(EV_SYN, SYN_REPORT, 0);
            printf("key %s %lld\n", arg, t);
        }
    }
    ioctl(fd, UI_DEV_DESTROY);
    close(fd);
    return 0;
}
