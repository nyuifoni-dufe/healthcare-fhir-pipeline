# Healthcare FHIR Pipeline Architecture

## End-to-End Data Flow

```mermaid
flowchart TD

    A["Synthea FHIR JSON<br/>114 files - 483.25 MiB"]
    B["Bronze Layer<br/>Original JSON Files"]
    C["Staging Layer<br/>24 Resource Tables<br/>161,528 Records"]
    D["Python Transformation<br/>Validation and Reference Resolution"]
    E["Silver Layer<br/>8 Tables - 144,760 Records"]
    F["PostgreSQL<br/>fhir Schema"]
    G["Gold SQL Transformation"]
    H["Gold Layer<br/>5 Dimensions - 7 Facts"]
    I["Power BI<br/>3 Analytical Report Pages"]
    J["Validated CSV Exports"]
    K["Rejected Record Reports"]
    L["Isolated Claim Reprocessing"]
    M["Incremental Ingestion<br/>SHA-256 and File Tracking"]
    N["Quality Verification<br/>43 Regression Tests"]

    A --> B
    B --> C
    C --> D
    D --> E
    D --> K
    E --> F
    F --> G
    G --> H
    H --> I
    H --> J
    K --> L

    M -.-> C
    M -.-> F

    N -.-> C
    N -.-> E
    N -.-> F
    N -.-> H
    N -.-> J

    style A fill:#E2E8F0,color:#0F172A
    style B fill:#F5D0A9,color:#0F172A
    style C fill:#DBEAFE,color:#0F172A
    style E fill:#E5E7EB,color:#0F172A
    style F fill:#BFDBFE,color:#0F172A
    style H fill:#FDE68A,color:#0F172A
    style I fill:#FEF3C7,color:#0F172A
    style J fill:#D1FAE5,color:#0F172A
    style K fill:#FECACA,color:#0F172A
    style L fill:#FED7AA,color:#0F172A
    style M fill:#DDD6FE,color:#0F172A
    style N fill:#BBF7D0,color:#0F172A
```

## Architecture Components

| Layer | Responsibility |
|---|---|
| Bronze | Preserve original FHIR JSON files |
| Staging | Extract and organize FHIR resources |
| Silver | Clean, validate and normalize healthcare records |
| PostgreSQL | Store relational healthcare data |
| Gold | Provide dimensional models for analytics |
| Reporting | Deliver clinical, operational and financial insights |
| Quality assurance | Validate integrity, consistency and accuracy |
| Recovery | Reprocess explicitly corrected rejected Claims in isolation |

## Design Principles

- Preservation of original healthcare data.
- Separation of processing and analytical layers.
- Reusable validation and transformation logic.
- Transactional database loading.
- Incremental source file tracking.
- Least-privilege reporting access.
- Independent data reconciliation.

## Operational Boundaries

The Gold refresh is executed separately from the Silver
pipeline. Power BI refreshes are performed manually.

Rejected Claim recovery produces isolated candidate outputs
for review rather than automatically publishing them to
the main database.