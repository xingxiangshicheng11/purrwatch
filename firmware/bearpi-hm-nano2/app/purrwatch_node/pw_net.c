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

static int g_wifi_ready = 0;
static volatile int g_scan_done = 0;
static volatile int g_scan_count = 0;
static volatile int g_connect_result = 0; /* 0 pending, 1 ok, -1 failed */
static WifiEvent g_wifi_event = { 0 };
static struct netif *g_wlan_netif = NULL;

static uint32_t g_tick_freq = 0;
static int g_time_synced = 0;
static uint64_t g_time_base_epoch_ms = 0;
static uint32_t g_time_base_uptime_ms = 0;

static void OnWifiScanStateChanged(int state, int size)
{
    (void)state;
    if (size > 0) {
        g_scan_count = size;
        g_scan_done = 1;
    }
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

static int WifiInitOnce(void)
{
    int i;

    if (g_wifi_ready) {
        return 0;
    }

    g_wifi_event.OnWifiScanStateChanged = OnWifiScanStateChanged;
    g_wifi_event.OnWifiConnectionChanged = OnWifiConnectionChanged;
    g_wifi_event.OnHotspotStaJoin = OnHotspotStaJoin;
    g_wifi_event.OnHotspotStaLeave = OnHotspotStaLeave;
    g_wifi_event.OnHotspotStateChanged = OnHotspotStateChanged;

    if (RegisterWifiEvent(&g_wifi_event) != WIFI_SUCCESS) {
        printf("[PW] wifi: RegisterWifiEvent failed\n");
        return -1;
    }
    for (i = 0; i < 100 && wifi_is_wifi_inited() == 0; i++) {
        osDelay(10U);
    }
    if (wifi_is_wifi_inited() == 0) {
        printf("[PW] wifi: init wait timed out\n");
        return -1;
    }
    if (EnableWifi() != WIFI_SUCCESS) {
        printf("[PW] wifi: EnableWifi failed\n");
        return -1;
    }
    if (IsWifiActive() == 0) {
        printf("[PW] wifi: station not active\n");
        return -1;
    }
    g_wifi_ready = 1;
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

static int EnsureDhcp(void)
{
    int i;

    g_wlan_netif = netifapi_netif_find(PW_WIFI_PORT);
    for (i = 0; g_wlan_netif == NULL && i < 30; i++) {
        osDelay(PW_SCAN_STEP_MS);
        g_wlan_netif = netifapi_netif_find(PW_WIFI_PORT);
    }
    if (g_wlan_netif == NULL) {
        printf("[PW] wifi: netif %s not found\n", PW_WIFI_PORT);
        return -1;
    }

    (void)dhcp_start(g_wlan_netif);
    for (i = 0; i < (int)PW_DHCP_STEPS; i++) {
        if (dhcp_is_bound(g_wlan_netif) == ERR_OK) {
            printf("[PW] wifi: DHCP bound\n");
            netifapi_netif_common(g_wlan_netif, dhcp_clients_info_show, NULL);
            return 0;
        }
        osDelay(PW_SCAN_STEP_MS);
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
        return 0;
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
        return -1;
    }
    for (i = 0; i < (int)PW_SCAN_STEPS && g_scan_done == 0; i++) {
        osDelay(PW_SCAN_STEP_MS);
    }
    if (g_scan_done == 0) {
        printf("[PW] wifi: scan timed out\n");
        free(scan);
        return -1;
    }

    memset(scan, 0, sizeof(WifiScanInfo) * WIFI_SCAN_HOTSPOT_LIMIT);
    error = GetScanInfoList(scan, &scan_size);
    if (error != WIFI_SUCCESS) {
        printf("[PW] wifi: GetScanInfoList failed (%d)\n", (int)error);
        free(scan);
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
        return -1;
    }
    for (i = 0; i < (int)PW_CONNECT_STEPS && g_connect_result == 0; i++) {
        osDelay(PW_SCAN_STEP_MS);
    }
    if (g_connect_result != 1) {
        printf("[PW] wifi: connect failed or timed out (check SSID/password/band)\n");
        return -1;
    }
    printf("[PW] wifi: associated with \"%s\"\n", ssid);
    return EnsureDhcp();
}

/* ------------------------------------------------------------------------- */
/* Small SNTP client over lwIP UDP sockets (keeps the SDK lwIP options intact) */

static uint32_t ReadBe32(const uint8_t *p)
{
    return ((uint32_t)p[0] << 24) | ((uint32_t)p[1] << 16) | ((uint32_t)p[2] << 8) | (uint32_t)p[3];
}

int PwTimeSync(const char *server_ip, uint32_t timeout_ms)
{
    int fd;
    int rc;
    uint8_t request[PW_NTP_PACKET_LEN];
    uint8_t response[PW_NTP_PACKET_LEN];
    struct sockaddr_in server;
    struct sockaddr_in from;
    socklen_t from_len = (socklen_t)sizeof(from);
    struct timeval tv;
    uint32_t seconds;
    uint32_t fraction;
    uint32_t uptime;
    ip4_addr_t server_addr;

    if (server_ip == NULL) {
        return -1;
    }
    if (!ip4addr_aton(server_ip, &server_addr)) {
        printf("[PW] time: invalid NTP server address \"%s\"\n", server_ip);
        return -1;
    }
    fd = socket(AF_INET, SOCK_DGRAM, IPPROTO_UDP);
    if (fd < 0) {
        printf("[PW] time: UDP socket failed (%d)\n", fd);
        return -1;
    }
    tv.tv_sec = (long)(timeout_ms / 1000U);
    tv.tv_usec = (long)((timeout_ms % 1000U) * 1000U);
    (void)setsockopt(fd, SOL_SOCKET, SO_RCVTIMEO, &tv, sizeof(tv));

    memset(request, 0, sizeof(request));
    request[0] = 0x1BU; /* LI=0, VN=3, mode=3 (client) */

    memset(&server, 0, sizeof(server));
    server.sin_family = AF_INET;
    server.sin_port = htons(123);
    server.sin_addr.s_addr = server_addr.addr;

    rc = (int)sendto(fd, request, sizeof(request), 0, (struct sockaddr *)&server, sizeof(server));
    if (rc != (int)sizeof(request)) {
        printf("[PW] time: SNTP send to %s failed (%d)\n", server_ip, rc);
        lwip_close(fd);
        return -1;
    }
    memset(response, 0, sizeof(response));
    rc = (int)recvfrom(fd, response, sizeof(response), 0, (struct sockaddr *)&from, &from_len);
    lwip_close(fd);
    if (rc < (int)PW_NTP_PACKET_LEN) {
        printf("[PW] time: SNTP query to %s failed/timed out (%d)\n", server_ip, rc);
        return -1;
    }

    seconds = ReadBe32(&response[40]);
    fraction = ReadBe32(&response[44]);
    if ((uint64_t)seconds <= PW_NTP_EPOCH_OFFSET) {
        printf("[PW] time: SNTP response from %s has invalid timestamp\n", server_ip);
        return -1;
    }
    uptime = PwUptimeMs();
    g_time_base_epoch_ms = ((uint64_t)seconds - PW_NTP_EPOCH_OFFSET) * 1000ULL
                           + (((uint64_t)fraction * 1000ULL) >> 32);
    g_time_base_uptime_ms = uptime;
    g_time_synced = 1;
    printf("[PW] time: synced via %s epoch_s=%lu\n", server_ip,
           (unsigned long)(g_time_base_epoch_ms / 1000ULL));
    return 0;
}

int PwTimeIsSynced(void)
{
    return g_time_synced;
}

uint64_t PwEpochMs(void)
{
    if (g_time_synced) {
        return g_time_base_epoch_ms + (uint64_t)(uint32_t)(PwUptimeMs() - g_time_base_uptime_ms);
    }
    {
        struct timeval now;
        memset(&now, 0, sizeof(now));
        (void)gettimeofday(&now, NULL);
        return (uint64_t)now.tv_sec * 1000ULL + (uint64_t)(now.tv_usec / 1000);
    }
}
