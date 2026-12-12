#define _POSIX_C_SOURCE 200809L
#include <errno.h>
#include <inttypes.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

static uint64_t workload(uint64_t x, uint64_t iterations)
{
    for (uint64_t i = 0; i < iterations; ++i) {
        x ^= x << 13;
        x ^= x >> 7;
        x ^= x << 17;
    }
    return x;
}

int main(int argc, char **argv)
{
    if (argc == 2 && strcmp(argv[1], "--background") == 0) {
        volatile uint64_t state = workload(1, 65536);
        puts("ready");
        fflush(stdout);
        for (;;)
            state = workload(state, 65536);
    }
    if (argc != 2 || argv[1][0] < '1' || argv[1][0] > '9') {
        fprintf(stderr, "Usage: %s ITERATIONS\n", argv[0]);
        return 2;
    }
    char *end;
    errno = 0;
    uint64_t iterations = strtoull(argv[1], &end, 10);
    if (errno || *end) {
        fprintf(stderr, "Invalid iteration count\n");
        return 2;
    }

    struct timespec start, stop;
    if (clock_gettime(CLOCK_MONOTONIC, &start) != 0)
        return 1;
    uint64_t checksum = workload(1, iterations);
    if (clock_gettime(CLOCK_MONOTONIC, &stop) != 0)
        return 1;
    double seconds = (double)(stop.tv_sec - start.tv_sec)
                   + (stop.tv_nsec - start.tv_nsec) / 1e9;
    printf("%.9f,%" PRIu64 "\n", seconds, checksum);
    return 0;
}

