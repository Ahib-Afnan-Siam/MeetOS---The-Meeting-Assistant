"""HRIS API client for validating user credentials."""

import httpx
from app.infrastructure.config import get_settings


async def validate_hris_login(employee_id: str, password: str) -> bool:
    """
    Validate user credentials against HRIS API.
    
    Args:
        employee_id: Employee ID to validate
        password: HRIS password
        
    Returns:
        True if credentials are valid, False otherwise
    """
    settings = get_settings()
    
    print("[DEBUG] Loading HRIS settings from config")
    hris_api_url = settings.hris_api_url.strip().strip('`')
    hris_auth_header = settings.hris_auth_header.strip().strip('`')
    hris_s_key = settings.hris_s_key.strip().strip('`')
    
    print(f"[DEBUG] HRIS API URL (from config): {hris_api_url}")
    print(f"[DEBUG] HRIS Auth Header set: {bool(hris_auth_header)}")
    print(f"[DEBUG] HRIS S_KEY set: {bool(hris_s_key)}")
    
    payload = {
        "UserName": employee_id,
        "Password": password
    }
    
    headers = {
        "Content-Type": "application/json",
        "Authorization": hris_auth_header,
        "S_KEYL": hris_s_key
    }
    
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            print(f"Calling HRIS API at: {hris_api_url}")
            print(f"Payload: {payload}")
            print(f"Headers: {headers}")
            response = await client.post(
                hris_api_url,
                json=payload,
                headers=headers
            )
            print(f"HRIS Response status: {response.status_code}")
            print(f"HRIS Response: {response.text}")
            response.raise_for_status()
            data = response.json()
            # Check both "isSuccess" as string and boolean
            return data.get("isSuccess") in (True, "true", "True")
    except Exception as e:
        # Log error but don't expose details
        print(f"HRIS validation error: {str(e)}")
        import traceback
        print(f"HRIS validation stack trace: {traceback.format_exc()}")
        return False
