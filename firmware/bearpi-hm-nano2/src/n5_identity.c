#include <stdio.h>
#include <string.h>

#include "n5_identity.h"

static int IsValidNodeId(const char *node_id)
{
    size_t i;
    size_t len;

    if (node_id == NULL) {
        return 0;
    }
    len = strlen(node_id);
    if (len == 0U || len > N5_IDENTITY_NODE_ID_MAX) {
        return 0;
    }
    for (i = 0U; i < len; i++) {
        char c = node_id[i];
        int alpha = (c >= 'A' && c <= 'Z') || (c >= 'a' && c <= 'z');
        int digit = (c >= '0' && c <= '9');
        if (!alpha && !digit && c != '_' && c != '-') {
            return 0;
        }
    }
    return 1;
}

static n5_identity_status_t BuildTopic(const char *node_id, const char *suffix,
                                       char *buf, size_t buf_len)
{
    int written;

    if (buf != NULL && buf_len > 0U) {
        buf[0] = '\0';
    }
    if (!IsValidNodeId(node_id) || suffix == NULL || buf == NULL || buf_len == 0U) {
        return N5_IDENTITY_ERR_ARGUMENT;
    }
    written = snprintf(buf, buf_len, "pet/sensor/%s/%s", node_id, suffix);
    if (written < 0 || (size_t)written >= buf_len) {
        if (buf_len > 0U) {
            buf[0] = '\0';
        }
        return N5_IDENTITY_ERR_BUFFER;
    }
    return N5_IDENTITY_OK;
}

n5_identity_status_t n5_identity_build_telemetry_topic(const char *node_id,
                                                       char *buf, size_t buf_len)
{
    return BuildTopic(node_id, "telemetry", buf, buf_len);
}

n5_identity_status_t n5_identity_build_status_topic(const char *node_id,
                                                    char *buf, size_t buf_len)
{
    return BuildTopic(node_id, "status", buf, buf_len);
}

n5_identity_status_t n5_identity_build_client_id(const char *node_id,
                                                 const unsigned char mac[6],
                                                 char *buf, size_t buf_len)
{
    int written;

    if (buf != NULL && buf_len > 0U) {
        buf[0] = '\0';
    }
    if (!IsValidNodeId(node_id) || mac == NULL || buf == NULL || buf_len == 0U) {
        return N5_IDENTITY_ERR_ARGUMENT;
    }
    written = snprintf(buf, buf_len, "purrwatch-%s-%02x%02x%02x%02x%02x%02x",
                       node_id,
                       (unsigned int)mac[0], (unsigned int)mac[1],
                       (unsigned int)mac[2], (unsigned int)mac[3],
                       (unsigned int)mac[4], (unsigned int)mac[5]);
    if (written < 0 || (size_t)written >= buf_len) {
        if (buf_len > 0U) {
            buf[0] = '\0';
        }
        return N5_IDENTITY_ERR_BUFFER;
    }
    return N5_IDENTITY_OK;
}

n5_identity_status_t n5_identity_build_fallback_client_id(const char *node_id,
                                                          char *buf, size_t buf_len)
{
    int written;

    if (buf != NULL && buf_len > 0U) {
        buf[0] = '\0';
    }
    if (!IsValidNodeId(node_id) || buf == NULL || buf_len == 0U) {
        return N5_IDENTITY_ERR_ARGUMENT;
    }
    written = snprintf(buf, buf_len, "purrwatch-%s-n5c", node_id);
    if (written < 0 || (size_t)written >= buf_len) {
        if (buf_len > 0U) {
            buf[0] = '\0';
        }
        return N5_IDENTITY_ERR_BUFFER;
    }
    return N5_IDENTITY_OK;
}

const char *n5_identity_status_name(n5_identity_status_t status)
{
    switch (status) {
        case N5_IDENTITY_OK:
            return "OK";
        case N5_IDENTITY_ERR_ARGUMENT:
            return "ARGUMENT";
        case N5_IDENTITY_ERR_BUFFER:
            return "BUFFER";
        default:
            return "UNKNOWN";
    }
}
