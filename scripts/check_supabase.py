"""Read-only Supabase Management API status check. No DB or project mutations."""
import json
import os
import re
import sys
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


def check_project_status(project_ref, access_token, open_url=urlopen):
    if not re.fullmatch(r"[a-z0-9]{20}", project_ref or "") or not access_token:
        raise ValueError("Configure SUPABASE_PROJECT_REF and SUPABASE_ACCESS_TOKEN in GitHub Actions secrets.")
    request = Request("https://api.supabase.com/v1/projects", headers={
        "Authorization": f"Bearer {access_token}", "Accept": "application/json",
    })
    with open_url(request, timeout=30) as response:
        projects = json.load(response)
    if not isinstance(projects, list):
        raise ValueError("Unexpected Supabase project response.")
    for project in projects:
        if project.get("ref") == project_ref or project.get("id") == project_ref:
            return project.get("status", "UNKNOWN")
    raise ValueError("Configured Supabase project not found or token cannot access it.")


def main():
    project_ref = os.getenv("SUPABASE_PROJECT_REF")
    access_token = os.getenv("SUPABASE_ACCESS_TOKEN")
    if not project_ref or not access_token:
        print("::error::Set SUPABASE_PROJECT_REF and SUPABASE_ACCESS_TOKEN in GitHub Actions secrets.")
        return 1
    try:
        status = check_project_status(project_ref, access_token)
    except HTTPError as exc:
        print(f"::error::Supabase status check failed (HTTP {exc.code}). Check the token and permissions.")
        return 1
    except (ValueError, URLError, TimeoutError, OSError):
        print("::error::Supabase status could not be verified. Check configured secrets, network and project access.")
        return 1
    if status == "ACTIVE_HEALTHY":
        print("Supabase project is active and healthy.")
        return 0
    if status == "INACTIVE":
        print("::error::Supabase project is inactive/paused. Check the Dashboard and resume if needed.")
    else:
        print("::error::Supabase project is not ACTIVE_HEALTHY. Check the Dashboard.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
