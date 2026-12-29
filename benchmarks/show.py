"""List what a benchmark run got wrong, briefly: python benchmarks/show.py benchmarks/.cache/*-receipts.json"""

import json
import sys

for path in sys.argv[1:]:
    print("##", path)
    for x in json.load(open(path))["failures"]:
        if x.get("field") == "line_items":
            short = [
                [(i.get("description"), i.get("amount")) for i in x[k]][:3] for k in ("want", "got")
            ]
            print(f"  {x['file']} items want {short[0]} got {short[1]}")
        else:
            print(
                f"  {x['file']} {x.get('field')} want {x.get('want')} got {x.get('got')} {x.get('error', '')}"
            )
