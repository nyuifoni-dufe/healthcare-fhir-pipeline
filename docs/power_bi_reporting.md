# Healthcare FHIR Power BI Reporting

## 1. Overview

The Power BI reporting layer provides interactive healthcare
analytics using validated PostgreSQL Gold tables.

## 2. Data Connectivity

| Configuration | Value |
|---|---|
| Database | healthcare_fhir_db |
| Schema | fhir_gold |
| Server | localhost:5432 |
| Reporting account | fhir_reporting_user |
| Connectivity mode | Import |
| Imported tables | 12 |
| Imported Gold records | 176357 |

## 3. Security

A dedicated PostgreSQL reporting account provides read-only
access to the Gold schema.

| Permission | Result |
|---|---|
| Readable Gold tables | 12 |
| Writable Gold tables | 0 |
| Silver schema access | Denied |
| Metadata schema access | Denied |

The local development connection is unencrypted.
Production deployments should use SSL/TLS.

## 4. Dimensional Model

The Power BI semantic model contains:

- 5 dimension tables
- 7 fact tables
- 21 active one-to-many relationships
- Single-direction dimension-to-fact filtering
- Custom calendar dimension
- 12 DAX KPI measures

Direct fact-to-fact relationships are intentionally excluded.

## 5. Report Pages

### Healthcare Overview

- Patient demographics
- Encounter counts
- Encounter classification
- Average encounter duration
- Annual encounter trends

### Clinical Analytics

- Clinical observations
- Observation components
- Recorded conditions
- Procedures
- Top 10 conditions and procedures, including ties
- Annual observation trends

### Financial Analytics

- Claim amounts
- EOB payments
- Claim classifications
- Annual financial trends
- Payment distribution

All three pages support interactive gender and calendar
year filtering.

## 6. Independent KPI Validation

| Metric | PostgreSQL | Power BI |
|---|---:|---:|
| Total patients | 112 | 112 |
| Total encounters | 7548 | 7548 |
| Patients with encounters | 112 | 112 |
| Average encounter duration (minutes) | 379.28 | 379.28 |
| Total observations | 60184 | 60184 |
| Observation components | 25622 | 25622 |
| Total conditions | 4017 | 4017 |
| Total procedures | 19245 | 19245 |
| Total claims | 14016 | 14016 |
| Claim amount (USD) | 21882466.81 | 21882466.81 |
| Total EOB records | 14016 | 14016 |
| EOB payments (USD) | 17023715.89 | 17023715.89 |

Overall dashboard KPI reconciliation: PASSED.

Financial values are validated to two decimal places
for reporting. PostgreSQL retains full numeric precision.

## 7. Payment Distribution

| Category | Records |
|---|---:|
| Positive payments | 7548 |
| Zero payments | 6468 |
| Missing payments | 0 |
| Negative payments | 0 |

## 8. Report Storage

Report location:

    reports/Healthcare_FHIR_Analytics.pbix

The PBIX file contains imported data and is excluded from
Git version control.

## 9. Refresh Process

1. Execute the Silver pipeline.
2. Refresh and reconcile the Gold tables.
3. Regenerate Gold CSV exports.
4. Open Power BI Desktop.
5. Select Refresh.
6. Validate the updated report metrics.

## 10. Implementation Scripts

- sql/create_reporting_role.sql
- sql/verify_reporting_metrics.sql

## 11. Implementation Status

Power BI connectivity, dimensional modeling, reporting,
interactive filtering and independent KPI reconciliation
are complete.