# Appendix B: Analysis Models - PII Redactor System

This document contains four detailed analysis models for the PII Redactor system:
1. Use Case Diagram
2. Data Flow Diagram
3. Entity-Relationship Diagram
4. Sequence Diagram

---

## 1. Use Case Diagram

The Use Case Diagram illustrates the interactions between system actors (End Users, Administrators, Developers) and the key system use cases.

```mermaid
graph TB
    User[User]
    Admin[Administrator]
    Developer[Developer/Integrator]
    System[PII Redactor System]
    
    User -->|Upload Document| UC1[Upload Document]
    User -->|View Document| UC2[View Original/Redacted]
    User -->|Review PII| UC3[Review Detected PII]
    User -->|Approve Redaction| UC4[Approve/Reject Entities]
    User -->|Download File| UC5[Download Redacted Document]
    User -->|View Report| UC6[Generate Report]
    
    Admin -->|Manage Users| UC7[User Management]
    Admin -->|View Audit Logs| UC8[View Audit Logs]
    Admin -->|Configure Settings| UC9[System Configuration]
    Admin -->|Monitor Status| UC10[Monitor System Status]
    
    Developer -->|Access API| UC11[Call REST API]
    Developer -->|Integrate System| UC12[Batch Processing]
    Developer -->|Retrieve Results| UC13[Retrieve Results via API]
    
    UC1 -.->|extends| UC2
    UC3 -.->|includes| UC4
    UC4 -.->|includes| UC5
    UC5 -.->|extends| UC6
    UC12 -.->|includes| UC11
    
    style User fill:#e1f5ff
    style Admin fill:#fff3e0
    style Developer fill:#f3e5f5
    style System fill:#e8f5e9
```

**Key Use Cases:**

| Use Case | Actor | Description |
|----------|-------|-------------|
| Upload Document | User | User uploads a PDF or image file for processing |
| View Document | User | User views original and redacted versions side-by-side |
| Review Detected PII | User | System displays all detected PII entities with confidence scores |
| Approve/Reject Entities | User | User reviews and approves entities for redaction |
| Download Redacted Document | User | User downloads the final redacted document |
| Generate Report | User | System generates audit and redaction reports |
| User Management | Admin | Admin creates, updates, or deletes user accounts |
| View Audit Logs | Admin | Admin reviews all system activities and changes |
| System Configuration | Admin | Admin configures detection thresholds and redaction methods |
| Call REST API | Developer | Developer calls backend API for programmatic access |
| Batch Processing | Developer | Developer processes multiple documents via API |
| Retrieve Results | Developer | Developer retrieves processing results and reports |

---

## 2. Data Flow Diagram (DFD)

The DFD shows how data flows through the PII Redactor system from input to output.

```mermaid
graph LR
    User["👤 User"]
    Frontend["🌐 Frontend<br/>Next.js Application"]
    API["🔌 API Layer<br/>FastAPI Router"]
    Auth["🔐 Authentication<br/>Supabase Auth"]
    OCR["📄 OCR Service<br/>Tesseract"]
    PII["🔍 PII Detection<br/>spaCy, HF, Regex"]
    Redaction["✂️ Redaction Service<br/>PyMuPDF, PIL"]
    Storage["💾 Storage<br/>Supabase Bucket"]
    Database["🗄️ Database<br/>PostgreSQL"]
    Audit["📋 Audit Logger"]
    Report["📊 Report Generator"]
    User2["👤 User"]
    
    User -->|1. Upload Document| Frontend
    Frontend -->|2. HTTP Request| API
    API -->|3. Verify Token| Auth
    Auth -->|4. Valid User| API
    API -->|5. Extract Text| OCR
    OCR -->|6. Text Data| PII
    PII -->|7. PII Entities| Frontend
    Frontend -->|8. Review & Approve| API
    API -->|9. Apply Redaction| Redaction
    Redaction -->|10. Redacted File| Storage
    API -->|11. Save Metadata| Database
    API -->|12. Log Action| Audit
    Audit -->|13. Store Logs| Database
    Database -->|14. Generate Report| Report
    Report -->|15. Report Data| Frontend
    Frontend -->|16. Download| User2
    
    style User fill:#e1f5ff,stroke:#01579b
    style Frontend fill:#fff3e0,stroke:#e65100
    style API fill:#f3e5f5,stroke:#4a148c
    style Auth fill:#fce4ec,stroke:#880e4f
    style OCR fill:#e0f2f1,stroke:#004d40
    style PII fill:#ede7f6,stroke:#311b92
    style Redaction fill:#fbe9e7,stroke:#bf360c
    style Storage fill:#f1f8e9,stroke:#33691e
    style Database fill:#eceff1,stroke:#263238
    style Audit fill:#fff9c4,stroke:#f57f17
    style Report fill:#ffe0b2,stroke:#e65100
    style User2 fill:#e1f5ff,stroke:#01579b
```

**Data Flow Steps:**

1. **Upload Document**: User uploads document via frontend interface
2. **HTTP Request**: Frontend sends document to backend API
3. **Authentication**: API verifies user token with Supabase Auth
4. **Validation**: Auth confirms valid user credentials
5. **Text Extraction**: OCR service extracts text from documents
6. **PII Detection**: Detection service analyzes text for PII
7. **Entity Display**: Detected entities sent to frontend for review
8. **User Approval**: User reviews and approves redaction
9. **Redaction**: Redaction service applies masks/blurs to document
10. **File Storage**: Redacted document stored in Supabase bucket
11. **Metadata Save**: Document metadata saved to database
12. **Audit Logging**: Action logged for compliance
13. **Log Storage**: Audit logs stored in database
14. **Report Generation**: System generates compliance reports
15. **Report Display**: Reports displayed to user
16. **Download**: User downloads redacted document

---

## 3. Entity-Relationship Diagram (ERD)

The ERD shows the relationships between database tables and entities.

```mermaid
erDiagram
    USERS ||--o{ DOCUMENTS : uploads
    USERS ||--o{ REDACTION_SESSIONS : creates
    USERS ||--o{ AUDIT_LOGS : performs
    USERS ||--o{ API_KEYS : owns
    USERS ||--o{ PROCESSING_STATS : has
    
    DOCUMENTS ||--o{ REDACTION_SESSIONS : has
    DOCUMENTS ||--o{ DETECTED_ENTITIES : contains
    DOCUMENTS ||--o{ AUDIT_LOGS : associated_with
    
    REDACTION_SESSIONS ||--o{ AUDIT_LOGS : logged_by
    
    REDACTION_JOBS ||--o{ DETECTED_ENTITIES : contains
    REDACTION_JOBS ||--o{ AUDIT_LOGS : associated_with
    
    USERS {
        UUID id PK "Primary Key"
        string email UK "Unique Email"
        string full_name
        enum role "user|admin"
        string subscription_tier
        int max_documents
        timestamp created_at
        timestamp updated_at
    }
    
    DOCUMENTS {
        UUID id PK "Primary Key"
        UUID user_id FK "Foreign Key to Users"
        string filename
        string original_filename
        bigint file_size
        string file_type
        string mime_type
        string storage_path
        string thumbnail_path
        int page_count
        enum status "uploaded|queued|processing|processed|completed|failed"
        timestamp upload_date
        timestamp processed_date
        jsonb metadata
        timestamp created_at
        timestamp updated_at
    }
    
    REDACTION_SESSIONS {
        UUID id PK "Primary Key"
        UUID document_id FK "Foreign Key to Documents"
        UUID user_id FK "Foreign Key to Users"
        string session_name
        jsonb entities "Detected PII Entities"
        int entities_approved
        int entities_rejected
        int entities_pending
        float confidence_threshold
        string redaction_method
        boolean auto_approve_high_confidence
        string status "draft|review|approved|applied"
        string redacted_document_path
        string redacted_filename
        timestamp created_at
        timestamp updated_at
        timestamp applied_at
    }
    
    DETECTED_ENTITIES {
        UUID id PK "Primary Key"
        UUID job_id FK "Foreign Key to Redaction Jobs"
        UUID document_id FK "Foreign Key to Documents"
        string entity_text
        string entity_type "PERSON|EMAIL|PHONE|SSN|etc"
        float confidence
        int page_number
        jsonb position_data "Bounding Box"
        boolean redacted
        string replacement_text
        string detection_method "spacy|regex|huggingface"
        timestamp created_at
    }
    
    AUDIT_LOGS {
        UUID id PK "Primary Key"
        UUID user_id FK "Foreign Key to Users"
        UUID document_id FK "Foreign Key to Documents"
        UUID job_id FK "Foreign Key to Redaction Jobs"
        string action "UPLOAD|DETECT|REDACT|DOWNLOAD"
        string resource_type "document|job|user"
        UUID resource_id
        jsonb details "Additional Info"
        inet ip_address
        string user_agent
        string session_id
        timestamp created_at
    }
    
    API_KEYS {
        UUID id PK "Primary Key"
        UUID user_id FK "Foreign Key to Users"
        string key_name
        string key_hash
        string key_prefix
        string permissions "Comma-separated"
        boolean is_active
        timestamp last_used_at
        timestamp expires_at
        timestamp created_at
    }
    
    PROCESSING_STATS {
        UUID id PK "Primary Key"
        UUID user_id FK "Foreign Key to Users"
        date date
        int documents_processed
        int entities_detected
        int entities_redacted
        int total_processing_time_seconds
        timestamp created_at
    }
    
    REDACTION_JOBS {
        UUID id PK "Primary Key"
        UUID document_id FK
        UUID user_id FK
        string job_name
        enum status "pending|processing|completed|failed"
        timestamp started_at
        timestamp completed_at
        jsonb results
    }
```

**Key Tables and Relationships:**

| Table | Purpose | Key Relationships |
|-------|---------|-------------------|
| **USERS** | User profiles and authentication | Parent to Documents, Sessions, Logs |
| **DOCUMENTS** | Uploaded documents metadata | Child of Users; Parent to Sessions, Entities |
| **REDACTION_SESSIONS** | Redaction workflow for each document | Child of Users & Documents |
| **DETECTED_ENTITIES** | PII entities found in documents | Child of Documents |
| **AUDIT_LOGS** | System activity and compliance tracking | Child of Users, Documents, Jobs |
| **API_KEYS** | API access tokens for developers | Child of Users |
| **PROCESSING_STATS** | Analytics and performance metrics | Child of Users |

---

## 4. Sequence Diagram

The Sequence Diagram shows the step-by-step flow of a typical document processing workflow.

```mermaid
sequenceDiagram
    actor User
    participant Frontend as Frontend<br/>Next.js
    participant API as API<br/>FastAPI
    participant Auth as Auth<br/>Supabase
    participant OCR as OCR<br/>Tesseract
    participant PII as PII Detection<br/>spaCy+HF
    participant Storage as Storage<br/>Supabase
    participant DB as Database<br/>PostgreSQL
    participant Redaction as Redaction<br/>Service
    
    Note over User,Redaction: 1. AUTHENTICATION PHASE
    User->>Frontend: Login with credentials
    Frontend->>Auth: Send email & password
    Auth-->>Frontend: Return JWT token
    Frontend->>Frontend: Store token locally
    
    Note over User,Redaction: 2. DOCUMENT UPLOAD PHASE
    User->>Frontend: Upload PDF/Image file
    Frontend->>API: POST /documents/upload (token + file)
    API->>Auth: Verify JWT token
    Auth-->>API: ✓ Valid user
    API->>Storage: Save original document
    Storage-->>API: ✓ File stored (storage_path)
    API->>DB: Insert document metadata
    DB-->>API: ✓ Document ID created
    API-->>Frontend: Return document_id
    Frontend-->>User: Show upload success
    
    Note over User,Redaction: 3. TEXT EXTRACTION PHASE
    API->>OCR: Extract text from document
    OCR->>OCR: Process PDF/Image
    OCR-->>API: Return extracted text
    API->>DB: Store extracted text
    DB-->>API: ✓ Text stored
    
    Note over User,Redaction: 4. PII DETECTION PHASE
    API->>PII: Detect PII in text
    PII->>PII: Run spaCy NER
    PII->>PII: Run HuggingFace NER
    PII->>PII: Run Regex patterns
    PII->>PII: Merge & deduplicate
    PII-->>API: Return entities list
    API->>DB: Store detected entities
    DB-->>API: ✓ Entities stored
    API-->>Frontend: Return entities (with positions)
    Frontend-->>User: Display PII for review
    
    Note over User,Redaction: 5. REVIEW & APPROVAL PHASE
    User->>Frontend: Review detected entities
    User->>Frontend: Approve/Reject entities
    Frontend->>API: POST /redaction/approve (approved_list)
    API->>DB: Update entity approval status
    DB-->>API: ✓ Updated
    API-->>Frontend: ✓ Approval saved
    Frontend-->>User: Show redaction ready
    
    Note over User,Redaction: 6. REDACTION PHASE
    User->>Frontend: Request redaction
    Frontend->>API: POST /redaction/apply (approved_entities)
    API->>Redaction: Apply redaction masks
    Redaction->>Redaction: Create black boxes/blur
    Redaction->>Redaction: Preserve layout
    Redaction-->>API: Return redacted document
    API->>Storage: Save redacted document
    Storage-->>API: ✓ Redacted file stored
    API->>DB: Update document status
    API->>DB: Store redaction results
    DB-->>API: ✓ Database updated
    API-->>Frontend: ✓ Redaction complete
    Frontend-->>User: Show download ready
    
    Note over User,Redaction: 7. DOWNLOAD & REPORTING PHASE
    User->>Frontend: Download redacted document
    Frontend->>API: GET /documents/{id}/download
    API->>Storage: Retrieve redacted file
    Storage-->>API: File stream
    API-->>Frontend: File binary
    Frontend-->>User: Download file
    API->>DB: Log audit event
    DB-->>API: ✓ Logged
    User->>Frontend: Request report
    Frontend->>API: GET /reports/{id}
    API->>DB: Query audit logs & stats
    DB-->>API: Return log data
    API->>API: Generate report
    API-->>Frontend: Return report (HTML/JSON/PDF)
    Frontend-->>User: Display/Download report
    
    Note over User,Redaction: Workflow Complete ✓
```

**Sequence Flow Phases:**

| Phase | Description | Time | Actors |
|-------|-------------|------|--------|
| **Authentication** | User login and JWT token generation | ~1-2s | User, Frontend, Auth |
| **Upload** | Document file upload to storage | ~2-5s | User, Frontend, API, Storage, DB |
| **Extraction** | Text extraction from PDF/image | ~1-3s | API, OCR |
| **Detection** | PII detection using multiple methods | ~2-8s | API, PII Service |
| **Review** | User reviews and approves entities | ~1-2 min | User, Frontend, API, DB |
| **Redaction** | Apply redaction to document | ~1-3s | API, Redaction Service, Storage |
| **Download** | User downloads redacted document | ~1-2s | User, Frontend, API, Storage |
| **Reporting** | Generate compliance report | ~1-2s | API, DB |

---

## Summary of Analysis Models

These four analysis models provide a comprehensive view of the PII Redactor system:

1. **Use Case Diagram** - Shows what the system does from user perspective
2. **Data Flow Diagram** - Shows how data moves through the system
3. **Entity-Relationship Diagram** - Shows data structure and relationships
4. **Sequence Diagram** - Shows detailed workflow and interactions

Together, they provide complete documentation of system architecture, data flow, entities, and processes.

---

**Document Version:** 1.0  
**Created:** November 4, 2025  
**Status:** Complete
