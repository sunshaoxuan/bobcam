#include "signalsmith-stretch.h"

using Effect = signalsmith::stretch::SignalsmithStretch<float>;

extern "C" {
__declspec(dllexport) Effect *pitch_create(int rate) {
    auto *effect = new Effect();
    effect->presetDefault(1, rate);
    return effect;
}
__declspec(dllexport) int pitch_delay(Effect *effect) {
    return effect->inputLatency() + effect->outputLatency();
}
__declspec(dllexport) void pitch_run(Effect *effect, float *in, float *out, int n, float pitch) {
    effect->setTransposeSemitones(pitch);
    effect->process(&in, n, &out, n);
}
__declspec(dllexport) void pitch_free(Effect *effect) {
    delete effect;
}
}
