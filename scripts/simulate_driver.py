import requests
import time
import sys
import random

# --- CONFIGURATION ---
BASE_URL = "http://127.0.0.1:5000/tracking"

if len(sys.argv) < 2:
    print("❌ Usage: python simulate_driver.py <TRACKING_TOKEN>")
    sys.exit(1)

TOKEN = sys.argv[1]

def simulate():
    print(f"📡 Fetching delivery details for: {TOKEN}...")
    
    # 1. Ask the backend for the destination
    try:
        info_res = requests.get(f"{BASE_URL}/api/driver/update/{TOKEN}")
        if info_res.status_code != 200:
            print(f"❌ Server Error: {info_res.status_code}")
            return
        
        details = info_res.json()
        dest_lat = details['dest']['lat']
        dest_lng = details['dest']['lng']
        customer = details.get('customer', 'Customer')
        
        print(f"📍 Target Found: Driving to {customer} at ({dest_lat}, {dest_lng})")
    except Exception as e:
        print(f"⚠️ Could not connect to backend: {e}")
        return

    # Start Position (Kantin Kwari)
    curr_lat, curr_lng = 12.0022, 8.5920
    battery = 98

    # 2. Drive towards the destination
    for i in range(1, 41):
        # Calculate direction
        lat_diff = dest_lat - curr_lat
        lng_diff = dest_lng - curr_lng
        
        # Move 15% closer each step
        curr_lat += (lat_diff * 0.15)
        curr_lng += (lng_diff * 0.15)
        
        # Add tiny jitter so it looks like a real moving truck on the map
        curr_lat += random.uniform(-0.0001, 0.0001)
        curr_lng += random.uniform(-0.0001, 0.0001)

        if i % 5 == 0: battery -= 1

        payload = {"lat": curr_lat, "lng": curr_lng, "battery": battery}
        
        try:
            res = requests.post(f"{BASE_URL}/api/driver/update/{TOKEN}", json=payload)
            data = res.json()
            dist = data.get('dist', 999)

            print(f"Step {i:02} | Dist: {dist:.2f}km | GPS: {curr_lat:.4f}, {curr_lng:.4f}")

            if dist <= 0.3:
                print("\n🎯 GEOFENCE TRIGGERED: Driver has arrived!")
                print("🏁 Signature pad is now active on the driver console.")
                break
        except Exception as e:
            print(f"Error: {e}")
            break
            
        time.sleep(1.5)

if __name__ == "__main__":
    simulate()
