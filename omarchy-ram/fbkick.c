/*
 * Ultra-low-power adaptive MTK fbdev panel commit daemon (fbkick)
 * for Amazon Fire HD 8 (2020, onyx / MT8168).
 *
 * - Monitors touchscreen (/dev/input/event3) via poll() for instant (<1 ms)
 *   wake to 60 Hz on any touch, plus fast uncached-friendly stride-128 hash
 *   of /dev/fb0 (4,096 samples across the screen) for non-touch updates.
 * - Active mode: 60 Hz FBIOPAN_DISPLAY while pixels change (400 ms hold).
 * - Idle mode:   0 FBIOPAN_DISPLAY calls; polls at 12 Hz -> 4 Hz (~0.3% CPU).
 * - Paused mode (SIGUSR2): sleeps with 0 wakeups until SIGUSR1.
 */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <linux/fb.h>
#include <poll.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <time.h>
#include <unistd.h>

static volatile sig_atomic_t g_paused = 0;
static volatile sig_atomic_t g_force_kick = 1;
static volatile sig_atomic_t g_stop = 0;

static void on_sigusr1(int sig) {
    (void)sig;
    g_paused = 0;
    g_force_kick = 1;
}

static void on_sigusr2(int sig) {
    (void)sig;
    g_paused = 1;
}

static void on_sigterm(int sig) {
    (void)sig;
    g_stop = 1;
}

static uint64_t now_ms(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (uint64_t)ts.tv_sec * 1000ULL + (uint64_t)ts.tv_nsec / 1000000ULL;
}

/* Sample 4,096 u64s across /dev/fb0 (~0.8 ms on uncached FB memory). */
static uint64_t hash_fb(const uint64_t *buf, size_t count_u64, size_t phase) {
    uint64_t h = 14695981039346656037ULL;
    for (size_t i = phase; i < count_u64; i += 128) {
        h ^= buf[i];
        h *= 1099511628211ULL;
    }
    return h;
}

static int wait_or_touch(int touch_fd, int timeout_ms) {
    if (touch_fd < 0) {
        struct timespec req = { timeout_ms / 1000, (long)(timeout_ms % 1000) * 1000000L };
        nanosleep(&req, NULL);
        return 0;
    }
    struct pollfd pfd = { .fd = touch_fd, .events = POLLIN };
    int r = poll(&pfd, 1, timeout_ms);
    if (r > 0 && (pfd.revents & POLLIN)) {
        char drain[256];
        while (read(touch_fd, drain, sizeof(drain)) > 0) {}
        return 1;
    }
    return 0;
}

int main(void) {
    struct sigaction sa;
    memset(&sa, 0, sizeof(sa));
    sa.sa_handler = on_sigusr1;
    sigaction(SIGUSR1, &sa, NULL);
    sa.sa_handler = on_sigusr2;
    sigaction(SIGUSR2, &sa, NULL);
    sa.sa_handler = on_sigterm;
    sigaction(SIGTERM, &sa, NULL);
    sigaction(SIGINT, &sa, NULL);

    int fd = -1;
    while (!g_stop && fd < 0) {
        fd = open("/dev/fb0", O_RDWR);
        if (fd < 0)
            usleep(200000);
    }
    if (g_stop)
        return 0;

    struct fb_var_screeninfo vinfo;
    struct fb_fix_screeninfo finfo;
    if (ioctl(fd, FBIOGET_VSCREENINFO, &vinfo) < 0 ||
        ioctl(fd, FBIOGET_FSCREENINFO, &finfo) < 0) {
        perror("fbkick ioctl");
        return 1;
    }

    size_t vis_bytes = (size_t)finfo.line_length * (size_t)vinfo.yres;
    if (vis_bytes == 0 || vis_bytes > finfo.smem_len)
        vis_bytes = finfo.smem_len;

    void *fbmem = mmap(NULL, vis_bytes, PROT_READ, MAP_SHARED, fd, 0);
    if (fbmem == MAP_FAILED) {
        perror("fbkick mmap");
        return 1;
    }

    int touch_fd = open("/dev/input/event3", O_RDONLY | O_NONBLOCK);

    const uint64_t *fb64 = (const uint64_t *)fbmem;
    size_t count_u64 = vis_bytes / sizeof(uint64_t);

    uint64_t prev_hash = 0;
    uint64_t last_change_ms = now_ms();

    while (!g_stop) {
        if (g_paused) {
            pause();
            if (g_stop)
                break;
            if (g_paused)
                continue;
            last_change_ms = now_ms();
            g_force_kick = 1;
        }

        uint64_t t = now_ms();
        uint64_t h = hash_fb(fb64, count_u64, 0);
        int dirty = (h != prev_hash) || g_force_kick;

        if (dirty) {
            prev_hash = h;
            g_force_kick = 0;
            last_change_ms = t;
            ioctl(fd, FBIOPAN_DISPLAY, &vinfo);
            if (wait_or_touch(touch_fd, 16))
                g_force_kick = 1;
        } else {
            uint64_t idle = t - last_change_ms;
            int wait_ms = (idle < 400) ? 16 : (idle < 3000) ? 80 : 250;
            if (wait_or_touch(touch_fd, wait_ms)) {
                last_change_ms = now_ms();
                g_force_kick = 1;
            }
        }
    }

    if (touch_fd >= 0)
        close(touch_fd);
    munmap(fbmem, vis_bytes);
    close(fd);
    return 0;
}
