/*
 * N4 board configuration selection for BearPi-HM Nano 2.
 *
 * Select exactly one of:
 *   -DN4_BOARD_IA1  (BearPi + E53-IA1: SHT30 + BH1750 only)
 *   -DN4_BOARD_IS1  (BearPi + E53-IS1: PIR GPIO10 only)
 *   -DN4_BOARD_SF1  (BearPi + E53-SF1: ADC Channel 5 + buzzer OFF/state)
 *   -DN4_BOARD_ALL  (legacy N4 unified configuration, default)
 *
 * N4_BOARD_NODE_ID maps each single-board profile to its PurrWatch backend
 * node identity: IA1=env-01, IS1=pir-01, SF1=smoke-01.
 *
 * BUILD.gn passes the selected macro through the n4_board GN argument.
 */
#ifndef N4_BOARD_CONFIG_H
#define N4_BOARD_CONFIG_H

#if (defined(N4_BOARD_IA1) ? 1 : 0) + \
    (defined(N4_BOARD_IS1) ? 1 : 0) + \
    (defined(N4_BOARD_SF1) ? 1 : 0) > 1
#error "Invalid N4 board config: select only one of N4_BOARD_IA1, N4_BOARD_IS1, N4_BOARD_SF1"
#endif

#if defined(N4_BOARD_ALL) && \
    (defined(N4_BOARD_IA1) || defined(N4_BOARD_IS1) || defined(N4_BOARD_SF1))
#error "Invalid N4 board config: N4_BOARD_ALL cannot be combined with a single-board config"
#endif

#if defined(N4_BOARD_SELECTED) && \
    !defined(N4_BOARD_IA1) && !defined(N4_BOARD_IS1) && \
    !defined(N4_BOARD_SF1) && !defined(N4_BOARD_ALL)
#error "Invalid N4 board config: unknown N4_BOARD_* selection"
#endif

#if !defined(N4_BOARD_IA1) && !defined(N4_BOARD_IS1) && \
    !defined(N4_BOARD_SF1) && !defined(N4_BOARD_ALL)
#define N4_BOARD_ALL 1
#endif

#if defined(N4_BOARD_IA1)
#define N4_BOARD_NAME "IA1"
#define N4_BOARD_NODE_ID "env-01"
#define N4_BOARD_USE_IA1 1
#define N4_BOARD_USE_IS1 0
#define N4_BOARD_USE_SF1 0
#elif defined(N4_BOARD_IS1)
#define N4_BOARD_NAME "IS1"
#define N4_BOARD_NODE_ID "pir-01"
#define N4_BOARD_USE_IA1 0
#define N4_BOARD_USE_IS1 1
#define N4_BOARD_USE_SF1 0
#elif defined(N4_BOARD_SF1)
#define N4_BOARD_NAME "SF1"
#define N4_BOARD_NODE_ID "smoke-01"
#define N4_BOARD_USE_IA1 0
#define N4_BOARD_USE_IS1 0
#define N4_BOARD_USE_SF1 1
#elif defined(N4_BOARD_ALL)
#define N4_BOARD_NAME "ALL"
#define N4_BOARD_NODE_ID "all-01" /* ALL is legacy/offline and not network-enabled */
#define N4_BOARD_USE_IA1 1
#define N4_BOARD_USE_IS1 1
#define N4_BOARD_USE_SF1 1
#else
#error "Invalid N4 board config: expected N4_BOARD_IA1, N4_BOARD_IS1, N4_BOARD_SF1 or N4_BOARD_ALL"
#endif

#endif /* N4_BOARD_CONFIG_H */
