#!/usr/bin/env python3
"""
Direct test of regex detection
"""
import sys
sys.path.insert(0, '/c:/Users/vikas/pii-redactor-1/backend')

from app.services.pii_detection_service import PIIDetectionService

service = PIIDetectionService()
text = "Invoice details: Reference ID: REF-TXN-2025001, Amount: $1,500, Account: ACC-9876543210, Recipient: John Company Ltd"

print("=== Direct _detect_with_regex Test ===")
regex_entities = service._detect_with_regex(text)
print(f"\nTotal regex entities: {len(regex_entities)}")
for e in regex_entities:
    print(f"  {e['label']:20} | '{e['text']:30}' | Confidence: {e['confidence']:.0%}")

print("\n=== Full detect_pii Test ===")
all_entities = service.detect_pii(text, confidence_threshold=0.85)
print(f"\nTotal final entities: {len(all_entities)}")
for e in all_entities:
    print(f"  {e['label']:20} | '{e['text']:30}' | Confidence: {e['confidence']:.0%}")
