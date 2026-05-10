#!/usr/bin/env python3
"""
Test script to validate detection of critical structured identifiers (Employee ID, etc)
"""
import sys
sys.path.insert(0, '/Users/vikas/pii-redactor-1/backend')

from app.services.pii_detection_service import PIIDetectionService

# Test documents with structured identifiers
test_cases = [
    {
        'name': 'Employee ID Test',
        'text': 'This document contains internal employee evaluation details. Prepared by: Johnathan Doe Email: johnathan.doe@example.com Phone: +1-202-555-0148 Employee ID: EMP-99231 Address: 42 East Bridge Street, Springfield, CA 90210',
        'expected': ['EMP-99231', 'johnathan.doe@example.com', '+1-202-555-0148', 'Johnathan Doe']
    },
    {
        'name': 'Student ID Test',
        'text': 'Student Name: John Smith, Roll No: STU-2024001, Email: john.smith@college.edu, Phone: 555-123-4567',
        'expected': ['STU-2024001', 'john.smith@college.edu', '555-123-4567', 'John Smith']
    },
    {
        'name': 'Medical Record Test',
        'text': 'Patient: Jane Doe, Medical Record Number: MRN-999456, Doctor: Dr. Smith, Date: 15/11/2025',
        'expected': ['MRN-999456', 'Jane Doe', '15/11/2025']
    },
    {
        'name': 'Transaction ID Test',
        'text': 'Invoice details: Reference ID: REF-TXN-2025001, Amount: $1,500, Account: ACC-9876543210, Recipient: John Company Ltd',
        'expected': ['REF-TXN-2025001', 'ACC-9876543210']
    }
]

# Initialize service
service = PIIDetectionService()

print("=" * 80)
print("STRUCTURED IDENTIFIER DETECTION TEST")
print("=" * 80)

all_passed = True

for test_case in test_cases:
    print(f"\n[TEST] {test_case['name']}")
    print("-" * 80)
    
    entities = service.detect_pii(test_case['text'], confidence_threshold=0.85)
    
    # Extract detected text
    detected_texts = {e['text'] for e in entities}
    detected_by_label = {e['label']: e['text'] for e in entities}
    
    print(f"Text: {test_case['text'][:100]}...")
    print(f"\nTotal entities detected: {len(entities)}")
    print(f"Entity types: {', '.join(set(e['label'] for e in entities))}")
    
    # Check for expected detections
    print("\nExpected PII:")
    test_passed = True
    for expected in test_case['expected']:
        found = any(expected.lower() in d.lower() or d.lower() in expected.lower() for d in detected_texts)
        status = "[OK]" if found else "[MISSING]"
        print(f"  {status} {expected}")
        if not found:
            test_passed = False
            all_passed = False
    
    # Show all detected entities
    print("\nAll detected entities:")
    for entity in entities:
        print(f"  • {entity['label']:20} | '{entity['text']:30}' | Confidence: {entity['confidence']:.0%}")
    
    result = "[PASSED]" if test_passed else "[FAILED]"
    print(f"\n{result}")

print("\n" + "=" * 80)
if all_passed:
    print("[SUCCESS] All critical PII detection tests passed!")
else:
    print("[WARNING] Some expected PII was not detected")
print("=" * 80)
