import os

# The challenge tests import app.config like the app does. These are test values, so no .env is needed,
# and the shipping key is the known test value the key-logging test can look for.
os.environ.setdefault("LLM_BASE_URL", "http://fake-gateway.invalid/v1")
os.environ.setdefault("LLM_API_KEY", "sk-test-not-real")
os.environ.setdefault("JWT_SECRET", "test-only-jwt-secret-not-used-anywhere-else")
os.environ["SHIPPING_API_URL"] = "http://shipping-api.invalid"
os.environ["SHIPPING_API_KEY"] = "test-shipping-key"
