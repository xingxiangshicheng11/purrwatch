/*
 * N5-H E53-SF1 buzzer hardware test adapter.
 *
 * Only compiled in SF1 test builds with BUZZER_TEST_ENABLE. Normal N4/N5
 * builds do not include this module and keep the buzzer permanently OFF.
 */
#ifndef N5H_BUZZER_TEST_H
#define N5H_BUZZER_TEST_H

/* Start the BUZZER_TEST serial command task and guard task. Returns 0 on success. */
int n5h_buzzer_test_start(void);

#endif /* N5H_BUZZER_TEST_H */
