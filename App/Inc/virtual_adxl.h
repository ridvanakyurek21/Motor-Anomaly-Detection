/* Only included in the explicitly selected demonstration build.
 * Caller serializes input, reset and read with FreeRTOS critical sections. */
#pragma once
#include "app_core.h"
#include <string.h>

typedef struct {
    int16_t xyz[40][3];
    unsigned head, count;
    uint64_t next;
    uint32_t sequence;
    bool gap;
} VirtualAdxl;

static inline void VirtualFlush(VirtualAdxl *v)
{
    v->head = v->count = 0;
    v->next = 0;
    v->gap = true;
}

static inline bool VirtualInput(VirtualAdxl *v, const uint8_t *p, unsigned n, uint32_t boot)
{
    if (n != 68 || p[0] != 1 || p[1] != 3 || p[2] != 10 || p[3] || AppGet32(p+4) != boot)
        return false;
    if (v->count > 30)
        VirtualFlush(v);
    for (unsigned i = 0; i < 10; ++i) {
        memcpy(v->xyz[(v->head + v->count) % 40], p+8+6*i, 6);
        ++v->count;
    }
    return true;
}

static inline int VirtualRead(VirtualAdxl *v, uint64_t us, AppSample *s)
{
    if (!v->count || us < v->next)
        return 0;
    if (!v->next || us - v->next > 20000) {
        v->next = us;
        v->gap = true;
    }
    *s = (AppSample){.sensor=APP_SENSOR_ADXL, .sequence=++v->sequence,
                    .flags=8 | APP_FLAG_TIME_ESTIMATED | (v->gap ? APP_FLAG_GAP : 0),
                    .timestamp_us=v->next};
    for (unsigned j=0; j<3; ++j)
        s->value[j] = v->xyz[v->head][j];
    v->head = (v->head+1)%40;
    --v->count;
    v->next += 10000;
    v->gap = false;
    return 1;
}
