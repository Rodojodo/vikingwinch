# SR-003 foreign-key inspection

Live column source: `live-fks.tsv` (LIVE_FK_QUERY output).

| Reference | Must point at | models | migrations | live |
|---|---|---|---|---|
| `day_log.squadron_id` | `squadrons.id` | FK | FK | FK |
| `day_log.winch_id` | `winches.id` | FK | FK | FK |
| `day_log.operator_sn` | `operators.service_no` | FK | FK | FK |
| `day_log.trainee` | `operators.service_no` | **missing** | **missing** | **missing** |
| `launches.squadron_id` | `squadrons.id` | FK | FK | FK |
| `launches.winch_id` | `winches.id` | FK | FK | FK |
| `launches.operator_sn` | `operators.service_no` | FK | FK | FK |

Result: FAIL, at least one reference has no foreign key.
