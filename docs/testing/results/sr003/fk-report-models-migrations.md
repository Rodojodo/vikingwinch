# SR-003 foreign-key inspection

| Reference | Must point at | models | migrations | live |
|---|---|---|---|---|
| `day_log.squadron_id` | `squadrons.id` | FK | FK | not checked |
| `day_log.winch_id` | `winches.id` | FK | FK | not checked |
| `day_log.operator_sn` | `operators.service_no` | FK | FK | not checked |
| `day_log.trainee` | `operators.service_no` | **missing** | **missing** | not checked |
| `launches.squadron_id` | `squadrons.id` | FK | FK | not checked |
| `launches.winch_id` | `winches.id` | FK | FK | not checked |
| `launches.operator_sn` | `operators.service_no` | FK | FK | not checked |

Result: FAIL, at least one reference has no foreign key.
