#!/usr/bin/env python3
"""
Trace where BANK_ACCOUNT entity gets filtered
"""
import sys
sys.path.insert(0, '/c:/Users/vikas/pii-redactor-1/backend')

from app.services.pii_detection_service import PIIDetectionService
import logging

# Enable debug logging
logging.basicConfig(level=logging.DEBUG, format='%(name)s - %(levelname)s - %(message)s')

service = PIIDetectionService()
text = "Invoice details: Reference ID: REF-TXN-2025001, Amount: $1,500, Account: ACC-9876543210, Recipient: John Company Ltd"

print("=== Running detect_pii with DEBUG logging ===")
entities = service.detect_pii(text, confidence_threshold=0.85)
print(f"\nFinal entities: {len(entities)}")
for e in entities:
    print(f"  {e['label']:20} | '{e['text']:30}' | Confidence: {e['confidence']:.0%}")
