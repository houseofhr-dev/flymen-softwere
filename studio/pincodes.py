"""Look up only public Indian postal information; account details stay local."""
import json
import re
from urllib.error import URLError
from urllib.request import Request, urlopen

from django.core.cache import cache
from django.http import JsonResponse
from django.views.decorators.http import require_GET
from .views import api_auth
from .access import owners_only


@require_GET
@api_auth
@owners_only
def pincode_lookup(request):
    pin = request.GET.get("pin", "").strip()
    if not re.fullmatch(r"[1-9][0-9]{5}", pin):
        return JsonResponse({"error": "Enter a six-digit PIN code."}, status=400)
    key = f"postal-pin-v1:{pin}"
    cached = cache.get(key)
    if cached is not None:
        return JsonResponse({"localities": cached})
    try:
        query = Request(f"https://api.postalpincode.in/pincode/{pin}", headers={"User-Agent": "FlymenClothing/1.0", "Accept": "application/json"})
        with urlopen(query, timeout=8) as response:
            raw = response.read(262145)
        if len(raw) > 262144:
            raise ValueError("Postal response too large")
        payload = json.loads(raw)
        if not isinstance(payload, list) or not payload or not isinstance(payload[0], dict):
            raise ValueError("Unexpected postal response")
        result = payload[0]
        if result.get("Status") == "Error":
            return JsonResponse({"error": "No locations found. You can enter the address manually."}, status=404)
        if result.get("Status") != "Success" or not isinstance(result.get("PostOffice"), list):
            raise ValueError("Postal lookup unavailable")
        localities = []
        for office in result["PostOffice"]:
            if not isinstance(office, dict) or str(office.get("Pincode")) != pin:
                continue
            values = [office.get(field) for field in ("Name", "District", "State")]
            if not all(isinstance(value, str) and value.strip() and len(value) <= 120 for value in values):
                continue
            item = dict(zip(("locality", "district", "state"), (value.strip() for value in values)))
            if item not in localities:
                localities.append(item)
        if not localities:
            raise ValueError("No usable postal locations")
        localities.sort(key=lambda item: item["locality"].casefold())
        cache.set(key, localities, 86400)
        return JsonResponse({"localities": localities})
    except (URLError, OSError, ValueError, TypeError):
        return JsonResponse({"error": "PIN lookup is unavailable. Enter the address manually or try again."}, status=503)
