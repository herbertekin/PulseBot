
import os
from dotenv import load_dotenv
from supabase import create_client

load_dotenv()

SUPABASE_URL = os.getenv("SUPABASE_URL")
SUPABASE_SECRET_KEY = os.getenv("SUPABASE_SECRET_KEY")

if not SUPABASE_URL or not SUPABASE_SECRET_KEY:
    raise RuntimeError("Supabase credentials missing from .env")

supabase = create_client(
    SUPABASE_URL,
    SUPABASE_SECRET_KEY
)

def test_connection():
    result = supabase.table("connection_test").insert({
        "message": "Pulse Bot connected successfully!"
    }).execute()

    print("SUPABASE CONNECTION SUCCESSFUL!")
    print("Test record:", result.data)

    record_id = result.data[0]["id"]

    supabase.table("connection_test").delete().eq(
        "id", record_id
    ).execute()

    print("Test record cleaned up successfully!")

if __name__ == "__main__":
    test_connection()
