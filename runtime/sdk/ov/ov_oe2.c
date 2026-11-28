// nn::oe functions the game imports that totk-pc-recomp does not replace (ov_system.c has the rest).
#include <string.h>

#include "host.h"
#include "version.h"

// The dump has no control.nacp, which the SDK reads the version from: the version of the copy the game code was
// generated from (version.c).

// void nn::oe::GetDisplayVersion(DisplayVersion *out): char[16]
static void ov_display_version(Cpu *c) {
    char *out = arg_p(c, 0);
    if (!out) return;
    const char *v = rt_version()->display;
    memset(out, 0, 16);
    memcpy(out, v, strlen(v) < 15 ? strlen(v) : 15);
}

// int nn::oe::GetCurrentGraphicsScale(): 0. Orbitals uses it as an index (main+0x53485c) into a table of three factors
// {1.0, 0.88, 0.84} (main+0x77c9f2c, read from the owner's ExeFS by frame_report --resolution, 28/11/2026), multiplies
// its screen percentage console variables by the factor and sets them again. 10, the eden-nx2 notes' value (NX2_NOTES.md
// row 15) returned until then, read past the table: a factor of 4e-39, so a screen percentage of 4e-37. 0 is the first
// factor, 1.0: the percentages as the device profile sets them.
static void ov_graphics_scale(Cpu *c) {
    static int logged;
    if (!logged) logged = 1, rt_log("oe: GetCurrentGraphicsScale -> 0 (factor 1.0 of the game's table)");
    ret_x(c, 0);
}

// Exit-request sections, server maintenance overlay, scale-change notifications: nothing for a host process to do.
static void ov_nothing(Cpu *c) { (void)c; }

HOST_OVERRIDE("_ZN2nn2oe17GetDisplayVersionEPNS0_14DisplayVersionE", ov_display_version);
HOST_OVERRIDE("_ZN2nn2oe23GetCurrentGraphicsScaleEv", ov_graphics_scale);
HOST_OVERRIDE("_ZN2nn2oe31EnterExitRequestHandlingSectionEv", ov_nothing);
HOST_OVERRIDE("_ZN2nn2oe31LeaveExitRequestHandlingSectionEv", ov_nothing);
HOST_OVERRIDE("_ZN2nn2oe40SendServerMaintenanceOverlayNotificationENS_4time9PosixTimeES2_", ov_nothing);
HOST_OVERRIDE("_ZN2nn2oe42SetGraphicsScaleChangedNotificationEnabledEb", ov_nothing);
