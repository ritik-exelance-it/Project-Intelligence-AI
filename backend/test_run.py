"""Quick test script to verify backend functionality."""
import sys
from urllib.parse import urlsplit

from app.core.config import settings
from app.core.logging import configure_logging, get_logger
from app.core.local_test_guard import require_local_supabase_url

configure_logging()
logger = get_logger(__name__)

def main():
    """Run basic verification tests."""
    try:
        require_local_supabase_url(settings.SUPABASE_URL)
    except ValueError as error:
        print(str(error))
        return 2

    print("=" * 60)
    print("Project Intelligence AI - Backend Verification")
    print("=" * 60)
    print()
    
    # Test 1: Configuration
    print("✓ Testing Configuration...")
    print(f"  Environment: {settings.ENVIRONMENT}")
    print(f"  API Version: {settings.API_VERSION}")
    print(f"  API Title: {settings.API_TITLE}")
    print(f"  Supabase host: {urlsplit(settings.SUPABASE_URL).hostname}")
    print()
    
    # Test 2: Logging
    print("✓ Testing Logging...")
    logger.info("test_log_message", status="working")
    print("  Logging configured successfully")
    print()
    
    # Test 3: Check required env vars
    print("✓ Checking Environment Variables...")
    required_vars = [
        "SUPABASE_URL",
        "SUPABASE_SERVICE_ROLE_KEY",
    ]
    
    all_set = True
    for var in required_vars:
        value = getattr(settings, var, None)
        if value and len(value) > 10:
            print(f"  ✓ {var}: Set")
        else:
            print(f"  ✗ {var}: Missing or invalid")
            all_set = False
    print()
    
    # Test 4: Ollama config
    print("✓ Ollama Configuration...")
    print(f"  Base URL: {settings.OLLAMA_BASE_URL}")
    print(f"  Chat Model: {settings.OLLAMA_CHAT_MODEL}")
    print(f"  Embedding Model: {settings.OLLAMA_EMBEDDING_MODEL}")
    print()
    
    # Test 5: File upload config
    print("✓ File Upload Configuration...")
    print(f"  Max file size: {settings.MAX_FILE_SIZE_MB}MB")
    print(f"  Allowed extensions: {len(settings.allowed_extensions_list)} types")
    print(f"  Extensions: {', '.join(settings.allowed_extensions_list)}")
    print()
    
    # Summary
    print("=" * 60)
    if all_set:
        print("✅ All checks passed! Backend is ready to run.")
        print()
        print("Start the server with:")
        print("  uvicorn app.main:app --reload --host 0.0.0.0 --port 8000")
        return 0
    else:
        print("❌ Some environment variables are missing.")
        print()
        print("Please check your .env file and ensure all required")
        print("variables are set. See .env.example for reference.")
        return 1

if __name__ == "__main__":
    sys.exit(main())
