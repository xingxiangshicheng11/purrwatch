#include <errno.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/time.h>
#include <unistd.h>

#include "cmsis_os2.h"
#include "lwip/ip_addr.h"
#include "lwip/netif.h"
#include "lwip/netifapi.h"
#include "lwip/nettool/misc.h"
#include "lwip/sockets.h"
#include "wifi_device.h"
#include "wifi_error_code.h"

#include "pw_net.h"

#define PW_WIFI_PORT "wlan0"
#define PW_SCAN_STEP_MS 100U
#define PW_SCAN_STEPS 100U      /* 10 s */
#define PW_CONNECT_STEPS 150U   /* 15 s */
#define PW_DHCP_STEPS 150U      /* 15 s */
#define PW_NTP_PACKET_LEN 48U
#define PW_NTP_EPOCH_OFFSET 2208988800ULL
#define PW_TIME_MAX_SERVERS 2
#define PW_TIME_SERVER_LEN 16U
#define PW_TIME_SNTP_PORT 123U

typedef enum {
    PW_TIME_IDLE = 0,
    PW_TIME_WAIT_REPLY,
    PW_TIME_DONE
} pw_time_state_t;

static int g_wifi_registered = 0;
static volatile int g_scan_done = 0;
static volatile int g_scan_count = 0;
static volatile int g_connect_result = 0; /* 0 pending, 1 ok, -1 failed */
static WifiEvent g_wifi_event = { 0 };
static struct netif *g_wlan_netif = NULL;

static uint32_t g_tick_freq = 0;

static char g_ntp_servers[PW_TIME_MAX_SERVERS][PW_TIME_SERVER_LEN];
static int g_ntp_server_count = 0;
static uint32_t g_ntp_timeout_ms = 1500U;
static uint32_t g_ntp_retry_ms = 60000U;
static int g_ntp_fd = -1;
static int g_ntp_server_index = 0;
static pw_time_state_t g_time_state = PW_TIME_DONE;
static uint32_t g_time_cycle_start_ms = 0;
static uint32_t g_time_request_ms = 0;
static uint32_t g_time_next_attempt_ms = 0;
static int g_time_synced = 0;
static uint64_t g_time_base_epoch_ms = 0;
static uint32_t g_time_base_uptime_ms = 0;
static uint64_t g_time_last_epoch_ms = 0;

static void OnWifiScanStateChanged(int state, int size)
{
    (void)state;
    g_scan_count = (size > 0) ? size : 0;
    /* A completed scan with zero networks must also release the waiter. */
    g_scan_done = 1;
}

static void OnWifiConnectionChanged(int state, WifiLinkedInfo *info)
{
    (void)info;
    g_connect_result = (state == WIFI_STATE_AVAILABLE) ? 1 : -1;
}

static void OnHotspotStaJoin(StationInfo *info)
{
    (void)info;
}

static void OnHotspotStaLeave(StationInfo *info)
{
    (void)info;
}

static void OnHotspotStateChanged(int state)
{
    (void)state;
}

uint32_t PwUptimeMs(void)
{
    uint32_t freq = g_tick_freq;
    uint32_t tick;
    if (freq == 0U) {
        freq = osKernelGetTickFreq();
        if (freq == 0U) {
            freq = 100U;
        }
        g_tick_freq = freq;
    }
    tick = osKernelGetTickCount();
    return (uint32_t)(((uint64_t)tick * 1000ULL) / (uint64_t)freq);
}

static void PwDelayMs(uint32_t ms)
{
    uint32_t freq = osKernelGetTickFreq();
    uint32_t ticks;

    if (freq == 0U) {
        freq = 100U;
    }
    ticks = (uint32_t)(((uint64_t)ms * (uint64_t)freq + 999ULL) / 1000ULL);
    if (ticks == 0U) {
        ticks = 1U;
    }
    (void)osDelay(ticks);
}

static int WifiInitOnce(void)
{
    int i;
    WifiErrorCode error;

    if (!g_wifi_registered) {
        g_wifi_event.OnWifiScanStateChanged = OnWifiScanStateChanged;
        g_wifi_event.OnWifiConnectionChanged = OnWifiConnectionChanged;
        g_wifi_event.OnHotspotStaJoin = OnHotspotStaJoin;
        g_wifi_event.OnHotspotStaLeave = OnHotspotStaLeave;
        g_wifi_event.OnHotspotStateChanged = OnHotspotStateChanged;

        if (RegisterWifiEvent(&g_wifi_event) != WIFI_SUCCESS) {
            printf("[PW] wifi: RegisterWifiEvent failed\n");
            return -1;
        }
        g_wifi_registered = 1;
    }

    for (i = 0; i < 100 && wifi_is_wifi_inited() == 0; i++) {
        PwDelayMs(10U);
    }
    if (wifi_is_wifi_inited() == 0) {
        printf("[PW] wifi: init wait timed out\n");
        return -1;
    }

    if (IsWifiActive() == 0) {
        error = EnableWifi();
        if (error != WIFI_SUCCESS && error != ERROR_WIFI_BUSY) {
            printf("[PW] wifi: EnableWifi failed (%d)\n", (int)error);
            return -1;
        }
        if (IsWifiActive() == 0) {
            printf("[PW] wifi: station not active\n");
            return -1;
        }
    }
    return 0;
}

static int FindOrAddConfig(const char *ssid, const char *psk)
{
    WifiDeviceConfig configs[WIFI_MAX_CONFIG_SIZE];
    WifiDeviceConfig add;
    unsigned int count = WIFI_MAX_CONFIG_SIZE;
    unsigned int i;
    int net_id = -1;

    if (GetDeviceConfigs(configs, &count) == WIFI_SUCCESS) {
        for (i = 0; i < count; i++) {
            if (strcmp(configs[i].ssid, ssid) == 0 && strcmp(configs[i].preSharedKey, psk) == 0) {
                net_id = configs[i].netId;
                printf("[PW] wifi: reusing saved config netId=%d\n", net_id);
                return net_id;
            }
        }
    }

    memset(&add, 0, sizeof(add));
    (void)snprintf(add.ssid, sizeof(add.ssid), "%s", ssid);
    (void)snprintf(add.preSharedKey, sizeof(add.preSharedKey), "%s", psk);
    add.securityType = WIFI_SEC_TYPE_PSK;
    if (AddDeviceConfig(&add, &net_id) != WIFI_SUCCESS) {
        printf("[PW] wifi: AddDeviceConfig failed\n");
        return -1;
    }
    printf("[PW] wifi: added config netId=%d\n", net_id);
    return net_id;
}

static void WifiResetStation(void)
{
    if (g_wlan_netif != NULL) {
        dhcp_stop(g_wlan_netif);
        g_wlan_netif = NULL;
    }
    if (IsWifiActive() != 0) {
        (void)Disconnect();
        (void)DisableWifi();
        PwDelayMs(200U);
    }
    g_scan_done = 0;
    g_scan_count = 0;
    g_connect_result = 0;
    printf("[PW] wifi: station reset\n");
}

static int EnsureDhcp(void)
{
    int i;
    err_t dhcp_rc;

    if (g_wlan_netif == NULL) {
        g_wlan_netif = netifapi_netif_find(PW_WIFI_PORT);
        for (i = 0; g_wlan_netif == NULL && i < 30; i++) {
            PwDelayMs(PW_SCAN_STEP_MS);
            g_wlan_netif = netifapi_netif_find(PW_WIFI_PORT);
        }
    }
    if (g_wlan_netif == NULL) {
        printf("[PW] wifi: netif %s not found\n", PW_WIFI_PORT);
        return -1;
    }

    if (dhcp_is_bound(g_wlan_netif) == ERR_OK) {
        return 0;
    }

    dhcp_rc = dhcp_start(g_wlan_netif);
    if (dhcp_rc != ERR_OK) {
        printf("[PW] wifi: DHCP start rc=%d\n", (int)dhcp_rc);
    }
    for (i = 0; i < (int)PW_DHCP_STEPS; i++) {
        if (dhcp_is_bound(g_wlan_netif) == ERR_OK) {
            printf("[PW] wifi: DHCP bound\n");
            netifapi_netif_common(g_wlan_netif, dhcp_clients_info_show, NULL);
            return 0;
        }
        PwDelayMs(PW_SCAN_STEP_MS);
    }
    printf("[PW] wifi: DHCP timed out\n");
    return -1;
}

int PwNetEnsureWifi(const char *ssid, const char *psk)
{
    WifiLinkedInfo linked;
    WifiScanInfo *scan = NULL;
    unsigned int scan_size = WIFI_SCAN_HOTSPOT_LIMIT;
    WifiErrorCode error;
    int i;
    int found = 0;
    int net_id;

    if (ssid == NULL || psk == NULL) {
        return -1;
    }
    if (WifiInitOnce() != 0) {
        return -1;
    }

    memset(&linked, 0, sizeof(linked));
    if (GetLinkedInfo(&linked) == WIFI_SUCCESS && linked.connState == WIFI_CONNECTED) {
        /* Driver auto-reconnect may restore the link without DHCP; verify/start it. */
        if (EnsureDhcp() == 0) {
            return 0;
        }
        printf("[PW] wifi: linked without DHCP; resetting station\n");
        WifiResetStation();
        return -1;
    }

    printf("[PW] wifi: scanning for SSID \"%s\"\n", ssid);
    scan = (WifiScanInfo *)malloc(sizeof(WifiScanInfo) * WIFI_SCAN_HOTSPOT_LIMIT);
    if (scan == NULL) {
        printf("[PW] wifi: scan buffer allocation failed\n");
        return -1;
    }

    g_scan_done = 0;
    g_scan_count = 0;
    error = Scan();
    if (error != WIFI_SUCCESS) {
        printf("[PW] wifi: Scan failed (%d)\n", (int)error);
        free(scan);
        WifiResetStation();
        return -1;
    }
    for (i = 0; i < (int)PW_SCAN_STEPS && g_scan_done == 0; i++) {
        PwDelayMs(PW_SCAN_STEP_MS);
    }
    if (g_scan_done == 0) {
        printf("[PW] wifi: scan timed out\n");
        free(scan);
        WifiResetStation();
        return -1;
    }

    memset(scan, 0, sizeof(WifiScanInfo) * WIFI_SCAN_HOTSPOT_LIMIT);
    error = GetScanInfoList(scan, &scan_size);
    if (error != WIFI_SUCCESS) {
        printf("[PW] wifi: GetScanInfoList failed (%d)\n", (int)error);
        free(scan);
        WifiResetStation();
        return -1;
    }
    for (i = 0; i < (int)scan_size; i++) {
        if (strcmp(scan[i].ssid, ssid) == 0) {
            found = 1;
            printf("[PW] wifi: found \"%s\" rssi=%d\n", ssid, scan[i].rssi);
            break;
        }
    }
    free(scan);
    if (!found) {
        printf("[PW] wifi: SSID \"%s\" not found (%u networks scanned)\n", ssid, scan_size);
        return -1;
    }

    net_id = FindOrAddConfig(ssid, psk);
    if (net_id < 0) {
        return -1;
    }

    g_connect_result = 0;
    error = ConnectTo(net_id);
    if (error != WIFI_SUCCESS) {
        printf("[PW] wifi: ConnectTo failed (%d)\n", (int)error);
        WifiResetStation();
        return -1;
    }
    for (i = 0; i < (int)PW_CONNECT_STEPS && g_connect_result == 0; i++) {
        PwDelayMs(PW_SCAN_STEP_MS);
    }
    if (g_connect_result != 1) {
        printf("[PW] wifi: connect failed or timed out (check SSID/password/band)\n");
        WifiResetStation();
        return -1;
    }
    printf("[PW] wifi: associated with \"%s\"\n", ssid);
    if (EnsureDhcp() != 0) {
        WifiResetStation();
        return -1;
    }
    return 0;
}

/* ------------------------------------------------------------------------- */
/* Non-blocking SNTP state machine over lwIP UDP sockets.
 *
 * PwTimePoll() is called from the main loop. Each call only starts a request,
 * peeks for an available reply with MSG_DONTWAIT, or advances the retry state;
 * it never waits for the network. This keeps sensor sampling, MQTT polling and
 * status heartbeats on schedule while SNTP is failing or waiting for a reply.
 */

static uint32_t ReadBe32(const uint8_t *p)
{
    return ((uint32_t)p[0] << 24) | ((uint32_t)p[1] << 16) | ((uint32_t)p[2] << 8) | (uint32_t)p[3];
}

static void TimeCloseSocket(void)
{
    if (g_ntp_fd >= 0) {
        lwip_close(g_ntp_fd);
        g_ntp_fd = -1;
    }
}

static void TimeAddServer(const char *server_ip)
{
    ip4_addr_t parsed;
    size_t len;

    if (server_ip == NULL || server_ip[0] == '\0' || g_ntp_server_count >= PW_TIME_MAX_SERVERS) {
        return;
    }
    if (!ip4addr_aton(server_ip, &parsed)) {
        printf("[PW] time: ignoring invalid NTP server \"%s\"\n", server_ip);
        return;
    }
    len = strlen(server_ip);
    if (len >= PW_TIME_SERVER_LEN) {
        printf("[PW] time: ignoring too long NTP server address\n");
        return;
    }
    memcpy(g_ntp_servers[g_ntp_server_count], server_ip, len + 1U);
    g_ntp_server_count++;
}

void PwTimeStart(const char *server1, const char *server2, uint32_t timeout_ms, uint32_t retry_ms)
{
    TimeCloseSocket();
    g_ntp_server_count = 0;
    g_ntp_server_index = 0;
    g_ntp_timeout_ms = (timeout_ms > 0U) ? timeout_ms : 1500U;
    g_ntp_retry_ms = (retry_ms > 0U) ? retry_ms : 60000U;
    TimeAddServer(server1);
    TimeAddServer(server2);

    if (g_ntp_server_count == 0 || g_time_synced) {
        g_time_state = PW_TIME_DONE;
    } else {
        g_time_state = PW_TIME_IDLE;
        g_time_cycle_start_ms = PwUptimeMs();
        g_time_next_attempt_ms = g_time_cycle_start_ms;
    }
    printf("[PW] time: SNTP start servers=%d timeout=%ums retry=%ums\n", g_ntp_server_count,
           (unsigned int)g_ntp_timeout_ms, (unsigned int)g_ntp_retry_ms);
}

static void TimeAdvanceServer(uint32_t now)
{
    uint32_t next;

    TimeCloseSocket();
    g_ntp_server_index++;
    if (g_ntp_server_index < g_ntp_server_count) {
        g_time_next_attempt_ms = now;
        g_time_state = PW_TIME_IDLE;
        return;
    }

    g_ntp_server_index = 0;
    g_time_state = PW_TIME_IDLE;
    next = g_time_cycle_start_ms + g_ntp_retry_ms;
    if ((int32_t)(next - now) <= 0) {
        next = now + g_ntp_retry_ms;
    }
    g_time_next_attempt_ms = next;
    printf("[PW] time: SNTP round failed; next retry in %lu ms\n", (unsigned long)(next - now));
}

static void TimeStartAttempt(uint32_t now)
{
    uint8_t request[PW_NTP_PACKET_LEN];
    struct sockaddr_in server;
    ip4_addr_t server_addr;
    const char *server_ip;
    int fd;
    int rc;

    if (g_ntp_server_index == 0) {
        g_time_cycle_start_ms = now;
    }
    server_ip = g_ntp_servers[g_ntp_server_index];
    if (!ip4addr_aton(server_ip, &server_addr)) {
        printf("[PW] time: invalid NTP server address \"%s\"\n", server_ip);
        TimeAdvanceServer(now);
        return;
    }
    fd = socket(AF_INET, SOCK_DGRAM, IPPROTO_UDP);
    if (fd < 0) {
        printf("[PW] time: UDP socket failed (%d)\n", fd);
        TimeAdvanceServer(now);
        return;
    }
    if (lwip_fcntl(fd, F_SETFL, O_NONBLOCK) < 0) {
        printf("[PW] time: failed to set UDP socket non-blocking\n");
        lwip_close(fd);
        TimeAdvanceServer(now);
        return;
    }

    memset(request, 0, sizeof(request));
    request[0] = 0x1BU; /* LI=0, VN=3, mode=3 (client) */
    memset(&server, 0, sizeof(server));
    server.sin_family = AF_INET;
    server.sin_port = htons(PW_TIME_SNTP_PORT);
    server.sin_addr.s_addr = server_addr.addr;

    rc = (int)sendto(fd, request, sizeof(request), 0, (struct sockaddr *)&server, sizeof(server));
    if (rc != (int)sizeof(request)) {
        printf("[PW] time: SNTP send to %s failed (%d)\n", server_ip, rc);
        lwip_close(fd);
        TimeAdvanceServer(now);
        return;
    }
    g_ntp_fd = fd;
    g_time_request_ms = now;
    g_time_state = PW_TIME_WAIT_REPLY;
    printf("[PW] time: SNTP request sent to %s\n", server_ip);
}

static int TimeParseResponse(const uint8_t *response, int len, uint32_t *seconds, uint32_t *fraction)
{
    if (len < (int)PW_NTP_PACKET_LEN) {
        return 0;
    }
    *seconds = ReadBe32(&response[40]);
    *fraction = ReadBe32(&response[44]);
    if ((uint64_t)(*seconds) <= PW_NTP_EPOCH_OFFSET) {
        return 0;
    }
    return 1;
}

static void TimeApplySync(uint32_t seconds, uint32_t fraction, uint32_t now)
{
    uint64_t candidate = ((uint64_t)seconds - PW_NTP_EPOCH_OFFSET) * 1000ULL
                         + (((uint64_t)fraction * 1000ULL) >> 32);

    /* Future runtime re-sync guard: never move emitted timestamps backwards. */
    if (g_time_synced) {
        uint64_t current = g_time_base_epoch_ms + (uint64_t)(uint32_t)(now - g_time_base_uptime_ms);
        if (candidate < current) {
            candidate = current;
        }
    }
    if (candidate < g_time_last_epoch_ms) {
        candidate = g_time_last_epoch_ms;
    }

    g_time_base_epoch_ms = candidate;
    g_time_base_uptime_ms = now;
    g_time_synced = 1;
    g_time_state = PW_TIME_DONE;
    printf("[PW] time: SNTP synced epoch_s=%lu\n", (unsigned long)(candidate / 1000ULL));
}

void PwTimePoll(void)
{
    uint32_t now;

    if (g_time_state == PW_TIME_DONE || g_ntp_server_count == 0) {
        return;
    }
    now = PwUptimeMs();

    if (g_time_state == PW_TIME_IDLE) {
        if ((int32_t)(now - g_time_next_attempt_ms) >= 0) {
            TimeStartAttempt(now);
        }
        return;
    }

    if (g_time_state == PW_TIME_WAIT_REPLY) {
        uint8_t response[PW_NTP_PACKET_LEN];
        struct sockaddr_in from;
        socklen_t from_len = (socklen_t)sizeof(from);
        int rc = (int)recvfrom(g_ntp_fd, response, sizeof(response), MSG_DONTWAIT,
                               (struct sockaddr *)&from, &from_len);
        if (rc >= (int)PW_NTP_PACKET_LEN) {
            uint32_t seconds = 0;
            uint32_t fraction = 0;
            if (TimeParseResponse(response, rc, &seconds, &fraction)) {
                TimeCloseSocket();
                TimeApplySync(seconds, fraction, now);
            } else {
                printf("[PW] time: invalid SNTP response from %s\n", g_ntp_servers[g_ntp_server_index]);
                TimeAdvanceServer(now);
            }
            return;
        }
        if (rc >= 0) {
            printf("[PW] time: short SNTP response from %s (%d bytes)\n",
                   g_ntp_servers[g_ntp_server_index], rc);
            TimeAdvanceServer(now);
            return;
        }
        if (errno != EAGAIN && errno != EWOULDBLOCK && errno != EINTR) {
            printf("[PW] time: SNTP receive error from %s (errno=%d)\n",
                   g_ntp_servers[g_ntp_server_index], errno);
            TimeAdvanceServer(now);
            return;
        }
        if ((uint32_t)(now - g_time_request_ms) >= g_ntp_timeout_ms) {
            printf("[PW] time: SNTP timeout from %s\n", g_ntp_servers[g_ntp_server_index]);
            TimeAdvanceServer(now);
        }
    }
}

int PwTimeIsSynced(void)
{
    return g_time_synced;
}

uint64_t PwEpochMs(void)
{
    uint64_t result;

    if (g_time_synced) {
        result = g_time_base_epoch_ms + (uint64_t)(uint32_t)(PwUptimeMs() - g_time_base_uptime_ms);
    } else {
        struct timeval now;
        memset(&now, 0, sizeof(now));
        (void)gettimeofday(&now, NULL);
        result = (uint64_t)now.tv_sec * 1000ULL + (uint64_t)(now.tv_usec / 1000);
    }
    if (result < g_time_last_epoch_ms) {
        result = g_time_last_epoch_ms;
    } else {
        g_time_last_epoch_ms = result;
    }
    return result;
}
