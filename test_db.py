import pg8000.native

try:
    # Option A: Raw Password
    con = pg8000.native.Connection(
        user="postgres.ooswabmlwiqifsirfhfb",
        password="H4b!b0Ar9486",
        host="aws-1-eu-west-1.pooler.supabase.com",
        port=6543,
        database="postgres"
    )
    print("✅ Connection Successful!")
except Exception as e:
    print(f"❌ Connection Failed: {e}")
