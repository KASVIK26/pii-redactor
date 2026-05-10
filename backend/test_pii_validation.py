#!/usr/bin/env python3
"""
Test script to validate the improved PII detection with post-processing filters
"""
import sys
sys.path.insert(0, '/Users/vikas/pii-redactor-1/backend')

from app.services.pii_detection_service import PIIDetectionService
import json

# Test document from the images
test_text = """Internal Evaluation Report – Q3 2025

This document contains internal employee evaluation details. Prepared by: Johnathan Doe Email: johnathan.doe@example.com Phone: +1-202-555-0148 Address: 42 East Bridge Street, Springfield, CA 90210

Summary
The employee performance was reviewed across multiple metrics including project delivery, collaboration, compliance training, and customer satisfaction. Key Observations - Consistently meets deadlines and manages critical tasks effectively. - Completed all compliance modules by 14/08/2025. - Assigned to client: Northwind Global Industries. - Demonstrates leadership potential and strong analytical reasoning. Recommendations The employee is advised to pursue additional certification to support upcoming AI-driven initiatives.

---

Client Interaction Log – Confidential

Client Name: Maria Henderson Client Email: maria.henderson@northwind.com Client Phone: +44 7300 555421 Meeting Date: 02/09/2025 Location: London Office – 11 Baker Street, W1U 3BW

Summary of Discussion
The client requested an upgraded analytics dashboard for quarterly forecasting. Particular requirements include: - Improved anomaly detection - Faster reporting pipeline - Role‐based access control - Secure export of PDF and CSV reports FollowIup Actions 1. Prepare system architecture draft by 10/09/2025. 2. Schedule technical consultation with DevOps team. 3. Begin user‐persona mapping for final delivery."""

# Initialize service
service = PIIDetectionService()

# Detect entities
print("=" * 80)
print("PII DETECTION TEST WITH VALIDATION FILTERS")
print("=" * 80)
print("\nRunning detection on test document...\n")

entities = service.detect_pii(test_text, confidence_threshold=0.85)

# Analysis
print("\n" + "=" * 80)
print("RESULTS SUMMARY")
print("=" * 80)

# Group by label
by_label = {}
for entity in entities:
    label = entity['label']
    if label not in by_label:
        by_label[label] = []
    by_label[label].append(entity)

print(f"\nTotal Valid Entities Detected: {len(entities)}\n")

for label in sorted(by_label.keys()):
    entities_of_type = by_label[label]
    print(f"\n{label} ({len(entities_of_type)} found):")
    print("-" * 60)
    for entity in entities_of_type:
        print(f"  • '{entity['text']}' | Confidence: {entity['confidence']:.0%} | Method: {entity['method']}")

# Expected vs Actual
print("\n" + "=" * 80)
print("VALIDATION ANALYSIS")
print("=" * 80)

expected = {
    'EMAIL': ['johnathan.doe@example.com', 'maria.henderson@northwind.com'],
    'PHONE': ['202-555-0148', '+44 7300 555421'],
    'PERSON': ['Johnathan Doe', 'Maria Henderson'],
    'LOCATION': ['Springfield', 'Baker Street', 'London', 'London Office'],
    'ORGANIZATION': ['Northwind Global Industries', 'DevOps'],
    'DATE': ['14/08/2025', '02/09/2025', '10/09/2025']
}

# Check what was correctly detected
correct_detections = []
missed_detections = []

for label, texts in expected.items():
    detected_texts = {e['text'] for e in entities if e['label'] == label}
    
    for text in texts:
        if any(text.lower() in d.lower() or d.lower() in text.lower() for d in detected_texts):
            correct_detections.append(f"✓ {label}: {text}")
        else:
            missed_detections.append(f"✗ MISSED {label}: {text}")

print("\n[CORRECT DETECTIONS]:")
for item in correct_detections:
    print(f"  {item}")

if missed_detections:
    print("\n[MISSED DETECTIONS]:")
    for item in missed_detections:
        print(f"  {item}")

# Check for false positives from previous run
false_positives = [
    ('DATE', '7300 555421', 'Phone number wrongly classified as DATE'),
    ('DATE', 'quarterly', 'Generic word wrongly classified as DATE'),
    ('ORGANIZATION', 'PDF', 'Format name wrongly classified as ORGANIZATION'),
    ('ORGANIZATION', 'CSV', 'Format name wrongly classified as ORGANIZATION'),
    ('ORGANIZATION', 'London Office', 'Should be LOCATION not ORGANIZATION'),
]

print("\n" + "=" * 80)
print("FALSE POSITIVE ELIMINATION CHECK")
print("=" * 80)

false_pos_found = []
for label, text, reason in false_positives:
    found = any(e['text'].lower() == text.lower() and e['label'] == label for e in entities)
    status = "[STILL PRESENT]" if found else "[FIXED]"
    print(f"\n{status}: {reason}")
    print(f"  Looking for: {label} = '{text}'")
    if found:
        false_pos_found.append(reason)

print("\n" + "=" * 80)
if not false_pos_found:
    print("[SUCCESS] ALL FALSE POSITIVES HAVE BEEN ELIMINATED!")
else:
    print(f"[REMAINING] {len(false_pos_found)} FALSE POSITIVES STILL DETECTED:")
    for fp in false_pos_found:
        print(f"  • {fp}")
print("=" * 80)
