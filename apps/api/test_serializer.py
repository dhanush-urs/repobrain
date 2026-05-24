from app.workers.celery_app import celery_app
from kombu.serialization import registry
from app.utils.text import sanitize_payload

payload = {"test": "\ud83d", "nested": ["\u2014"]}
print("Original payload:", payload)

# Test our text utility
sanitized = sanitize_payload(payload)
print("Sanitized:", sanitized)

# Test kombu registry
import kombu.serialization
encoded = kombu.serialization.dumps(payload, serializer='safe_json')
print("Encoded:", encoded)
decoded = kombu.serialization.loads(*encoded)
print("Decoded:", decoded)
