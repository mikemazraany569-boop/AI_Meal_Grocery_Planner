
import streamlit as st
from supabase import create_client


@st.cache_resource
def get_supabase_client():
    """Create and cache the Supabase client."""

    try:
        supabase_url = st.secrets["SUPABASE_URL"]
        supabase_key = st.secrets["SUPABASE_KEY"]

        client = create_client(
            supabase_url,
            supabase_key
        )

        return client

    except Exception as error:
        raise RuntimeError(
            f"Could not connect to Supabase: {error}"
        ) from error
