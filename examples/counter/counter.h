/* Hand-written C11 reference API for counter.smal. */
#ifndef SMAL_COUNTER_H
#define SMAL_COUNTER_H

#include <stdbool.h>
#include <stdint.h>

#define COUNTER_START UINT8_C(0)
#define COUNTER_LIMIT UINT8_C(2)
#define COUNTER_MAX_EFFECTS 1u

typedef enum {
    COUNTER_STATE_READY
} counter_state_t;

typedef enum {
    COUNTER_EVENT_INCREMENT,
    COUNTER_EVENT_DECREMENT,
    COUNTER_EVENT_RESET
} counter_event_t;

typedef struct {
    uint8_t count;
} counter_context_t;

/* Caller-owned snapshot. A value copy is an independent machine instance. */
typedef struct {
    counter_state_t state;
    counter_context_t context;
} counter_t;

typedef enum {
    COUNTER_ACCEPTED,
    COUNTER_REFUSED,
    COUNTER_ERROR
} counter_result_t;

typedef enum {
    COUNTER_ERROR_NONE,
    COUNTER_ERROR_NULL_MACHINE,
    COUNTER_ERROR_INVALID_CONFIGURATION,
    COUNTER_ERROR_UNKNOWN_EVENT,
    COUNTER_ERROR_RANGE
} counter_error_t;

typedef enum {
    COUNTER_ACTION_DISPLAY
} counter_action_t;

typedef struct {
    counter_action_t action;
    union {
        struct {
            uint8_t value;
        } display;
    } args;
} counter_effect_t;

typedef struct {
    counter_result_t result;
    counter_error_t error;
    uint8_t effect_count;
    counter_effect_t effects[COUNTER_MAX_EFFECTS];
} counter_step_t;

/* Initialize or restart without emitting effects. Returns false for NULL. */
bool counter_init(counter_t *machine);

/*
 * Dispatch one event. Refusals and errors leave the machine unchanged.
 * The host processes effects[0..effect_count) in order after dispatch returns.
 * Each effect owns its arguments, so later dispatches cannot change them.
 */
counter_step_t counter_dispatch(counter_t *machine, counter_event_t event);

#endif /* SMAL_COUNTER_H */
