import aiohttp
import asyncio
import json
import datetime
import os

# --- CONFIGURATION ---
WINTER_URL = "https://mapsonline.modot.mo.gov/arcgis/rest/services/TravelerInformation/TravelerInformationMod/MapServer/26/query"

class Colors:
    PURPLE = '\033[95m'
    BLUE = '\033[94m'
    GREEN = '\033[92m'
    YELLOW = '\033[93m'
    RESET = '\033[0m'
    BOLD = '\033[1m'

def load_config():
    if not os.path.exists("segments.json"):
        print("❌ Error: segments.json not found.")
        return {}
    with open("segments.json", "r") as f:
        return json.load(f)

async def fetch_specific_ids(segment_config):
    headers = {"User-Agent": "Mozilla/5.0", "Referer": "https://traveler.modot.org/"}
    
    # 1. Gather all IDs from your JSON file
    all_ids = []
    for group, segments in segment_config.items():
        for seg in segments:
            all_ids.append(str(seg['id']))
    
    if not all_ids:
        print("❌ No IDs found in segments.json")
        return {}

    # 2. Build a SQL Query: "DATA_ID IN (22, 23, 24, ...)"
    # This matches EXACTLY your roads.
    where_clause = f"DATA_ID IN ({','.join(all_ids)})"

    params = {
        "where": where_clause,
        "outFields": "DATA_ID,ROAD_COND_CODE",
        "returnGeometry": "false",
        "f": "json"
    }

    print(f"DEBUG: Querying {len(all_ids)} specific road segments...")

    async with aiohttp.ClientSession(headers=headers) as session:
        try:
            async with session.post(WINTER_URL, data=params) as resp:
                if resp.status != 200:
                    print(f"❌ API Error: {resp.status}")
                    return {}
                
                data = await resp.json()
                features = data.get("features", [])
                
                print(f"DEBUG: API returned status for {len(features)} segments.")
                
                # Build Lookup Map
                lookup = {}
                for f in features:
                    attrs = f['attributes']
                    seg_id = attrs.get('DATA_ID')
                    cond = attrs.get('ROAD_COND_CODE')
                    
                    if seg_id is not None:
                        lookup[int(seg_id)] = cond
                
                return lookup
        except Exception as e:
            print(f"❌ Connection Error: {e}")
            return {}

def print_report(segment_config, conditions):
    now = datetime.datetime.now().strftime("%Y-%m-%d %I:%M %p")
    print(f"\n❄️  MoDOT ROAD REPORT - {now}")
    
    for group, segments in segment_config.items():
        print(f"\n{Colors.BOLD}--- {group.upper()} ---{Colors.RESET}")
        print("=" * 65)
        print(f"{'ROAD NAME':<40} | {'CONDITION'}")
        print("-" * 65)
        
        for seg in segments:
            seg_id = int(seg['id'])
            name = seg['name']
            
            # Lookup Status
            status = conditions.get(seg_id, "CLEAR")
            
            # Colors
            color = Colors.GREEN
            if status == "COVERED": color = Colors.PURPLE
            elif status == "PARTLY COVERED": color = Colors.BLUE
            elif status == "MOSTLY CLEAR": color = Colors.YELLOW
            
            print(f"{name:<40} | {color}{status}{Colors.RESET}")
        
        print("=" * 65)

async def main():
    config = load_config()
    if not config: return

    conditions = await fetch_specific_ids(config)
    print_report(config, conditions)

if __name__ == "__main__":
    asyncio.run(main())
