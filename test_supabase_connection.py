from src.database.supabase_client import get_supabase_client

try:
    supabase = get_supabase_client()

    response = supabase.table("test_connection").select("*").limit(1).execute()

    print("Supabase connection successful!")

except Exception as error:
    print("Supabase connection failed:")
    print(error)