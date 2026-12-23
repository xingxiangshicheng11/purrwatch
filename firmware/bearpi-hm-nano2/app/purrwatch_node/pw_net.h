/*
 * PurrWatch networking helpers for BearPi-HM Nano 2 (WS63E):
 *   - 2.4 GHz Wi-Fi station connection with bounded timeouts
 *   - monotonic uptime in milliseconds
 *   - non-blocking SNTP state machine used to seed the Unix timestamp for telemetry
 */
#ifndef PW_NET_H
#define PW_NET_H

#include <stdint.h>

/* Returns 0 when the station is connected and DHCP is bound; -1 otherwise. */
int PwNetEnsureWifi(const char *ssid, const char *psk);

/* Monotonic milliseconds since boot (wrap-safe for subtraction). */
uint32_t PwUptimeMs(void);

/*
 * Configure non-blocking SNTP. server1/server2 are dotted IPv4 literals; an
 * invalid or NULL server is skipped. The first attempt starts on the next
 * PwTimePoll() call. timeout_ms is per-server; retry_ms is measured from the
 * start of a failed round to the start of the next round (default 60 s).
 * Call this once during boot. It does not open sockets or block.
 */
void PwTimeStart(const char *server1, const char *server2, uint32_t timeout_ms, uint32_t retry_ms);

/*
 * Drive SNTP without blocking. Call from the main loop after Wi-Fi is up.
 * Returns immediately; opens a UDP socket, sends a request, checks for a
 * reply, advances to the next server or schedules the next round as needed.
 * Once synchronized it does nothing.
 */
void PwTimePoll(void);

/* True after PwTimePoll has successfully applied an SNTP response. */
int PwTimeIsSynced(void);

/*
 * Unix epoch milliseconds from the synchronized base, or gettimeofday as a
 * fallback before the first successful sync. The result never moves backwards
 * relative to previously returned values (monotonic guard).
 */
uint64_t PwEpochMs(void);

#endif /* PW_NET_H */
