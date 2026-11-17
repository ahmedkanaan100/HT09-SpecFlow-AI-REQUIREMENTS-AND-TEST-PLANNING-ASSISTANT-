# Operations Addendum to the Station SRS

*Prepared by the operations team, draft 0.3*

> **Note:** this addendum should be read together with the station SRS; where the two differ, raise it with the requirement owner.

## Sessions

- Charging must begin no more than 3 s after an authorised card is tapped on the reader.
- The session price shall be calculated using the tariff that applies when the session ends.
- Drivers shall not be billed for overstaying until half an hour has passed since their vehicle stopped drawing power.
- On a power failure, the station shall keep the charging cable locked.

## Monitoring

- An idle charger must report its current state to the back office once a minute.
- Station availability shall be high.
- The maintenance dashboard shall load quickly and be intuitive for new technicians.

## Security

- The back office shall store payment tokens of drivers only in encrypted form.

The operations team will publish a monthly availability report.
