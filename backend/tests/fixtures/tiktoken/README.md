# tiktoken cache for the tests

`9b5ad71b2ce5302211f9c61530b329a4922fc6a4` is the `cl100k_base` encoding file that tiktoken downloads on first use
(the name is the SHA-1 of its download URL). `tests/conftest.py` points `TIKTOKEN_CACHE_DIR` here, so the tests
never download it. tiktoken checks the file's SHA-256 before it uses it.
