import aiohttp
import asyncio
import json
import webbrowser
import os

# --- CONFIGURATION ---
WINTER_URL = "https://mapsonline.modot.mo.gov/arcgis/rest/services/TravelerInformation/TravelerInformationMod/MapServer/26/query"
HTML_FILENAME = "modot_universal_map.html"

async def fetch_all_cursor():
    headers = {"User-Agent": "Mozilla/5.0", "Referer": "https://traveler.modot.org/"}
    
    all_features = []
    last_max_id = -1
    batch_size = 1000
    
    # Based on your previous logs, the field is OBJECT_ID (with underscore)
    oid_field = "OBJECT_ID" 
    
    async with aiohttp.ClientSession(headers=headers) as session:
        print("🚜 Starting Universal Download (Cursor Mode)...")
        
        while True:
            print(f"   Fetching records where {oid_field} > {last_max_id}...", end="", flush=True)
            
            # Query: Give me the next batch of IDs higher than the last one I saw
            params = {
                "where": f"{oid_field} > {last_max_id}",
                "outFields": f"{oid_field},DATA_ID,ROAD_COND_CODE",
                "returnGeometry": "true",
                # We order by ID so we process them in chunks
                "orderByFields": f"{oid_field} ASC",
                "resultRecordCount": str(batch_size),
                "f": "json"
            }
            
            try:
                async with session.post(WINTER_URL, data=params) as resp:
                    if resp.status != 200:
                        print(f" ❌ HTTP {resp.status}")
                        break
                    
                    data = await resp.json()
                    
                    if "error" in data:
                        print(f" ❌ API Error: {data['error']['message']}")
                        # Fallback: Try 'OBJECTID' without underscore if the first try failed
                        if oid_field == "OBJECT_ID":
                            print("   ⚠️ Retrying with 'OBJECTID'...")
                            oid_field = "OBJECTID"
                            continue
                        break

                    features = data.get("features", [])
                    count = len(features)
                    
                    if count == 0:
                        print(" ✅ Done (End of Database).")
                        break
                    
                    print(f" ✅ Got {count} segments.")
                    all_features.extend(features)
                    
                    # Find the highest ID in this batch to set the cursor for the next batch
                    current_max = -1
                    for f in features:
                        fid = f['attributes'].get(oid_field)
                        if fid and fid > current_max:
                            current_max = fid
                    
                    # If we didn't move forward, stop (avoid infinite loop)
                    if current_max <= last_max_id:
                        print("   ⚠️ Cursor didn't move. Stopping.")
                        break
                        
                    last_max_id = current_max

            except Exception as e:
                print(f" ❌ Connection Error: {e}")
                break
                
    return all_features

def generate_html(features):
    print(f"\n🎨 Generating {HTML_FILENAME} with {len(features)} total segments...")
    
    clean_data = []
    ids_seen = set()
    
    for f in features:
        attrs = f.get('attributes', {})
        geo = f.get('geometry', {})
        
        # User ID (DATA_ID) is for display, System ID (OBJECT_ID) is for uniqueness
        user_id = attrs.get('DATA_ID')
        sys_id = attrs.get('OBJECT_ID') or attrs.get('OBJECTID')
        
        # Use DATA_ID for display if possible
        display_id = user_id if user_id else sys_id
        
        if display_id in ids_seen: continue
        ids_seen.add(display_id)
        
        if geo.get('paths') and display_id:
            clean_data.append({
                "id": display_id,
                "condition": attrs.get('ROAD_COND_CODE', 'Unknown'),
                "paths": geo['paths']
            })

    html = f"""
<!DOCTYPE html>
<html>
<head>
    <title>MoDOT Universal Map</title>
    <meta charset="utf-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css" />
    <script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>
    <style>
        body {{ margin: 0; padding: 0; font-family: sans-serif; }}
        #map {{ width: 100%; height: 100vh; }}
        #controls {{
            position: absolute; top: 20px; right: 20px; z-index: 1000;
            background: white; padding: 15px; border-radius: 8px;
            box-shadow: 0 4px 6px rgba(0,0,0,0.3); width: 250px;
        }}
        input, button {{ width: 100%; padding: 8px; margin-bottom: 5px; box-sizing: border-box; }}
        button {{ width: 100%; padding: 8px; background: #0078D7; color: white; border: none; cursor: pointer; }}
        button:hover {{ background: #005a9e; }}
        .legend {{ font-size: 0.8em; margin-top: 10px; }}
    </style>
</head>
<body>
    <div id="controls">
        <h3>Segment Search</h3>
        <input type="text" id="searchBox" placeholder="Enter ID (e.g. 22)" onkeydown="if(event.key==='Enter') findSegment()">
        <button onclick="findSegment()">Find Segment</button>
        <div id="status" style="margin-top:10px; font-size:0.9em;">Loaded {len(clean_data)} segments.</div>
        <div class="legend">
            <span style="color:purple">■</span> Covered
            <span style="color:blue">■</span> Partly Covered
            <span style="color:green">■</span> Clear
        </div>
    </div>
    <div id="map"></div>
    <script>
        var map = L.map('map').setView([38.5, -92.2], 7);
        L.tileLayer('https://{{s}}.tile.openstreetmap.org/{{z}}/{{x}}/{{y}}.png', {{ attribution: '&copy; OSM' }}).addTo(map);

        var data = {json.dumps(clean_data)};
        var lookup = {{}};
        var activeGroup = [];

        function swap(c) {{ return c.map(p => [p[1], p[0]]); }}

        data.forEach(seg => {{
            var color = '#00FF00';
            if (seg.condition === 'COVERED') color = '#800080';
            if (seg.condition === 'PARTLY COVERED') color = '#0000FF';

            seg.paths.forEach(path => {{
                var line = L.polyline(swap(path), {{ color: color, weight: 3, opacity: 0.7 }}).addTo(map);
                
                var content = "<b>ID: " + seg.id + "</b><br>" + seg.condition;
                line.bindPopup(content);
                
                line.on('click', function(e) {{
                     L.popup().setLatLng(e.latlng).setContent(content).openOn(map);
                     console.log("ID Clicked: " + seg.id);
                }});

                if (!lookup[seg.id]) lookup[seg.id] = [];
                lookup[seg.id].push(line);
            }});
        }});

        function findSegment() {{
            var id = document.getElementById('searchBox').value.trim();
            
            // Clear previous
            activeGroup.forEach(l => l.setStyle({{ weight: 3, color: l.options.origColor || l.options.color }}));
            activeGroup = [];

            if (lookup[id]) {{
                var lines = lookup[id];
                map.fitBounds(lines[0].getBounds(), {{maxZoom: 12}});
                
                lines.forEach(l => {{
                    l.options.origColor = l.options.color;
                    l.setStyle({{ weight: 10, color: 'orange' }});
                    l.openPopup();
                    activeGroup.push(l);
                }});
                document.getElementById('status').innerText = "✅ Found ID " + id;
            }} else {{
                document.getElementById('status').innerText = "❌ ID " + id + " not found.";
            }}
        }}
    </script>
</body>
</html>
    """
    
    with open(HTML_FILENAME, "w", encoding="utf-8") as f:
        f.write(html)
    
    print(f"✅ Generated {HTML_FILENAME}")
    print("🚀 Opening map...")
    webbrowser.open('file://' + os.path.realpath(HTML_FILENAME))

async def main():
    features = await fetch_all_cursor()
    if features:
        generate_html(features)
    else:
        print("❌ No data downloaded.")

if __name__ == "__main__":
    asyncio.run(main())
