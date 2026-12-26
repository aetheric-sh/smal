/* Hand-written C11 reference implementation for counter.smal. */
#include "counter.h"

#include <stddef.h>

bool counter_init(counter_t *machine)
{
    if (machine == NULL) {
        return false;
    }

    *machine = (counter_t){
        .state = COUNTER_STATE_READY,
        .context = { .count = COUNTER_START }
    };
    return true;
}

static counter_step_t dispatch_ready(counter_t *machine, counter_event_t event)
{
    const uint8_t count = machine->context.count;
    uint8_t next_count;

    /* The guards prove each result fits both uint8_t and the declared domain. */
    switch (event) {
    case COUNTER_EVENT_INCREMENT:
        if (count >= COUNTER_LIMIT) {
            return (counter_step_t){ .result = COUNTER_REFUSED };
        }
        next_count = (uint8_t)(count + 1u);
        break;

    case COUNTER_EVENT_DECREMENT:
        if (count <= COUNTER_START) {
            return (counter_step_t){ .result = COUNTER_REFUSED };
        }
        next_count = (uint8_t)(count - 1u);
        break;

    case COUNTER_EVENT_RESET:
        /* Reset is accepted and emits display(0) even when already at zero. */
        next_count = COUNTER_START;
        break;

    default:
        return (counter_step_t){
            .result = COUNTER_ERROR,
            .error = COUNTER_ERROR_UNKNOWN_EVENT
        };
    }

    const counter_step_t step = {
        .result = COUNTER_ACCEPTED,
        .effect_count = 1u,
        .effects = {
            { .action = COUNTER_ACTION_DISPLAY, .args.display.value = next_count }
        }
    };
    machine->context.count = next_count;
    return step;
}

counter_step_t counter_dispatch(counter_t *machine, counter_event_t event)
{
    if (machine == NULL) {
        return (counter_step_t){
            .result = COUNTER_ERROR,
            .error = COUNTER_ERROR_NULL_MACHINE
        };
    }

    switch (machine->state) {
    case COUNTER_STATE_READY:
        if (machine->context.count <= COUNTER_LIMIT) {
            return dispatch_ready(machine, event);
        }
        break;
    }

    return (counter_step_t){
        .result = COUNTER_ERROR,
        .error = COUNTER_ERROR_INVALID_CONFIGURATION
    };
}
