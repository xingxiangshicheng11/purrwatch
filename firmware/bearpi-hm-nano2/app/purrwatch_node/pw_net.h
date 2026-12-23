/*
 * PurrWatch networking helpers for BearPi-HM Nano 2 (WS63E):
 *   - 2.4 GHz Wi-Fi station connection with bounded timeouts
 *   - monotonic uptime in milliseconds
 *   - a minimal SNTP client used only to seed the Unix timestamp for telemetry
 */
#ifndef PW_NET_H
#define PW_NET_H

#include <stdint.h>

/* Returns 0 when the station is connected and DHCP is bound; -1 otherwise. */
int PwNetEnsureWifi(const char *ssid, const char *psk);

/* Monotonic milliseconds since boot (wrap-safe for subtraction). */
uint32_t PwUptimeMs(void);

/* Blocking SNTP request (UDP/123). Returns 0 and records the clock offset on success. */
int PwTimeSync(const char *server_ip, uint32_t timeout_ms);

/* True after PwTimeSync has succeeded at least once. */
int PwTimeIsSynced(void);

/* Unix epoch milliseconds from the synced base, or gettimeofday as fallback. */
uint64_t PwEpochMs(void);

#endif /* PW_NET_H */
