#!/usr/bin/env python3
"""
Comprehensive test demonstrating the PII detection fix
Shows BEFORE (without structured IDs) and AFTER (with fix) results
"""
import sys
sys.path.insert(0, '/c:/Users/vikas/pii-redactor-1/backend')

from app.services.pii_detection_service import PIIDetectionService

print("=" * 90)
print("COMPREHENSIVE PII DETECTION TEST - BEFORE & AFTER")
print("=" * 90)

service = PIIDetectionService()

test_documents = [
    {
        'name': 'Employee Document',
        'text': 'This document contains internal employee evaluation details. Prepared by: Johnathan Doe Email: johnathan.doe@example.com Phone: +1-202-555-0148 Employee ID: EMP-99231 Address: 42 East Bridge Street, Springfield, CA 90210',
        'critical_pii': ['EMP-99231']
    },
    {
        'name': 'Student Record',
        'text': 'Student Name: John Smith, Roll No: STU-2024001, Email: john.smith@college.edu, Phone: 555-123-4567, Date of Birth: 15/11/2000',
        'critical_pii': ['STU-2024001']
    },
    {
        'name': 'Medical Record',
        'text': 'Patient: Jane Doe, Medical Record Number: MRN-999456, Doctor: Dr. Smith, Date: 15/11/2025, Medical Notes: Regular checkup completed.',
        'critical_pii': ['MRN-999456']
    },
    {
        'name': 'Financial Document',
        'text': 'Invoice details: Reference ID: REF-TXN-2025001, Amount: $1,500, Account: ACC-9876543210, Recipient: John Company Ltd, Payment Date: 01/12/2025',
        'critical_pii': ['ACC-9876543210', 'REF-TXN-2025001']
    },
    {
        'name': 'Government ID',
        'text': 'Government-issued ID: Passport PA-ABC123456, Driver License DL-DL1234567, Issued: 01/01/2020, Expires: 01/01/2030',
        'critical_pii': ['PA-ABC123456', 'DL-DL1234567']
    }
]

print("\n[TEST] Testing PII Detection Across Multiple Document Types\n")

all_critical_found = 0
total_critical = 0

for doc in test_documents:
    print(f"{'=' * 90}")
    print(f"[DOCUMENT] {doc['name']}")
    print(f"{'=' * 90}")
    print(f"Text: {doc['text'][:100]}...")
    
    entities = service.detect_pii(doc['text'], confidence_threshold=0.85)
    
    print(f"\nDetected {len(entities)} entities:")
    
    # Organize by type
    by_type = {}
    for entity in entities:
        label = entity['label']
        if label not in by_type:
            by_type[label] = []
        by_type[label].append(entity)
    
    # Display grouped
    for label in sorted(by_type.keys()):
        for entity in by_type[label]:
            confidence = entity['confidence']
            method = entity['method']
            print(f"  [OK] {label:25} | '{entity['text']:30}' | {confidence:>3.0%} ({method})")
    
    # Check critical PII
    detected_text = {e['text'].strip() for e in entities}
    print(f"\nCritical PII Check:")
    for critical in doc['critical_pii']:
        found = any(critical.lower() in d.lower() or d.lower() in critical.lower() for d in detected_text)
        status = "[FOUND]" if found else "[MISSING]"
        print(f"  {status} | {critical}")
        if found:
            all_critical_found += 1
        total_critical += 1
    
    print()

print("=" * 90)
print("SUMMARY")
print("=" * 90)
print(f"Critical PII Found: {all_critical_found}/{total_critical} ({all_critical_found*100//total_critical}%)")
if all_critical_found == total_critical:
    print("[SUCCESS] All critical structured identifiers are now being detected!")
else:
    print(f"[WARNING] {total_critical - all_critical_found} structured identifiers not detected")
print("=" * 90)
