#include "virtual_adxl.h"
#include <assert.h>

int main(void) {
    VirtualAdxl v = {0};
    AppSample s;
    uint8_t frame[68] = {1,3,10,0,42,0,0,0,255,255,2,0,0,1};
    assert(!VirtualInput(&v, frame, 67, 42));
    assert(!VirtualInput(&v, frame, 68, 41));
    assert(VirtualInput(&v, frame, 68, 42));
    assert(VirtualRead(&v, 1000, &s));
    assert(s.value[0] == -1 && s.value[1] == 2 && s.value[2] == 256);
    assert((s.flags & 10) == 10 && s.sensor == 1);
    assert(!VirtualRead(&v, 10999, &s));
    assert(VirtualRead(&v, 11000, &s) && s.sequence == 2 && s.flags == 9);
    assert(VirtualRead(&v, 91000, &s) && (s.flags & APP_FLAG_GAP));
    VirtualFlush(&v);
    assert(!VirtualRead(&v, 101000, &s));
    for (int i=0; i<5; ++i)
        assert(VirtualInput(&v, frame, 68, 42));
    assert(v.count == 10 && v.gap);
}
