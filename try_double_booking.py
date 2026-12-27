"""Twenty people try to hold the same seat at the same moment. Only one should win.

Keep the API running in another terminal window, then:  .venv/bin/python try_double_booking.py
"""

import json
import urllib.error
import urllib.request
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

SEAT = {"trip_id": 1, "seat_no": "U10"}


def try_to_hold(_person):
    request = urllib.request.Request(
        "http://127.0.0.1:8000/holds",
        data=json.dumps(SEAT).encode(),
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(request):
            return "got the seat"
    except urllib.error.HTTPError as error:
        return json.load(error)["detail"]


with ThreadPoolExecutor(max_workers=20) as people:
    results = Counter(people.map(try_to_hold, range(20)))

for result, count in results.items():
    print(f"{count:2}  {result}")
