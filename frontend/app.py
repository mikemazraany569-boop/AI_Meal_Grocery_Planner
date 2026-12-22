
import base64
import json
import inspect
import logging
import re
import sys
import time
import uuid
import tempfile
from datetime import date, datetime, timezone
from html import escape
from io import BytesIO
from pathlib import Path

import streamlit as st

try:
    from supabase import create_client
except ImportError:
    create_client = None

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import cm
from reportlab.platypus import (
    SimpleDocTemplate,
    Paragraph,
    Spacer,
    PageBreak,
    HRFlowable,
)

logger = logging.getLogger(__name__)

# ============================================================
# PROJECT PATH
# ============================================================

PROJECT_ROOT = Path(__file__).resolve().parents[1]

if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

# ============================================================
# PROJECT IMPORTS
# ============================================================

from src.rag.recipe_retriever import RecipeRetriever
from src.rag.recipe_index_manager import RecipeIndexManager
from src.planner.weekly_meal_planner import WeeklyMealPlanner
from src.vision.detection_inventory_service import DetectionInventoryService

# ============================================================
# PAGE CONFIGURATION
# ============================================================

st.set_page_config(
    page_title="Lebanese Meal & Grocery Planner",
    page_icon="🍽️",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ============================================================
# SESSION STATE
# ============================================================

def initialize_state():
    defaults = {
        "inventory": [],
        "input_method": None,
        "inventory_confirmed": False,
        "detection_result": None,
        "detection_saved": False,
        "detection_service": None,
        "last_detection_error": None,
        "detection_session_id": 0,
        "recipe_retriever": None,
        "weekly_meal_planner": None,
        "recipe_retrieval_result": None,
        "selected_recipe_ids": [],
        "meal_plan_candidates": None,
        "meal_plan_result": None,
        "grocery_result": None,
        "service_error": None,
        "index_load_info": None,
        "food_preferences_confirmed": False,
        "food_preferences_profile": {},
        "supabase_client": None,
        "supabase_auth_method": None,
        "supabase_user_id": None,
        "supabase_user_email": None,
        "supabase_data_loaded": False,
        "inventory_input_metadata": {},
        "latest_planning_session_id": None,
        "persistence_error": None,
        "database_restore_error": None,
    }

    for key, value in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = value


initialize_state()


# ============================================================
# SUPABASE AUTHENTICATION AND PERSISTENCE
# ============================================================

def _supabase_credentials():
    """Read the public Supabase URL and publishable/anon key from secrets."""
    try:
        section = st.secrets.get("supabase", {})
        if not isinstance(section, dict):
            section = dict(section)

        url = (
            section.get("url")
            or st.secrets.get("SUPABASE_URL")
            or st.secrets.get("supabase_url")
        )
        key = (
            section.get("publishable_key")
            or section.get("anon_key")
            or st.secrets.get("SUPABASE_PUBLISHABLE_KEY")
            or st.secrets.get("SUPABASE_ANON_KEY")
        )
        return url, key
    except Exception:
        return None, None


def get_supabase_client():
    """Create one Supabase client per Streamlit browser session."""
    existing = st.session_state.get("supabase_client")
    if existing is not None:
        return existing

    if create_client is None:
        return None

    url, key = _supabase_credentials()
    if not url or not key:
        return None

    client = create_client(url, key)
    st.session_state.supabase_client = client
    return client


def _field(value, name, default=None):
    if isinstance(value, dict):
        return value.get(name, default)
    return getattr(value, name, default)


def _json_safe(value):
    """Convert app values such as dates and NumPy scalars to JSON-safe values."""
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, dict):
        return {str(key): _json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_json_safe(item) for item in value]

    # Support NumPy scalar values without requiring NumPy in this file.
    item_method = getattr(value, "item", None)
    if callable(item_method):
        try:
            return _json_safe(item_method())
        except Exception:
            pass

    model_dump = getattr(value, "model_dump", None)
    if callable(model_dump):
        try:
            return _json_safe(model_dump())
        except Exception:
            pass

    return str(value)


def _set_authenticated_user(response, auth_method="email_password"):
    user = _field(response, "user")
    session = _field(response, "session")
    user_id = _field(user, "id")
    if not user_id or session is None:
        return False

    st.session_state.supabase_user_id = str(user_id)
    st.session_state.supabase_user_email = (
        _field(user, "email") or ""
    )
    st.session_state.supabase_data_loaded = False
    st.session_state.supabase_auth_method = auth_method
    return True


def _clear_authenticated_session():
    client = st.session_state.get("supabase_client")
    if client is not None:
        try:
            client.auth.sign_out()
        except Exception:
            logger.exception("Supabase sign-out failed.")

    # Clear user-specific state so another account cannot see it in this session.
    keys_to_reset = {
        "supabase_client": None,
        "supabase_user_id": None,
        "supabase_user_email": None,
        "supabase_auth_method": None,
        "supabase_data_loaded": False,
        "inventory": [],
        "input_method": None,
        "inventory_confirmed": False,
        "detection_result": None,
        "detection_saved": False,
        "last_detection_error": None,
        "meal_plan_result": None,
        "grocery_result": None,
        "food_preferences_confirmed": False,
        "food_preferences_profile": {},
        "inventory_input_metadata": {},
        "latest_planning_session_id": None,
        "persistence_error": None,
        "weekly_meal_planner": None,
        "recipe_retrieval_result": None,
        "selected_recipe_ids": [],
        "meal_plan_candidates": None,
        "database_restore_error": None,
        "detection_service": None,
        "weekly_meal_planner": None,
    }
    for key, value in keys_to_reset.items():
        st.session_state[key] = value

    # Remove prior account's form contents and dynamic ingredient widget values.
    sensitive_widget_keys = {
        "main_navigation",
        "ingredient_text",
        "ingredient_input_choice",
        "fridge_upload_multiple",
        "food_allergy_status_input",
        "food_allergens_input",
        "other_food_allergies_input",
        "dietary_preferences_input",
        "other_foods_to_avoid_input",
        "auth_sign_in_email",
        "auth_sign_in_password",
        "auth_sign_up_email",
        "auth_sign_up_password",
        "auth_sign_up_confirm_password",
    }
    dynamic_prefixes = (
        "manual_quantity_", "manual_quantity_type_", "manual_unit_",
        "detected_quantity_", "detected_unit_", "detected_expiry_",
        "confirm_detected_", "has_expiry_",
    )
    for key in list(st.session_state.keys()):
        if key in sensitive_widget_keys or key.startswith(dynamic_prefixes):
            st.session_state.pop(key, None)


def _streamlit_google_id_token():
    """Return the Google ID token from Streamlit's authenticated OIDC session."""
    try:
        if not st.user.is_logged_in:
            return None
        tokens = st.user.tokens
        if isinstance(tokens, dict):
            return tokens.get("id")
        return getattr(tokens, "id", None)
    except Exception:
        return None


def _inspect_google_id_token(token):
    """Decode non-sensitive JWT claims for diagnostics; never log the token."""
    try:
        parts = token.split(".")
        if len(parts) != 3:
            return {"error": "Token is not a three-part JWT"}

        payload = parts[1]
        payload += "=" * (-len(payload) % 4)
        claims = json.loads(base64.urlsafe_b64decode(payload).decode("utf-8"))

        return {
            "aud": claims.get("aud"),
            "iss": claims.get("iss"),
            "exp": claims.get("exp"),
            "current_time": int(time.time()),
        }
    except Exception as error:
        return {"error": f"{type(error).__name__}: {error}"}


def render_authentication_gate():
    """Require a Supabase-authenticated user before showing private app data."""
    client = get_supabase_client()

    if create_client is None:
        st.error(
            "The Supabase Python package is missing. Add "
            "`supabase==2.34.1` to requirements.txt and install it."
        )
        st.stop()

    if client is None:
        st.error(
            "Supabase credentials were not found. Configure the project URL "
            "and publishable (or legacy anon) key in .streamlit/secrets.toml."
        )
        st.stop()

    # Streamlit completes Google's OIDC redirect and keeps the identity in
    # its signed browser cookie. Exchange the ID token for a Supabase session
    # so the existing Supabase RLS policies continue to protect database rows.
    if not st.session_state.get("supabase_user_id"):
        google_id_token = _streamlit_google_id_token()
        if google_id_token:
            claims = _inspect_google_id_token(google_id_token)
            token_expiry = claims.get("exp")
            if (isinstance(token_expiry, (int, float))
                and token_expiry <= time.time()):
                logger.warning(
                    "Google ID token expired. Clearing stale Streamlit login."
                )
                st.logout()
                st.stop()
            logger.warning(
            "Google ID token diagnostic claims: %s",
            _inspect_google_id_token(google_id_token),
            )
            try:
                response = client.auth.sign_in_with_id_token(
                    {
                        "provider": "google",
                        "token": google_id_token,
                    }
                )
                if _set_authenticated_user(response, auth_method="google"):
                    st.rerun()
                st.error(
                    "Google identity was recognized, but Supabase did not "
                    "return an authenticated session."
                )
            except Exception as error:
                logger.exception("Supabase Google ID-token sign-in failed.")
                st.error(
                    "Google sign-in could not be exchanged for a Supabase "
                    "session. Check that the Google provider is enabled in "
                    "Supabase and that the Google Client ID matches. "
                    f"Details: {error}"
                )

    if st.session_state.get("supabase_user_id"):
        return

    st.title("🍃 Lebanese Meal & Grocery Planner")
    st.subheader("Sign in to save and retrieve your kitchen data")
    st.write(
        "Create an account or sign in to keep your inventory, meal plans, "
        "and grocery history private to your account."
    )

    sign_in_tab, sign_up_tab = st.tabs(["Sign in", "Create account"])

    with sign_in_tab:
        if hasattr(st, "login"):
            if st.button(
                "Continue with Google",
                use_container_width=True,
                key="google_sign_in_button",
            ):
                try:
                    st.login("google")
                except Exception as error:
                    logger.exception("Could not start Google OIDC login.")
                    st.error(
                        "Could not start Google sign-in. Check the [auth.google] "
                        "configuration in .streamlit/secrets.toml and install "
                        f"Authlib>=1.3.2. Details: {error}"
                    )
        else:
            st.warning(
                "Google sign-in requires Streamlit 1.42 or later and "
                "Authlib 1.3.2 or later. Update the dependencies first."
            )

        st.caption("Or sign in with your email address")
        with st.form("supabase_sign_in_form"):
            email = st.text_input("Email address", key="auth_sign_in_email")
            password = st.text_input(
                "Password", type="password", key="auth_sign_in_password"
            )
            submitted = st.form_submit_button(
                "Sign in", type="primary", use_container_width=True
            )

        if submitted:
            if not email.strip() or not password:
                st.warning("Enter your email address and password.")
            else:
                try:
                    response = client.auth.sign_in_with_password(
                        {"email": email.strip(), "password": password}
                    )
                    if _set_authenticated_user(response, auth_method="email_password"):
                        st.rerun()
                    st.error(
                        "Supabase did not return an authenticated session. "
                        "Check your email confirmation settings and try again."
                    )
                except Exception as error:
                    logger.exception("Supabase sign-in failed.")
                    st.error(f"Sign-in failed: {error}")

    with sign_up_tab:
        with st.form("supabase_sign_up_form"):
            new_email = st.text_input(
                "Email address", key="auth_sign_up_email"
            )
            new_password = st.text_input(
                "Create password",
                type="password",
                key="auth_sign_up_password",
            )
            confirm_password = st.text_input(
                "Confirm password",
                type="password",
                key="auth_sign_up_confirm_password",
            )
            submitted = st.form_submit_button(
                "Create account", type="primary", use_container_width=True
            )

        if submitted:
            if not new_email.strip() or not new_password:
                st.warning("Enter an email address and password.")
            elif new_password != confirm_password:
                st.warning("The passwords do not match.")
            elif len(new_password) < 8:
                st.warning("Use a password with at least 8 characters.")
            else:
                try:
                    response = client.auth.sign_up(
                        {
                            "email": new_email.strip(),
                            "password": new_password,
                        }
                    )
                    if _set_authenticated_user(response, auth_method="email_password"):
                        st.success("Account created. You are now signed in.")
                        st.rerun()
                    st.success(
                        "Account created. Check your email for the confirmation "
                        "link, then return here and sign in."
                    )
                except Exception as error:
                    logger.exception("Supabase sign-up failed.")
                    st.error(f"Account creation failed: {error}")

    st.caption(
        "Your password is sent to Supabase Authentication; it is not stored "
        "in the application database. Google sign-in uses Streamlit OIDC "
        "and exchanges the verified Google ID token for a Supabase session."
    )
    st.stop()

def _read_product_text_from_image(uploaded_file):
    """Extract printed product-label text using RapidOCR."""
    try:
        from rapidocr import RapidOCR
    except ImportError:
        return "", "RapidOCR is not installed."

    suffix = Path(uploaded_file.name).suffix or ".jpg"

    try:
        with tempfile.NamedTemporaryFile(
            suffix=suffix, delete=False
        ) as temp:
            temp.write(uploaded_file.getvalue())
            image_path = temp.name

        try:
            result, _ = RapidOCR()(image_path)
        finally:
            Path(image_path).unlink(missing_ok=True)

        if not result:
            return "", "No readable product text found."

        extracted_text = " ".join(
            str(line[1]) for line in result if len(line) > 1
        )

        return extracted_text, "Product-label text extracted successfully."

    except Exception as error:
        logger.exception("Product-label OCR failed.")
        return "", f"Could not read product label: {error}"

def _read_expiry_date_from_image(uploaded_file):
    """Best-effort OCR for expiry dates; always require user confirmation."""
    try:
        from rapidocr import RapidOCR
    except ImportError:
        return None, "RapidOCR is not installed. Enter the date manually."

    suffix = Path(uploaded_file.name).suffix or ".jpg"
    try:
        with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as temp:
            temp.write(uploaded_file.getvalue())
            image_path = temp.name
        try:
            result, _ = RapidOCR()(image_path)
        finally:
            Path(image_path).unlink(missing_ok=True)

        if not result:
            return None, "No readable text found. Enter the date manually."

        text = " ".join(str(line[1]) for line in result if len(line) > 1)
        # Accept common numeric dates; ambiguous formats are not auto-selected.
        candidates = re.findall(r"(?<!\d)(20\d{2})[-/.](0?[1-9]|1[0-2])[-/.](0?[1-9]|[12]\d|3[01])(?!\d)", text)
        for year, month, day in candidates:
            try:
                return date(int(year), int(month), int(day)), f"OCR text: {text[:300]}"
            except ValueError:
                continue
        candidates = re.findall(r"(?<!\d)(0?[1-9]|[12]\d|3[01])[-/.](0?[1-9]|1[0-2])[-/.](20\d{2})(?!\d)", text)
        for day, month, year in candidates:
            try:
                return date(int(year), int(month), int(day)), f"OCR text: {text[:300]}"
            except ValueError:
                continue
        return None, f"No unambiguous full expiry date found. OCR text: {text[:300]}"
    except Exception as error:
        logger.exception("Expiry-date OCR failed.")
        return None, f"OCR could not read this image: {error}"


def save_latest_user_state():
    """Upsert the user's latest app state into public.user_app_data."""
    client = get_supabase_client()
    user_id = st.session_state.get("supabase_user_id")
    if client is None or not user_id:
        return False

    app_state = {
        "version": 1,
        "inventory": _json_safe(st.session_state.get("inventory", [])),
        "input_method": st.session_state.get("input_method"),
        "inventory_confirmed": bool(
            st.session_state.get("inventory_confirmed", False)
        ),
        "inventory_input": _json_safe(
            st.session_state.get("inventory_input_metadata", {})
        ),
        "food_preferences_confirmed": bool(
            st.session_state.get("food_preferences_confirmed", False)
        ),
        "food_preferences_profile": _json_safe(
            st.session_state.get("food_preferences_profile", {})
        ),
        "meal_plan_result": _json_safe(
            st.session_state.get("meal_plan_result") or {}
        ),
        "grocery_result": _json_safe(
            st.session_state.get("grocery_result") or {}
        ),
    }

    try:
        client.table("user_app_data").upsert(
            {
                "user_id": user_id,
                "app_state": app_state,
                "updated_at": datetime.now(timezone.utc).isoformat(),
            },
            on_conflict="user_id",
        ).execute()
        st.session_state.persistence_error = None
        return True
    except Exception as error:
        logger.exception("Could not save the latest user state to Supabase.")
        st.session_state.persistence_error = str(error)
        return False


def _restore_inventory_manager(saved_inventory):
    """Restore ordinary ingredients and duplicate canned-product instances."""
    service = st.session_state.get("detection_service")
    if service is None:
        st.session_state.inventory = saved_inventory or []
        return

    manager = service.inventory_manager
    manager.clear_inventory()

    for entry in saved_inventory or []:
        if not isinstance(entry, dict):
            continue
        name = (entry.get("canonical_name") or entry.get("name")
                or entry.get("ingredient") or entry.get("ingredient_name"))
        if not name:
            continue
        quantity = entry.get("quantity", entry.get("amount", 1))
        unit = entry.get("unit") or entry.get("measurement_unit") or "piece"
        expiry_value = entry.get("expiry_date")
        if expiry_value:
            try:
                expiry_value = date.fromisoformat(str(expiry_value)[:10]).isoformat()
            except (TypeError, ValueError):
                expiry_value = None

        try:
            if entry.get("item_type") == "canned_product" and hasattr(manager, "add_product_instance"):
                added = manager.add_product_instance(
                    product_name=name, quantity=quantity, unit=unit,
                    expiry_date=expiry_value,
                )
            else:
                added = manager.add_ingredient(
                    ingredient=name, quantity=quantity, unit=unit,
                    expiry_date=expiry_value,
                )
            if added and manager.ingredients:
                restored = manager.ingredients[-1]
                for key in ("item_type", "instance_id", "source_image_name", "expiry_date_source"):
                    if key in entry:
                        restored[key] = entry[key]
        except Exception:
            logger.exception("Could not restore inventory item: %s", name)

    st.session_state.inventory = manager.get_inventory_details()


def load_latest_user_state():
    """Load the latest saved app state once after authentication."""
    if st.session_state.get("supabase_data_loaded"):
        return

    client = get_supabase_client()
    user_id = st.session_state.get("supabase_user_id")
    if client is None or not user_id:
        return

    try:
        response = (
            client.table("user_app_data")
            .select("app_state")
            .eq("user_id", user_id)
            .limit(1)
            .execute()
        )
        rows = response.data or []
        if rows:
            app_state = rows[0].get("app_state") or {}
            if not isinstance(app_state, dict):
                app_state = {}

            saved_inventory = app_state.get("inventory", []) or []
            st.session_state.input_method = app_state.get("input_method")
            st.session_state.inventory_confirmed = bool(
                app_state.get("inventory_confirmed", bool(saved_inventory))
            )
            st.session_state.inventory_input_metadata = (
                app_state.get("inventory_input") or {}
            )
            st.session_state.food_preferences_confirmed = bool(
                app_state.get("food_preferences_confirmed", False)
            )
            st.session_state.food_preferences_profile = (
                app_state.get("food_preferences_profile") or {}
            )
            st.session_state.meal_plan_result = (
                app_state.get("meal_plan_result") or None
            )
            st.session_state.grocery_result = (
                app_state.get("grocery_result") or None
            )
            _restore_inventory_manager(saved_inventory)
        else:
            st.session_state.inventory = []

        st.session_state.supabase_data_loaded = True
        st.session_state.database_restore_error = None
    except Exception as error:
        logger.exception("Could not load saved user state from Supabase.")
        st.session_state.database_restore_error = str(error)
        st.session_state.supabase_data_loaded = True


def save_planning_session(meal_plan_result):
    """Insert one immutable history row for each generated meal plan."""
    client = get_supabase_client()
    user_id = st.session_state.get("supabase_user_id")
    if client is None or not user_id:
        st.session_state.persistence_error = "No authenticated Supabase user."
        return False

    input_metadata = st.session_state.get("inventory_input_metadata") or {}
    if not isinstance(input_metadata, dict):
        input_metadata = {"details": input_metadata}
    input_metadata = dict(input_metadata)
    input_metadata["method"] = (
        st.session_state.get("input_method") or input_metadata.get("method")
    )
    input_metadata["food_preferences"] = _json_safe(
        st.session_state.get("food_preferences_profile", {})
    )

    try:
        response = client.table("planning_sessions").insert(
            {
                "user_id": user_id,
                "inventory_input": _json_safe(input_metadata),
                "inventory_items": _json_safe(
                    st.session_state.get("inventory", [])
                ),
                "meal_plan": _json_safe(meal_plan_result or {}),
                "grocery_list": _json_safe(
                    st.session_state.get("grocery_result") or {}
                ),
            }
        ).execute()

        inserted = response.data or []
        if inserted:
            st.session_state.latest_planning_session_id = inserted[0].get("id")

        if not save_latest_user_state():
            return False
        st.session_state.persistence_error = None
        return True
    except Exception as error:
        logger.exception("Could not save planning history to Supabase.")
        st.session_state.persistence_error = str(error)
        return False


def fetch_planning_history(limit=25):
    """Return recent planning sessions belonging to the current user."""
    client = get_supabase_client()
    user_id = st.session_state.get("supabase_user_id")
    if client is None or not user_id:
        return []

    response = (
        client.table("planning_sessions")
        .select(
            "id, inventory_input, inventory_items, meal_plan, "
            "grocery_list, created_at"
        )
        .eq("user_id", user_id)
        .order("created_at", desc=True)
        .limit(limit)
        .execute()
    )
    return response.data or []


def restore_planning_session(record):
    """Restore one saved planning session into the active Streamlit workspace."""
    input_metadata = record.get("inventory_input") or {}
    if not isinstance(input_metadata, dict):
        input_metadata = {}

def restore_plan_and_navigate(record):
    restore_planning_session(record)
    st.session_state.main_navigation = "Meal Planner"

    saved_inventory = record.get("inventory_items") or []
    st.session_state.inventory_input_metadata = input_metadata
    st.session_state.input_method = input_metadata.get("method")
    st.session_state.inventory_confirmed = bool(saved_inventory)
    st.session_state.food_preferences_profile = (
        input_metadata.get("food_preferences") or {}
    )
    st.session_state.food_preferences_confirmed = bool(
        st.session_state.food_preferences_profile
    )
    st.session_state.meal_plan_result = record.get("meal_plan") or None
    st.session_state.grocery_result = record.get("grocery_list") or None
    st.session_state.detection_result = None
    st.session_state.detection_saved = (
        st.session_state.input_method == "photo"
    )
    _restore_inventory_manager(saved_inventory)
    save_latest_user_state()


# Authentication is required because both database tables use user-scoped RLS.
render_authentication_gate()


def sync_inventory_from_manager():
    """Synchronize the UI inventory with InventoryManager."""

    service = st.session_state.detection_service

    if service is not None:
        st.session_state.inventory = (
            service.inventory_manager.get_inventory_details()
        )


def render_zoomable_image(image, caption):
    """Render an annotated PIL image with built-in zoom and pan controls."""

    image_buffer = BytesIO()
    image.convert("RGB").save(image_buffer, format="PNG")
    encoded_image = base64.b64encode(
        image_buffer.getvalue()
    ).decode("ascii")
    safe_caption = escape(str(caption))

    component_html = f"""    <!DOCTYPE html>
    <html>
      <head>
        <meta charset="utf-8">
        <meta name="viewport" content="width=device-width, initial-scale=1">
        <style>
          * {{ box-sizing: border-box; }}
          body {{ margin: 0; font-family: Arial, sans-serif; color: #29352d; }}
          .zoom-shell {{ width: 100%; }}
          .toolbar {{
            display: flex; align-items: center; justify-content: center;
            gap: 8px; padding: 7px 8px; background: #eef1e8;
            border: 1px solid #dfe6d8; border-bottom: 0;
            border-radius: 12px 12px 0 0;
          }}
          .toolbar button {{
            min-width: 38px; padding: 6px 10px; border: 1px solid #cbd6c8;
            border-radius: 8px; background: #fffefa; color: #344b39;
            font-size: 15px; font-weight: 700; cursor: pointer;
          }}
          .toolbar button:hover {{ background: #e2eadf; }}
          #zoom-level {{ min-width: 52px; text-align: center; font-size: 12px; }}
          .viewer {{
            height: 430px; width: 100%; overflow: hidden; position: relative;
            display: flex; align-items: center; justify-content: center;
            background: #202620; border: 1px solid #dfe6d8;
            border-radius: 0 0 12px 12px; touch-action: none;
          }}
          #annotated-photo {{
            display: block; max-width: 100%; max-height: 100%;
            width: auto; height: auto; object-fit: contain;
            transform-origin: center center; user-select: none;
            -webkit-user-drag: none; pointer-events: none;
          }}
          .hint {{ margin: 5px 2px 0; color: #788078; font-size: 11px; text-align: center; }}
        </style>
      </head>
      <body>
        <div class="zoom-shell">
          <div class="toolbar">
            <button type="button" id="zoom-out" aria-label="Zoom out">−</button>
            <span id="zoom-level">100%</span>
            <button type="button" id="zoom-in" aria-label="Zoom in">+</button>
            <button type="button" id="zoom-reset">Reset</button>
          </div>
          <div class="viewer" id="image-viewer">
            <img id="annotated-photo" src="data:image/png;base64,{encoded_image}"
                 alt="{safe_caption}">
          </div>
          <p class="hint">Use + / − or your mouse wheel to zoom. Drag the image to inspect details.</p>
        </div>
        <script>
          (() => {{
            const viewer = document.getElementById("image-viewer");
            const photo = document.getElementById("annotated-photo");
            const level = document.getElementById("zoom-level");
            let scale = 1;
            let offsetX = 0;
            let offsetY = 0;
            let dragging = false;
            let lastX = 0;
            let lastY = 0;

            function updateView() {{
              photo.style.transform = `translate(${{offsetX}}px, ${{offsetY}}px) scale(${{scale}})`;
              level.textContent = `${{Math.round(scale * 100)}}%`;
              viewer.style.cursor = scale > 1 ? (dragging ? "grabbing" : "grab") : "default";
            }}

            function changeZoom(amount) {{
              const nextScale = Math.max(1, Math.min(5, scale + amount));
              if (nextScale === 1) {{
                offsetX = 0;
                offsetY = 0;
              }}
              scale = nextScale;
              updateView();
            }}

            document.getElementById("zoom-in").addEventListener("click", () => changeZoom(0.25));
            document.getElementById("zoom-out").addEventListener("click", () => changeZoom(-0.25));
            document.getElementById("zoom-reset").addEventListener("click", () => {{
              scale = 1; offsetX = 0; offsetY = 0; updateView();
            }});

            viewer.addEventListener("wheel", (event) => {{
              event.preventDefault();
              changeZoom(event.deltaY < 0 ? 0.2 : -0.2);
            }}, {{ passive: false }});

            viewer.addEventListener("pointerdown", (event) => {{
              if (scale <= 1) return;
              dragging = true;
              lastX = event.clientX;
              lastY = event.clientY;
              viewer.setPointerCapture(event.pointerId);
              updateView();
            }});

            viewer.addEventListener("pointermove", (event) => {{
              if (!dragging) return;
              offsetX += event.clientX - lastX;
              offsetY += event.clientY - lastY;
              lastX = event.clientX;
              lastY = event.clientY;
              updateView();
            }});

            function stopDragging() {{ dragging = false; updateView(); }}
            viewer.addEventListener("pointerup", stopDragging);
            viewer.addEventListener("pointercancel", stopDragging);
            photo.addEventListener("load", updateView);
            updateView();
          }})();
        </script>
      </body>
    </html>
    """

    st.components.v1.html(
        component_html,
        height=515,
        scrolling=False,
    )


def initialize_services():
    """Initialize inventory, recipe retrieval, and meal planning."""

    if st.session_state.detection_service is None:
        st.session_state.detection_service = DetectionInventoryService()

    if st.session_state.recipe_retriever is None:
        retriever = RecipeRetriever()
        index_manager = RecipeIndexManager()

        load_info = index_manager.load(retriever)

        invalid_documents = [
            doc
            for doc in retriever.documents
            if not isinstance(
                doc.get("metadata", {}).get("recipe"),
                dict,
            )
        ]

        if invalid_documents:
            raise ValueError(
                "The saved recipe index does not contain the original "
                "recipe dictionaries in metadata['recipe']. "
                "Rebuild and save the recipe index using the current "
                "RecipeDocumentBuilder."
            )

        st.session_state.recipe_retriever = retriever
        st.session_state.index_load_info = load_info

    if st.session_state.weekly_meal_planner is None:
        st.session_state.weekly_meal_planner = WeeklyMealPlanner(
            recipe_retriever=st.session_state.recipe_retriever,
            inventory_manager=(
                st.session_state.detection_service.inventory_manager
            ),
        )


try:
    initialize_services()

except Exception as exc:
    logger.exception(
        "Failed to initialize recipe-planning services."
    )

    st.session_state.service_error = (
        f"{type(exc).__name__}: {exc}"
    )


# Restore the signed-in user's latest inventory and results after the
# InventoryManager has been initialized.
load_latest_user_state()


# ============================================================
# MANUAL INGREDIENT QUANTITY OPTIONS
# ============================================================

MANUAL_QUANTITY_UNIT_OPTIONS = {
    "Weight": ["kg", "g", "mg"],
    "Volume": ["L", "ml"],
    "Pieces": ["piece"],
    "Kitchen measures": ["cup", "tbsp", "tsp"],
}


# ============================================================
# INVENTORY MANAGEMENT
# ============================================================

def reset_inventory():
    """Clear inventory and generated results."""

    service = st.session_state.detection_service

    if service is not None:
        service.inventory_manager.clear_inventory()

    st.session_state.inventory = []
    st.session_state.input_method = None
    st.session_state.inventory_confirmed = False
    st.session_state.detection_result = None
    st.session_state.detection_saved = False
    st.session_state.last_detection_error = None
    st.session_state.meal_plan_result = None
    st.session_state.grocery_result = None

    st.session_state.detection_session_id += 1
    st.session_state.inventory_input_metadata = {}
    save_latest_user_state()


# ============================================================
# GROCERY LIST RENDERING
# ============================================================

def render_grocery_value(value):
    """Render grocery results returned as dictionaries or lists."""

    if isinstance(value, dict):

        for key, item in value.items():
            st.markdown(
                f"**{str(key).replace('_', ' ').title()}**"
            )
            render_grocery_value(item)

    elif isinstance(value, list):

        if not value:
            st.caption("None")

        for item in value:

            if isinstance(item, dict):

                name = (
                    item.get("canonical_name")
                    or item.get("ingredient")
                    or item.get("name")
                    or item.get("ingredient_name")
                )

                if name:

                    quantity = item.get(
                        "missing_quantity",
                        item.get("quantity"),
                    )

                    unit = item.get("unit", "")

                    suffix = (
                        f" — {quantity} {unit}".strip()
                        if quantity is not None
                        else ""
                    )

                    st.write(f"- {name}{suffix}")

                    other_fields = {
                        key: val
                        for key, val in item.items()
                        if key not in {
                            "canonical_name",
                            "ingredient",
                            "name",
                            "ingredient_name",
                            "missing_quantity",
                            "quantity",
                            "unit",
                        }
                    }

                    if other_fields:
                        with st.expander(f"Details: {name}"):
                            st.json(other_fields)

                else:
                    st.json(item)

            else:
                st.write(f"- {item}")

    else:
        st.write(value)


# ============================================================
# PER-RECIPE MISSING INGREDIENT CALCULATION
# ============================================================

_RECIPE_UNIT_ALIASES = {
    "kg": "kg", "kgs": "kg", "kilogram": "kg", "kilograms": "kg",
    "kilogramme": "kg", "kilogrammes": "kg",
    "g": "g", "gram": "g", "grams": "g", "gramme": "g", "grammes": "g",
    "mg": "mg", "milligram": "mg", "milligrams": "mg",
    "ml": "ml", "milliliter": "ml", "milliliters": "ml",
    "millilitre": "ml", "millilitres": "ml",
    "l": "L", "liter": "L", "liters": "L", "litre": "L", "litres": "L",
    "tsp": "tsp", "teaspoon": "tsp", "teaspoons": "tsp",
    "tbsp": "tbsp", "tablespoon": "tbsp", "tablespoons": "tbsp",
    "cup": "cup", "cups": "cup",
    "piece": "piece", "pieces": "piece", "pc": "piece", "pcs": "piece",
    "clove": "clove", "cloves": "clove",
    "bunch": "bunch", "bunches": "bunch",
    "can": "can", "cans": "can", "pack": "pack", "packs": "pack",
    "pinch": "pinch", "pinches": "pinch",
    "slice": "slice", "slices": "slice",
    "sprig": "sprig", "sprigs": "sprig",
}

_RECIPE_QUANTITY_TEXT_RE = re.compile(
    r"^\s*(?P<quantity>\d+(?:[.,]\d+)?\s+\d+\s*/\s*\d+|"
    r"\d+\s*/\s*\d+|\d+(?:[.,]\d+)?|[½¼¾⅓⅔⅛⅜⅝⅞])"
    r"\s*(?P<unit>kilograms?|kilogrammes?|kgs?|grams?|grammes?|g|mgs?|"
    r"milligrams?|milliliters?|millilitres?|ml|liters?|litres?|l|"
    r"tablespoons?|tbsps?|teaspoons?|tsps?|cups?|pieces?|pcs?|pc|"
    r"cloves?|bunches?|cans?|packs?|pinches?|slices?|sprigs?)?"
    r"\s*(?:of\s+|de\s+|من\s+)?(?P<name>.+?)\s*$",
    flags=re.IGNORECASE,
)


def _parse_positive_quantity(value):
    """Parse simple decimal, mixed-fraction and fraction quantities."""
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        number = float(value)
        return number if number >= 0 else None

    raw = str(value).strip().replace(",", ".")
    fraction_chars = {
        "½": "1/2", "¼": "1/4", "¾": "3/4", "⅓": "1/3",
        "⅔": "2/3", "⅛": "1/8", "⅜": "3/8", "⅝": "5/8",
        "⅞": "7/8",
    }
    if raw in fraction_chars:
        raw = fraction_chars[raw]

    try:
        if re.fullmatch(r"\d+\s+\d+\s*/\s*\d+", raw):
            whole, fraction = raw.split(None, 1)
            numerator, denominator = fraction.split("/", 1)
            denominator_value = float(denominator.strip())
            if denominator_value == 0:
                return None
            number = float(whole) + float(numerator.strip()) / denominator_value
        elif re.fullmatch(r"\d+\s*/\s*\d+", raw):
            numerator, denominator = raw.split("/", 1)
            denominator_value = float(denominator.strip())
            if denominator_value == 0:
                return None
            number = float(numerator.strip()) / denominator_value
        else:
            number = float(raw)
    except (TypeError, ValueError, ZeroDivisionError):
        return None

    return number if number >= 0 else None


def _normalize_recipe_unit(unit):
    if unit is None:
        return ""
    raw = re.sub(r"\s+", " ", str(unit).strip().casefold()).rstrip(".")
    return _RECIPE_UNIT_ALIASES.get(raw, raw)


def _quantity_to_base(quantity, unit):
    """Return a comparable dimension and base quantity, or None if unknown."""
    unit = _normalize_recipe_unit(unit)
    if not unit:
        return None

    weight_factors = {"mg": 0.001, "g": 1.0, "kg": 1000.0}
    volume_factors = {"ml": 1.0, "L": 1000.0}

    if unit in weight_factors:
        return "weight", float(quantity) * weight_factors[unit]
    if unit in volume_factors:
        return "volume", float(quantity) * volume_factors[unit]

    # Kitchen units are compared only with the same unit. For example, a cup
    # is not converted to grams because that depends on the ingredient.
    return f"unit:{unit}", float(quantity)


def _format_quantity(value):
    return f"{value:.3f}".rstrip("0").rstrip(".") if value else "0"


def _normalize_ingredient_match_key(name, normalizer=None):
    """Make common singular/plural and canonical-name matches more reliable."""
    if name is None:
        return ""
    raw = str(name).strip().casefold()
    if not raw:
        return ""

    if normalizer is not None:
        try:
            normalized = normalizer.normalize(str(name))
            if isinstance(normalized, str) and normalized.strip():
                raw = normalized.strip().casefold()
            elif isinstance(normalized, dict):
                normalized_name = (
                    normalized.get("canonical_name")
                    or normalized.get("normalized_name")
                    or normalized.get("name")
                )
                if normalized_name:
                    raw = str(normalized_name).strip().casefold()
        except Exception:
            pass

    raw = re.sub(r"\b(to taste|as needed|optional)\b", "", raw)
    raw = re.sub(r"\s+", " ", raw).strip(" \t,;:.-")

    simple_meat_names = {"beef", "lamb", "chicken", "turkey", "pork", "goat"}
    if raw.endswith(" meat") and raw[:-5].strip() in simple_meat_names:
        raw = raw[:-5].strip()

    # Basic English plural handling (tomatoes -> tomato, lentils -> lentil).
    words = raw.split()
    if words:
        last = words[-1]
        non_plural_words = {
            "couscous", "hummus", "asparagus", "molasses",
            "watercress", "grass", "glass",
        }
        if last not in non_plural_words:
            if len(last) > 4 and last.endswith("ies"):
                words[-1] = last[:-3] + "y"
            elif len(last) > 4 and last.endswith("oes"):
                words[-1] = last[:-2]
            elif len(last) > 3 and last.endswith("s") and not last.endswith("ss"):
                words[-1] = last[:-1]
        raw = " ".join(words)

    return raw


def _extract_recipe_ingredient_fields(item):
    """Return ingredient name, amount and unit from recipe KB records."""
    if isinstance(item, dict):
        name = (
            item.get("canonical_name")
            or item.get("ingredient")
            or item.get("name")
            or item.get("ingredient_name")
            or item.get("display_name")
        )
        quantity = (
            item.get("quantity")
            if item.get("quantity") is not None
            else item.get("amount")
        )
        unit = item.get("unit") or item.get("measurement_unit") or ""

        if isinstance(quantity, dict):
            unit = unit or quantity.get("unit") or quantity.get("measurement_unit") or ""
            quantity = quantity.get("value", quantity.get("amount", quantity.get("quantity")))

        if isinstance(quantity, str):
            quantity_match = _RECIPE_QUANTITY_TEXT_RE.match(
                quantity.strip() + " ingredient"
            )
            if quantity_match:
                parsed_amount = _parse_positive_quantity(
                    quantity_match.group("quantity")
                )
                parsed_unit = _normalize_recipe_unit(
                    quantity_match.group("unit")
                )
                if parsed_amount is not None:
                    quantity = parsed_amount
                    unit = unit or parsed_unit

        return str(name).strip() if name else "", _parse_positive_quantity(quantity), _normalize_recipe_unit(unit)

    if isinstance(item, str):
        raw = item.strip()
        match = _RECIPE_QUANTITY_TEXT_RE.match(raw)
        if match:
            quantity = _parse_positive_quantity(match.group("quantity"))
            unit = _normalize_recipe_unit(match.group("unit"))
            name = match.group("name").strip(" ,;،")
            return name, quantity, unit
        return raw, None, ""

    return "", None, ""


def _iter_recipe_ingredient_items(ingredients):
    if isinstance(ingredients, list):
        return ingredients
    if isinstance(ingredients, tuple):
        return list(ingredients)
    if isinstance(ingredients, str):
        return [ingredients]
    if isinstance(ingredients, dict):
        # A single ingredient record has recognizable name fields.
        if any(key in ingredients for key in ("canonical_name", "ingredient", "name", "ingredient_name")):
            return [ingredients]
        # Some recipe sources store a mapping of ingredient name to amount.
        mapped = []
        for name, value in ingredients.items():
            if isinstance(value, dict):
                record = dict(value)
                record.setdefault("name", name)
            else:
                record = {"name": name, "quantity": value}
            mapped.append(record)
        return mapped
    return []


def _build_remaining_inventory_stock(inventory, normalizer=None):
    """Prepare mutable stock quantities, stored in comparable base units."""
    stock = {}
    for entry in inventory or []:
        if not isinstance(entry, dict):
            continue
        name = (
            entry.get("canonical_name")
            or entry.get("name")
            or entry.get("ingredient")
            or entry.get("ingredient_name")
        )
        key = _normalize_ingredient_match_key(name, normalizer)
        if not key:
            continue

        quantity = entry.get("quantity", entry.get("amount"))
        unit = entry.get("unit") or entry.get("measurement_unit") or ""
        if isinstance(quantity, dict):
            unit = unit or quantity.get("unit") or ""
            quantity = quantity.get("value", quantity.get("amount"))
        if isinstance(quantity, str):
            parsed = _RECIPE_QUANTITY_TEXT_RE.match(
                quantity.strip() + " ingredient"
            )
            if parsed:
                quantity = parsed.group("quantity")
                unit = unit or parsed.group("unit") or ""

        amount = _parse_positive_quantity(quantity)
        normalized_unit = _normalize_recipe_unit(unit)
        base = _quantity_to_base(amount, normalized_unit) if amount is not None else None

        stock.setdefault(key, []).append({
            "dimension": base[0] if base else None,
            "amount": base[1] if base else 0.0,
            "unit": normalized_unit,
            "quantity_known": amount is not None,
        })

    return stock


def calculate_recipe_missing_ingredients(recipe, remaining_stock, normalizer=None):
    """Consume available stock and return the missing amounts for one recipe.

    `remaining_stock` is intentionally shared across the weekly plan so stock
    used by an earlier meal is not counted a second time for a later meal.
    """
    if not isinstance(recipe, dict):
        return [], []

    ingredients = (
        recipe.get("ingredients_detailed")
        or recipe.get("ingredients")
        or recipe.get("recipe_ingredients")
        or []
    )

    if not ingredients:
        return [], [{
            "name": "Recipe ingredients",
            "message": "This recipe does not contain an ingredient list in the recipe database.",
        }]

    missing = []
    review = []
    seen = set()

    for item in _iter_recipe_ingredient_items(ingredients):
        name, required_quantity, unit = _extract_recipe_ingredient_fields(item)
        key = _normalize_ingredient_match_key(name, normalizer)
        if not name or not key:
            continue

        dedupe_key = (key, required_quantity, unit)
        if dedupe_key in seen:
            continue
        seen.add(dedupe_key)

        ingredient_stock = remaining_stock.get(key, [])

        if required_quantity is None or not unit:
            review.append({
                "name": name,
                "message": "The recipe does not specify a complete quantity and unit.",
            })
            continue

        required_base = _quantity_to_base(required_quantity, unit)
        if required_base is None:
            review.append({
                "name": name,
                "message": f"The recipe unit '{unit}' cannot be compared automatically.",
            })
            continue

        dimension, required_amount = required_base
        compatible_stock = [
            record for record in ingredient_stock
            if record.get("dimension") == dimension and record.get("quantity_known")
        ]
        incompatible_stock = [
            record for record in ingredient_stock
            if record.get("quantity_known") and record.get("dimension") != dimension
        ]
        unknown_stock = [
            record for record in ingredient_stock
            if not record.get("quantity_known")
        ]

        if not compatible_stock and (incompatible_stock or unknown_stock):
            review.append({
                "name": name,
                "message": "Inventory exists, but its quantity or measurement unit cannot be compared with this recipe.",
            })
            continue

        available_amount = sum(record["amount"] for record in compatible_stock)
        used_amount = min(required_amount, available_amount)
        shortage = max(0.0, required_amount - used_amount)

        # Deduct this recipe's use from the shared pantry stock.
        amount_to_deduct = used_amount
        for record in compatible_stock:
            if amount_to_deduct <= 0:
                break
            deduction = min(record["amount"], amount_to_deduct)
            record["amount"] -= deduction
            amount_to_deduct -= deduction

        if shortage > 1e-9:
            factor = required_amount / required_quantity if required_quantity else 1.0
            missing.append({
                "name": name,
                "quantity": _format_quantity(shortage / factor),
                "unit": unit,
            })

    return missing, review


# ============================================================
# PDF GENERATION HELPERS
# ============================================================

def pdf_safe_text(value):
    """Convert values into safe printable PDF text."""

    if value is None:
        return ""

    if isinstance(value, (dict, list)):
        return escape(str(value))

    return escape(str(value)).replace("\n", "<br/>")


def add_pdf_value(story, value, styles):
    """Render nested ingredient, instruction, or grocery data."""

    if isinstance(value, dict):

        for key, item in value.items():

            title = str(key).replace("_", " ").title()

            story.append(
                Paragraph(
                    pdf_safe_text(title),
                    styles["Heading3"],
                )
            )

            add_pdf_value(story, item, styles)

    elif isinstance(value, list):

        if not value:
            story.append(
                Paragraph("None", styles["Normal"])
            )
            return

        for item in value:

            if isinstance(item, dict):

                name = (
                    item.get("canonical_name")
                    or item.get("ingredient")
                    or item.get("name")
                    or item.get("ingredient_name")
                )

                if name:

                    quantity = item.get(
                        "missing_quantity",
                        item.get("quantity"),
                    )

                    unit = item.get("unit", "")

                    suffix = (
                        f" — {quantity} {unit}".strip()
                        if quantity is not None
                        else ""
                    )

                    story.append(
                        Paragraph(
                            f"• {pdf_safe_text(name)}"
                            f"{pdf_safe_text(suffix)}",
                            styles["Normal"],
                        )
                    )

                else:

                    for key, val in item.items():
                        story.append(
                            Paragraph(
                                f"<b>{pdf_safe_text(key)}:</b> "
                                f"{pdf_safe_text(val)}",
                                styles["Normal"],
                            )
                        )

                story.append(Spacer(1, 4))

            else:

                story.append(
                    Paragraph(
                        f"• {pdf_safe_text(item)}",
                        styles["Normal"],
                    )
                )

    else:

        story.append(
            Paragraph(
                pdf_safe_text(value),
                styles["Normal"],
            )
        )


def build_meal_plan_pdf(result, grocery_result=None):
    """Generate a downloadable PDF containing the weekly meal plan."""

    buffer = BytesIO()

    document = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        rightMargin=1.8 * cm,
        leftMargin=1.8 * cm,
        topMargin=1.8 * cm,
        bottomMargin=1.8 * cm,
        title="Lebanese Weekly Meal Plan",
        author="Lebanese Meal & Grocery Planner",
    )

    styles = getSampleStyleSheet()

    styles.add(
        ParagraphStyle(
            name="MainTitle",
            parent=styles["Title"],
            fontSize=21,
            leading=26,
            alignment=TA_CENTER,
            textColor=colors.HexColor("#245B45"),
            spaceAfter=12,
        )
    )

    styles.add(
        ParagraphStyle(
            name="DayHeading",
            parent=styles["Heading2"],
            fontSize=15,
            textColor=colors.HexColor("#245B45"),
            spaceBefore=12,
            spaceAfter=8,
        )
    )

    styles.add(
        ParagraphStyle(
            name="RecipeHeading",
            parent=styles["Heading3"],
            fontSize=12,
            textColor=colors.HexColor("#333333"),
            spaceBefore=8,
            spaceAfter=4,
        )
    )

    story = []

    # TITLE

    story.append(
        Paragraph(
            "Lebanese Weekly Meal Plan",
            styles["MainTitle"],
        )
    )

    story.append(
        Paragraph(
            "Your personalized meal plan and grocery list",
            styles["Normal"],
        )
    )

    story.append(Spacer(1, 12))

    # SUMMARY

    summary = result.get("summary", {})

    story.append(
        Paragraph(
            "Meal Plan Summary",
            styles["Heading2"],
        )
    )

    summary_items = [
        ("Planned meals", summary.get("planned_meals", 0)),
        (
            "Expiring ingredients",
            summary.get("expiring_ingredients", 0),
        ),
        (
            "Missing grocery items",
            summary.get("shopping_items", 0),
        ),
    ]

    for label, value in summary_items:
        story.append(
            Paragraph(
                f"<b>{label}:</b> {pdf_safe_text(value)}",
                styles["Normal"],
            )
        )

    story.append(Spacer(1, 12))

    story.append(
        HRFlowable(
            width="100%",
            color=colors.grey,
        )
    )

    # WEEKLY MEAL PLAN

    story.append(
        Paragraph(
            "Your Weekly Meals",
            styles["Heading1"],
        )
    )

    for day_plan in result.get("weekly_plan", []):

        day_number = day_plan.get("day", "?")

        story.append(
            Paragraph(
                f"Day {pdf_safe_text(day_number)}",
                styles["DayHeading"],
            )
        )

        meals = day_plan.get("meals", [])

        if not meals:
            story.append(
                Paragraph(
                    "No recipe available for this day.",
                    styles["Normal"],
                )
            )
            continue

        for meal in meals:

            recipe_name = meal.get(
                "recipe_name",
                "Unnamed recipe",
            )

            story.append(
                Paragraph(
                    pdf_safe_text(recipe_name),
                    styles["RecipeHeading"],
                )
            )

            coverage = meal.get("ingredient_coverage", 0)

            if isinstance(coverage, (int, float)):
                story.append(
                    Paragraph(
                        f"Ingredient coverage: {coverage:.0%}",
                        styles["Normal"],
                    )
                )

            recipe = meal.get("recipe", {})

            if isinstance(recipe, dict):

                description = (
                    recipe.get("description")
                    or recipe.get("description_en")
                )

                if description:
                    story.append(Spacer(1, 4))

                    story.append(
                        Paragraph(
                            pdf_safe_text(description),
                            styles["Normal"],
                        )
                    )

                ingredients = recipe.get(
                    "ingredients",
                    recipe.get("ingredients_detailed", []),
                )

                if ingredients:
                    story.append(
                        Paragraph(
                            "Ingredients",
                            styles["Heading4"],
                        )
                    )

                    add_pdf_value(
                        story,
                        ingredients,
                        styles,
                    )

                instructions = (
                    recipe.get("instructions")
                    or recipe.get("preparation")
                    or recipe.get("steps")
                )

                if instructions:
                    story.append(
                        Paragraph(
                            "Preparation",
                            styles["Heading4"],
                        )
                    )

                    add_pdf_value(
                        story,
                        instructions,
                        styles,
                    )

            story.append(Spacer(1, 10))

        story.append(
            HRFlowable(
                width="100%",
                color=colors.lightgrey,
            )
        )

    # GROCERY LIST

    story.append(PageBreak())

    story.append(
        Paragraph(
            "Grocery Shopping List",
            styles["Heading1"],
        )
    )

    if grocery_result:

        grocery_summary = grocery_result.get("summary", {})

        story.append(
            Paragraph(
                f"Shopping items: "
                f"{pdf_safe_text(grocery_summary.get('shopping_items', 0))}",
                styles["Normal"],
            )
        )

        story.append(
            Paragraph(
                f"Items to review: "
                f"{pdf_safe_text(grocery_summary.get('items_to_review', 0))}",
                styles["Normal"],
            )
        )

        story.append(Spacer(1, 10))

        grocery_items = {
            key: value
            for key, value in grocery_result.items()
            if key != "summary"
        }

        if grocery_items:
            add_pdf_value(
                story,
                grocery_items,
                styles,
            )
        else:
            story.append(
                Paragraph(
                    "No missing ingredients.",
                    styles["Normal"],
                )
            )

    else:
        story.append(
            Paragraph(
                "No grocery list was generated.",
                styles["Normal"],
            )
        )

    document.build(story)

    buffer.seek(0)

    return buffer.getvalue()


# ============================================================
# MEAL PLAN GENERATION
# ============================================================

def retrieve_meal_plan_candidates(
    days=7,
    meals_per_day=1,
    expiry_window_days=3,
):
    """Retrieve eligible recipes for user selection."""

    if st.session_state.service_error:
        raise RuntimeError(st.session_state.service_error)

    if st.session_state.weekly_meal_planner is None:
        raise RuntimeError(
            "The weekly meal planner is not initialized."
        )

    preferences = st.session_state.food_preferences_profile or {}

    sync_inventory_from_manager()

    if not st.session_state.inventory:
        raise ValueError(
            "Your inventory is empty. Add ingredients first."
        )

    result = st.session_state.weekly_meal_planner.retrieve_candidates(
        days=days,
        meals_per_day=meals_per_day,
        expiry_window_days=expiry_window_days,
        top_k=50,
        food_preferences=preferences,
    )
    # Reset checkbox values from any previous recipe search.
    for key in list(st.session_state.keys()):
        if key.startswith("recipe_select_"):
            del st.session_state[key]
            
    st.session_state.recipe_retrieval_result = result
    st.session_state.meal_plan_candidates = result.get(
        "eligible_candidates", []
    )

    # Preselect the highest-ranked recipes to preserve the
    # existing automatic-planning behavior.
    slots = days * meals_per_day

    st.session_state.selected_recipe_ids = [
        candidate["recipe_id"]
        for candidate in st.session_state.meal_plan_candidates[:slots]
    ]

    # Clear any previous unfinalized plan.
    st.session_state.meal_plan_result = None
    st.session_state.grocery_result = None

    return result

def finalize_meal_plan():
    """Finalize the user's selected recipes and generate groceries."""

    retrieval_result = st.session_state.recipe_retrieval_result
    selected_recipe_ids = st.session_state.selected_recipe_ids

    if not retrieval_result:
        raise ValueError(
            "Please find recipes before finalizing your meal plan."
        )

    if not selected_recipe_ids:
        raise ValueError(
            "Please select at least one recipe."
        )

    result = st.session_state.weekly_meal_planner.finalize_plan(
        retrieval_result=retrieval_result,
        selected_recipe_ids=selected_recipe_ids,
    )

    st.session_state.meal_plan_result = result
    st.session_state.grocery_result = result.get("grocery")

    # Save history only after the user finalizes the plan.
    save_planning_session(result)

    return result
# ============================================================
# CUSTOM CSS AND APPLICATION HEADER
# ============================================================

st.markdown(
    """
    <style>
      :root {
        --sage: #718a70;
        --sage-dark: #3f6049;
        --olive: #59634a;
        --cream: #f7f6ef;
        --surface: #fffefa;
        --ink: #29352d;
        --muted: #788078;
        --line: #e5e8de;
      }
      .stApp { background: var(--cream); color: var(--ink); }
      [data-testid="stHeader"] { background: rgba(247,246,239,.88); }
      [data-testid="stSidebar"] {
        background: #eef1e8;
        border-right: 1px solid var(--line);
      }
      [data-testid="stSidebar"] [data-testid="stMarkdownContainer"] p {
        color: #526052;
      }
      .block-container { padding-top: 2rem; padding-bottom: 3rem; max-width: 1440px; }
      h1, h2, h3 { color: var(--ink); letter-spacing: -.025em; }
      h1 { font-weight: 750; }
      h2, h3 { font-weight: 680; }
      .app-eyebrow {
        color: var(--sage-dark); text-transform: uppercase; letter-spacing: .13em;
        font-size: .73rem; font-weight: 800; margin-bottom: .35rem;
      }
      .app-title { font-size: clamp(2rem, 3vw, 2.8rem); line-height: 1.12;
        font-weight: 800; color: #344b39; margin: 0; }
      .app-subtitle { color: var(--muted); font-size: 1rem; margin-top: .65rem; }
      .hero-panel {
        background: linear-gradient(125deg, #e9eee2 0%, #f8f5e9 100%);
        border: 1px solid #dfe6d8; border-radius: 22px; padding: 1.7rem 1.8rem;
        margin: .7rem 0 1.4rem 0;
      }
      .hero-kicker { color: #5a765d; font-size: .78rem; font-weight: 800;
        text-transform: uppercase; letter-spacing: .12em; }
      .hero-heading { color: #304936; font-size: clamp(1.65rem, 2.7vw, 2.35rem);
        font-weight: 800; line-height: 1.12; margin: .45rem 0 .6rem; }
      .hero-copy { color: #657366; font-size: 1rem; max-width: 720px; }
      .feature-card {
        background: var(--surface); border: 1px solid var(--line);
        border-radius: 18px; padding: 1.15rem 1.2rem; min-height: 150px;
        box-shadow: 0 3px 14px rgba(43,61,43,.035);
      }
      .feature-icon { font-size: 1.55rem; margin-bottom: .45rem; }
      .feature-title { color: #3e5943; font-size: 1.05rem; font-weight: 750; margin-bottom: .3rem; }
      .feature-copy { color: var(--muted); font-size: .9rem; line-height: 1.5; }
      .section-label { color: #657a62; text-transform: uppercase; font-size: .75rem;
        font-weight: 800; letter-spacing: .12em; margin-bottom: .35rem; }
      div.stButton > button, div.stDownloadButton > button {
        border-radius: 11px; min-height: 2.75rem; font-weight: 700;
        border: 1px solid #dce3d7; transition: all .15s ease;
      }
      div.stButton > button[kind="primary"], div.stDownloadButton > button[kind="primary"] {
        background: #526f55; border-color: #526f55; color: white;
      }
      div.stButton > button:hover, div.stDownloadButton > button:hover {
        border-color: #789276; color: #344b39;
      }
      [data-testid="stMetric"] {
        background: var(--surface); border: 1px solid var(--line);
        padding: 1rem 1.1rem; border-radius: 15px;
      }
      [data-testid="stMetricLabel"] { color: #758075; }
      [data-testid="stMetricValue"] { color: #405d45; font-weight: 750; }
      [data-testid="stTabs"] button { font-weight: 700; }
      [data-testid="stExpander"] { border: 1px solid var(--line); border-radius: 13px; }
      [data-testid="stFileUploader"] section { background: #fbfcf8; border-radius: 14px; }
      .inventory-item {
        background: var(--surface); border: 1px solid var(--line);
        border-radius: 14px; padding: .85rem 1rem; margin-bottom: .55rem;
      }
      .inventory-name { color: #3d5942; font-weight: 750; }
      .inventory-meta { color: #788078; font-size: .86rem; margin-top: .18rem; }
      .sidebar-brand { color: #3e5943; font-size: 1.15rem; font-weight: 850; }
      .sidebar-note { color: #788078; font-size: .82rem; line-height: 1.5; }
      hr { border-color: var(--line) !important; }
      @media (max-width: 700px) {
        .block-container { padding-top: 1.1rem; }
        .hero-panel { padding: 1.2rem; border-radius: 16px; }
      }
    </style>
    """,
    unsafe_allow_html=True,
)

st.markdown(
    '<div class="app-eyebrow">Your kitchen, thoughtfully planned</div>'
    '<div class="app-title">Lebanese Meal &amp; Grocery Planner</div>'
    '<div class="app-subtitle">Make the most of what you have. Discover Lebanese meals. Waste less.</div>',
    unsafe_allow_html=True,
)
st.divider()


# ============================================================
# SIDEBAR NAVIGATION
# ============================================================

st.sidebar.markdown(
    '<div class="sidebar-brand">🍃 Kitchen Planner</div>'
    '<div class="sidebar-note">A smarter way to plan Lebanese meals and manage your kitchen.</div>',
    unsafe_allow_html=True,
)
st.sidebar.divider()

page = st.sidebar.radio(
    "WORKSPACE",
    ["Home", "My Inventory", "Meal Planner", "Grocery List", "My History"],
    label_visibility="visible",
    key="main_navigation",
)

st.sidebar.caption(
    "Signed in as " + (st.session_state.get("supabase_user_email") or "user")
)
if st.sidebar.button("Sign out", use_container_width=True):
    auth_method = st.session_state.get("supabase_auth_method")
    _clear_authenticated_session()
    if auth_method == "google":
        # Clear Streamlit's signed OIDC cookie as well as the Supabase session.
        st.logout()
    else:
        st.rerun()

st.sidebar.divider()
st.sidebar.caption("YOUR PLANNING SPACE")
st.sidebar.markdown(
    '<div class="sidebar-note">🥬 Inventory<br>🍲 Lebanese meal planning<br>🛒 Missing grocery items</div>',
    unsafe_allow_html=True,
)
st.sidebar.divider()
st.sidebar.caption("Languages: English · العربية · Français")

if st.session_state.service_error:
    st.error(
        "The recipe-planning services could not be initialized:\n\n"
        + st.session_state.service_error
    )



# ============================================================
# HOME PAGE
# ============================================================

if page == "Home":

    if st.session_state.detection_service is not None:
        sync_inventory_from_manager()

    inventory = st.session_state.inventory
    today = date.today()

    # --------------------------------------------------------
    # CALCULATE DASHBOARD METRICS
    # --------------------------------------------------------

    inventory_count = len(inventory)

    expired_count = 0
    expiring_count = 0

    for ingredient in inventory:

        if not isinstance(ingredient, dict):
            continue

        expiry_value = ingredient.get("expiry_date")

        if not expiry_value:
            continue

        try:

            if isinstance(expiry_value, date):
                expiry_date = expiry_value
            else:
                expiry_date = date.fromisoformat(
                    str(expiry_value)[:10]
                )

            days_remaining = (expiry_date - today).days

            if days_remaining < 0:
                expired_count += 1

            elif days_remaining <= 3:
                expiring_count += 1

        except (TypeError, ValueError):
            continue

    meal_plan_exists = bool(
        st.session_state.meal_plan_result
    )

    grocery_result = st.session_state.grocery_result or {}

    grocery_summary = (
        grocery_result.get("summary", {})
        if isinstance(grocery_result, dict)
        else {}
    )

    shopping_count = grocery_summary.get(
        "shopping_items",
        0,
    )

    review_count = grocery_summary.get(
        "items_to_review",
        0,
    )

    # --------------------------------------------------------
    # WELCOME PANEL
    # --------------------------------------------------------

    st.markdown(
        '<div class="hero-panel">'
        '<div class="hero-kicker">Welcome to your kitchen assistant</div>'
        '<div class="hero-heading">Cook well. Plan simply.<br>Waste less.</div>'
        '<div class="hero-copy">'
        'Manage your ingredients, discover Lebanese recipes, '
        'and organize your weekly shopping in one place.'
        '</div>'
        '</div>',
        unsafe_allow_html=True,
    )

    # --------------------------------------------------------
    # MAIN METRICS
    # --------------------------------------------------------

    st.markdown(
        '<div class="section-label">Your kitchen at a glance</div>',
        unsafe_allow_html=True,
    )

    col1, col2, col3, col4 = st.columns(4)

    col1.metric(
        "Ingredients",
        inventory_count,
    )

    col2.metric(
        "Expiring soon",
        expiring_count,
    )

    col3.metric(
        "Shopping items",
        shopping_count,
    )

    col4.metric(
        "Items to review",
        review_count,
    )

    if expired_count:
        st.error(
            f"{expired_count} ingredient(s) have passed "
            "their recorded expiry dates."
        )

    if expiring_count:
        st.warning(
            f"{expiring_count} ingredient(s) expire within "
            "the next 3 days. Prioritize using them."
        )

    st.divider()

    # --------------------------------------------------------
    # WORKSPACE CARDS
    # --------------------------------------------------------
    
    
    # --------------------------------------------------------
    # WORKSPACE CARDS
    # --------------------------------------------------------

    def navigate_to(page):
        st.session_state.main_navigation = page

    st.markdown(
        '<div class="section-label">Your workspace</div>',
        unsafe_allow_html=True,
    )

    st.subheader("Everything you need, in one place")

    col1, col2, col3 = st.columns(3)

    with col1:

        st.markdown(
            '<div class="feature-card">'
            '<div class="feature-icon">🥬</div>'
            '<div class="feature-title">My Inventory</div>'
            '<div class="feature-copy">'
            'Track your ingredients, quantities, and expiry dates.'
            '</div></div>',
            unsafe_allow_html=True,
        )

        st.button(
            "Open Inventory",
            use_container_width=True,
            on_click=navigate_to,
            args=("My Inventory",),
        )

    with col2:

        st.markdown(
            '<div class="feature-card">'
            '<div class="feature-icon">🍲</div>'
            '<div class="feature-title">Meal Planner</div>'
            '<div class="feature-copy">'
            'Generate a weekly plan using Lebanese recipes and your inventory.'
            '</div></div>',
            unsafe_allow_html=True,
        )

        st.button(
            "Open Meal Planner",
            use_container_width=True,
            on_click=navigate_to,
            args=("Meal Planner",),
        )

    with col3:

        st.markdown(
            '<div class="feature-card">'
            '<div class="feature-icon">🛒</div>'
            '<div class="feature-title">Grocery List</div>'
            '<div class="feature-copy">'
            'Review missing ingredients and quantities for your meals.'
            '</div></div>',
            unsafe_allow_html=True,
        )

        st.button(
            "Open Grocery List",
            use_container_width=True,
            on_click=navigate_to,
            args=("Grocery List",),
        )

    st.divider()


    # --------------------------------------------------------
    # PLANNING STATUS
    # --------------------------------------------------------

    st.markdown(
        '<div class="section-label">Your planning progress</div>',
        unsafe_allow_html=True,
    )

    st.subheader("Kitchen status")

    status_col1, status_col2 = st.columns(2)

    with status_col1:

        if inventory_count:

            st.success(
                f"Inventory ready: {inventory_count} ingredient entries."
            )

        else:

            st.info(
                "Your inventory is empty. Add ingredients to get started."
            )

        if expired_count:

            st.error(
                f"{expired_count} expired ingredient(s) need attention."
            )

        elif expiring_count:

            st.warning(
                f"{expiring_count} ingredient(s) are approaching expiry."
            )

        else:

            st.caption(
                "No recorded expiry alerts at the moment."
            )

    with status_col2:

        if meal_plan_exists:

            st.success(
                "Your weekly meal plan has been generated."
            )

            planned_meals = (
                st.session_state.meal_plan_result
                .get("summary", {})
                .get("planned_meals", 0)
            )

            st.metric(
                "Planned meals",
                planned_meals,
            )

        else:

            st.info(
                "No meal plan has been generated yet."
            )

        if grocery_result:

            st.success(
                f"Your grocery list is ready: {shopping_count} shopping item(s)."
            )

        else:

            st.caption(
                "Your grocery list will appear after generating a meal plan."
            )

    st.divider()

    st.caption(
        "Lebanese Meal & Grocery Planner · "
        "Manage ingredients, plan meals, and reduce food waste."
    )


# ============================================================
# MY INVENTORY PAGE
# ============================================================

elif page == "My Inventory":

    st.markdown(
        '<div class="section-label">Your kitchen</div>',
        unsafe_allow_html=True,
    )

    st.header("🥬 My Inventory")

    st.write(
        "Keep track of your ingredients, quantities, and expiry dates."
    )

    # ----------------------------------------------------
    # CANNED PRODUCTS: one uploaded image per can/instance
    # ----------------------------------------------------
    with st.expander("🥫 Add canned products", expanded=False):
        st.write(
            "Add each can separately so identical products can keep "
            "different expiry dates. Upload one photo per can."
        )
        can_count = st.number_input(
            "How many cans are you adding?", min_value=1, max_value=20,
            value=1, step=1, key="canned_product_count",
        )
        can_images = st.file_uploader(
            "Upload one product/label photo for each can",
            type=["jpg", "jpeg", "png", "webp"],
            accept_multiple_files=True,
            key="canned_product_images",
            help="Upload up to the number of cans selected above. A clear expiry-date photo helps OCR.",
        )
        if can_images:
            if len(can_images) != int(can_count):
                st.warning(f"Select exactly {int(can_count)} images; currently {len(can_images)} uploaded.")
            else:
                st.caption("Review each can below. OCR is only a suggestion; verify the printed date yourself.")
                reviewed_products = []
                for can_index, uploaded_can in enumerate(can_images, start=1):
                    with st.container(border=True):
                        st.markdown(f"**Can {can_index}**")
                        product_text, product_ocr_note = _read_product_text_from_image(uploaded_can)

                        if product_text:
                            st.info("Text detected on product label:")
                            st.write(product_text)
                        else:
                            st.warning(product_ocr_note)
                        st.image(uploaded_can, caption=uploaded_can.name, use_container_width=True)
                        
                        detected_date, ocr_note = _read_expiry_date_from_image(uploaded_can)
                        if detected_date:
                            st.info(f"Possible expiry date read by OCR: {detected_date.isoformat()}")
                        else:
                            st.warning(ocr_note)
                        product_name = st.text_input(
                            "Product name (check the label)",
                            key=f"canned_name_{st.session_state.detection_session_id}_{can_index}",
                            placeholder="e.g. tuna, chickpeas, corn",
                        )
                        expiry_date_value = st.date_input(
                            "Expiry date (confirm or correct)",
                            value=detected_date or date.today(),
                            min_value=date(2000, 1, 1),
                            max_value=date(2100, 12, 31),
                            key=f"canned_expiry_{st.session_state.detection_session_id}_{can_index}",
                        )
                        reviewed = st.checkbox(
                            "I checked the product name and expiry date on the can",
                            key=f"canned_confirm_{st.session_state.detection_session_id}_{can_index}",
                        )
                        reviewed_products.append({
                            "name": product_name.strip(),
                            "expiry_date": expiry_date_value,
                            "confirmed": reviewed,
                            "image_name": uploaded_can.name,
                            "ocr_note": ocr_note,
                        })
                if st.button("Save confirmed cans", type="primary", use_container_width=True, key="save_canned_products"):
                    invalid = [i for i, item in enumerate(reviewed_products, start=1)
                               if not item["name"] or not item["confirmed"]]
                    if invalid:
                        st.error("Complete the product name and confirmation for every can. Missing/review needed: " + ", ".join(map(str, invalid)))
                    elif st.session_state.detection_service is None:
                        st.error("Inventory service is not available. Please reload the app.")
                    else:
                        saved = 0
                        for item in reviewed_products:
                            result = st.session_state.detection_service.add_manual_product(
                                product_name=item["name"], quantity=1, unit="can",
                                expiry_date=item["expiry_date"].isoformat(),
                            )
                            if result.get("success"):
                                record = st.session_state.detection_service.inventory_manager.ingredients[-1]
                                record["item_type"] = "canned_product"
                                record["instance_id"] = str(uuid.uuid4())
                                record["source_image_name"] = item["image_name"]
                                record["expiry_date_source"] = "ocr_confirmed" if item["ocr_note"].startswith("OCR text:") else "manual_confirmed"
                                saved += 1
                        sync_inventory_from_manager()
                        if saved:
                            st.session_state.inventory_confirmed = True
                            st.session_state.input_method = "photo + manual review (canned products)"
                            if not save_latest_user_state():
                                st.warning("Cans were added in this session, but cloud saving failed. Check the persistence warning below.")
                            st.success(f"Saved {saved} can instance(s). Identical product names are kept as separate records.")
                            st.rerun()
                        else:
                            st.error("No cans were saved. Check the product names and try again.")

    if st.session_state.detection_service is not None:
        sync_inventory_from_manager()

    inventory = st.session_state.inventory

    if not inventory:

        st.info(
            "Your inventory is currently empty. "
            "Open Meal Planner to upload ingredient photos "
            "or enter ingredients manually."
        )

        if st.button(
            "Go to Meal Planner",
            type="primary",
            use_container_width=True,
        ):
            st.session_state.main_navigation = "Meal Planner"
            st.rerun()

    else:

        today = date.today()
        expired_count = 0
        expiring_count = 0
        no_expiry_count = 0

        # ----------------------------------------------------
        # CLASSIFY EXPIRY DATES
        # ----------------------------------------------------

        for ingredient in inventory:

            if not isinstance(ingredient, dict):
                no_expiry_count += 1
                continue

            expiry_value = ingredient.get("expiry_date")

            if not expiry_value:
                no_expiry_count += 1
                continue

            try:

                if isinstance(expiry_value, date):
                    expiry_date = expiry_value
                else:
                    expiry_date = date.fromisoformat(
                        str(expiry_value)[:10]
                    )

                days_remaining = (expiry_date - today).days

                if days_remaining < 0:
                    expired_count += 1

                elif days_remaining <= 3:
                    expiring_count += 1

            except (TypeError, ValueError):
                no_expiry_count += 1

        # ----------------------------------------------------
        # INVENTORY SUMMARY
        # ----------------------------------------------------

        st.subheader("Kitchen overview")

        col1, col2, col3, col4 = st.columns(4)

        col1.metric(
            "Total ingredients",
            len(inventory),
        )

        col2.metric(
            "Expiring soon",
            expiring_count,
        )

        col3.metric(
            "Expired",
            expired_count,
        )

        col4.metric(
            "No expiry date",
            no_expiry_count,
        )

        st.divider()

        # ----------------------------------------------------
        # EXPIRY ALERTS
        # ----------------------------------------------------

        if expired_count:

            st.error(
                f"{expired_count} ingredient(s) have passed "
                "their recorded expiry dates."
            )

        if expiring_count:

            st.warning(
                f"{expiring_count} ingredient(s) expire within "
                "the next 3 days. Consider prioritizing them "
                "when generating your meal plan."
            )

        if not expired_count and not expiring_count:

            st.success(
                "No ingredients are currently marked as expired "
                "or expiring within the next 3 days."
            )

        st.divider()

        # ----------------------------------------------------
        # INVENTORY RECORDS
        # ----------------------------------------------------

        st.subheader("Saved ingredients")

        st.caption(
            f"Input method: {st.session_state.input_method or 'Not specified'}"
        )

        for index, ingredient in enumerate(inventory, start=1):

            if isinstance(ingredient, dict):

                name = ingredient.get(
                    "name",
                    "Unknown ingredient",
                )

                quantity = ingredient.get(
                    "quantity",
                    "",
                )

                unit = ingredient.get(
                    "unit",
                    "",
                )

                expiry_value = ingredient.get("expiry_date")

                expiry_label = "No expiry date"
                expiry_status = "⚪"

                if expiry_value:

                    try:

                        if isinstance(expiry_value, date):
                            expiry_date = expiry_value
                        else:
                            expiry_date = date.fromisoformat(
                                str(expiry_value)[:10]
                            )

                        days_remaining = (
                            expiry_date - today
                        ).days

                        expiry_label = expiry_date.isoformat()

                        if days_remaining < 0:

                            expiry_status = "🔴"
                            expiry_label += " · Expired"

                        elif days_remaining == 0:

                            expiry_status = "🟠"
                            expiry_label += " · Expires today"

                        elif days_remaining <= 3:

                            expiry_status = "🟠"
                            expiry_label += (
                                f" · {days_remaining} day(s) remaining"
                            )

                        else:

                            expiry_status = "🟢"
                            expiry_label += (
                                f" · {days_remaining} days remaining"
                            )

                    except (TypeError, ValueError):

                        expiry_label = "Invalid expiry date"

                with st.container(border=True):

                    left, right = st.columns([3, 1])

                    with left:

                        st.markdown(
                            f"**{index}. {escape(str(name))}**"
                        )

                        st.caption(
                            f"Quantity: {escape(str(quantity))} "
                            f"{escape(str(unit))}"
                        )
                        if ingredient.get("item_type") == "canned_product":
                            st.caption("Canned product · separately tracked instance")

                    with right:

                        st.write(
                            f"{expiry_status} {expiry_label}"
                        )

            else:

                with st.container(border=True):

                    st.markdown(
                        f"**{index}. {escape(str(ingredient))}**"
                    )

                    st.caption("Quantity and expiry date unavailable")

        # ----------------------------------------------------
        # CLEAR INVENTORY
        # ----------------------------------------------------

        st.divider()

        with st.expander("Inventory management"):

            st.warning(
                "Clearing your inventory also clears your generated "
                "meal plan and grocery list."
            )

            if st.button(
                "🗑️ Clear my inventory",
                type="secondary",
                use_container_width=True,
            ):

                reset_inventory()

                st.success(
                    "Inventory and generated results cleared."
                )

                st.rerun()


# ============================================================
# MEAL PLANNER PAGE
# ============================================================

elif page == "Meal Planner":

    st.header("🍲 Generate Your Weekly Meal Plan")

    st.write(
        "First review your food allergies and dietary preferences. "
        "Then choose whether to type your ingredients or upload photos."
    )

    # --------------------------------------------------------
    # STEP 1: FOOD ALLERGIES AND DIETARY PREFERENCES
    # --------------------------------------------------------

    if st.session_state.food_preferences_confirmed:
        saved_preferences = st.session_state.food_preferences_profile
        saved_allergies = saved_preferences.get("allergens", [])
        saved_dietary_preferences = saved_preferences.get(
            "dietary_preferences", []
        )

        st.success("Your food preferences have been recorded.")

        if saved_allergies or saved_preferences.get("other_allergies"):
            st.write(
                "**Allergies / intolerances:** "
                + ", ".join(saved_allergies + ([saved_preferences["other_allergies"]] if saved_preferences.get("other_allergies") else []))
            )
        else:
            st.write(
                "**Allergies / intolerances:** "
                + saved_preferences.get("allergy_status", "Not specified")
            )

        if saved_dietary_preferences:
            st.write(
                "**Dietary preferences:** "
                + ", ".join(saved_dietary_preferences)
            )

        if saved_preferences.get("other_foods_to_avoid"):
            st.write(
                "**Other foods to avoid:** "
                + saved_preferences["other_foods_to_avoid"]
            )

        has_saved_restrictions = any(
            [
                saved_preferences.get("allergy_status")
                != "No known allergies or intolerances",
                bool(saved_allergies),
                bool(saved_preferences.get("other_allergies")),
                bool(saved_dietary_preferences),
                bool(saved_preferences.get("other_foods_to_avoid")),
            ]
        )
        if has_saved_restrictions:
            st.info(
                "The planner will screen the ingredient lists stored with "
                "each retrieved recipe and exclude detected conflicts. "
                "Recipes with missing ingredient details are also excluded "
                "when restrictions are active. This screening cannot detect "
                "undeclared ingredients, substitutions, or cross-contact."
            )

        if saved_preferences.get("allergy_status") == "I'm not sure":
            st.warning(
                "You selected that you are unsure about possible allergies. "
                "Check ingredients carefully and seek qualified medical "
                "advice for allergy concerns."
            )

        if st.button(
            "Edit food preferences",
            key="edit_food_preferences",
        ):
            st.session_state.food_preferences_confirmed = False
            st.rerun()

    else:
        with st.container(border=True):
            st.subheader("Step 1 · Food safety and preferences")
            st.write(
                "Do you have any food allergies, intolerances, or ingredients "
                "you need to avoid?"
            )

            allergy_status = st.radio(
                "Choose the statement that best describes you:",
                [
                    "No known allergies or intolerances",
                    "Yes, I have allergies or intolerances",
                    "I'm not sure",
                ],
                key="food_allergy_status_input",
            )

            selected_allergens = []
            other_allergies = ""

            if allergy_status == "Yes, I have allergies or intolerances":
                selected_allergens = st.multiselect(
                    "Select all that apply:",
                    [
                        "Peanuts",
                        "Tree nuts (almonds, walnuts, cashews, etc.)",
                        "Milk / dairy",
                        "Eggs",
                        "Wheat / gluten",
                        "Soy",
                        "Sesame",
                        "Fish",
                        "Crustacean shellfish (shrimp, crab, etc.)",
                        "Molluscs (mussels, oysters, etc.)",
                        "Mustard",
                        "Celery",
                        "Lupin",
                        "Other / not listed",
                    ],
                    key="food_allergens_input",
                )
                other_allergies = st.text_input(
                    "Other allergy or intolerance (optional)",
                    placeholder="For example: chickpeas, garlic, lactose...",
                    key="other_food_allergies_input",
                ).strip()

            dietary_preferences = st.multiselect(
                "Any dietary preferences or other restrictions?",
                [
                    "Vegetarian",
                    "Vegan",
                    "Pescatarian",
                    "Gluten-free",
                    "Dairy-free",
                    "Lactose-free",
                    "Avoid pork",
                    "Avoid alcohol",
                    "Halal-friendly (verify meat sourcing)",
                ],
                key="dietary_preferences_input",
                help=(
                    "Selecting a preference records it. Halal-friendly does "
                    "not certify ingredients, meat sourcing, or preparation."
                ),
            )

            other_foods_to_avoid = st.text_area(
                "Anything else the meal planner should avoid? (optional)",
                placeholder="Enter ingredients or foods separated by commas...",
                key="other_foods_to_avoid_input",
                height=80,
            ).strip()

            st.caption(
                "This information is used as a planning preference. It is not "
                "a medical assessment or a guarantee against allergens or "
                "cross-contact. Always verify product labels and preparation."
            )

            if st.button(
                "Confirm preferences and continue",
                type="primary",
                use_container_width=True,
                key="confirm_food_preferences",
            ):
                if (
                    allergy_status == "Yes, I have allergies or intolerances"
                    and not selected_allergens
                    and not other_allergies
                ):
                    st.warning(
                        "Please select at least one allergy or intolerance, "
                        "or describe it in the text field."
                    )
                else:
                    new_profile = {
                        "allergy_status": allergy_status,
                        "allergens": selected_allergens,
                        "other_allergies": other_allergies,
                        "dietary_preferences": dietary_preferences,
                        "other_foods_to_avoid": other_foods_to_avoid,
                    }

                    if new_profile != st.session_state.food_preferences_profile:
                        st.session_state.meal_plan_result = None
                        st.session_state.grocery_result = None

                    st.session_state.food_preferences_profile = new_profile
                    st.session_state.food_preferences_confirmed = True
                    save_latest_user_state()
                    st.rerun()

    if not st.session_state.food_preferences_confirmed:
        st.info(
            "Complete Step 1 before adding ingredients. Your next step will "
            "be choosing photo upload or manual entry."
        )
        st.stop()

    # --------------------------------------------------------
    # STEP 2: CHOOSE HOW TO PROVIDE INGREDIENTS
    # --------------------------------------------------------

    input_method_choice = st.radio(
        "Step 2 · How would you like to add your ingredients?",
        ["📸 Upload Photos", "✍️ Type Ingredients"],
        horizontal=True,
        key="ingredient_input_choice",
    )

    # --------------------------------------------------------
    # PHOTO INPUT
    # --------------------------------------------------------

    if input_method_choice == "📸 Upload Photos":

        st.subheader("Upload refrigerator or pantry photos")

        st.write(
            "Select multiple JPG, JPEG, PNG, or WEBP images. "
            "Review detected ingredients before adding them to your inventory."
        )

        uploaded_files = st.file_uploader(
            "Choose one or more images",
            type=["jpg", "jpeg", "png", "webp"],
            accept_multiple_files=True,
            key="fridge_upload_multiple",
        )

        if uploaded_files:

            st.caption(
                f"{len(uploaded_files)} file(s) selected."
            )

            preview_columns = st.columns(
                min(3, len(uploaded_files))
            )

            for index, uploaded_file in enumerate(uploaded_files):

                with preview_columns[index % len(preview_columns)]:

                    st.image(
                        uploaded_file,
                        caption=uploaded_file.name,
                        use_container_width=True,
                    )

            if st.button(
                "🔍 Analyze uploaded images",
                type="primary",
                use_container_width=True,
                key="analyze_uploaded_images",
                disabled=(
                    st.session_state.detection_service is None
                ),
            ):

                try:

                    with st.spinner(
                        "Analyzing images. This may take a little time..."
                    ):

                        st.session_state.detection_result = (
                            st.session_state.detection_service.detect_and_map(
                                uploaded_files,
                                confidence=0.7,
                            )
                        )

                    st.session_state.detection_saved = False
                    st.session_state.last_detection_error = None
                    st.session_state.input_method = "photo"
                    st.session_state.inventory_confirmed = False

                    # Give every analysis a new set of checkbox keys.
                    st.session_state.detection_session_id += 1
                    st.session_state.inventory_input_metadata = {
                        "method": "photo",
                        "uploaded_files": [
                            {
                                "name": uploaded_file.name,
                                "size_bytes": uploaded_file.size,
                                "content_type": uploaded_file.type,
                            }
                            for uploaded_file in uploaded_files
                        ],
                    }

                    st.success(
                        "Image analysis completed. Review the results below."
                    )

                except Exception as error:

                    logger.exception(
                        "Image analysis failed."
                    )

                    st.session_state.last_detection_error = str(error)

                    st.error(
                        f"Could not analyze the uploaded images: {error}"
                    )

        if st.session_state.last_detection_error:
            st.error(st.session_state.last_detection_error)

        detection_result = st.session_state.detection_result

        if detection_result:

            st.divider()

            st.subheader("Detection summary")

            metric1, metric2, metric3 = st.columns(3)

            metric1.metric(
                "Images selected",
                detection_result.get("total_images", 0),
            )

            metric2.metric(
                "Images analyzed",
                detection_result.get("successful_images", 0),
            )

            metric3.metric(
                "Recognized ingredients",
                len(detection_result.get("recognized", [])),
            )
            
            # ------------------------------------------------
            # ANNOTATED IMAGES WITH CONFIDENCE SCORES
            # ------------------------------------------------

            st.divider()
            st.subheader("📸 Detection results with bounding boxes")

            per_image = detection_result.get("per_image", [])

            if per_image:

                image_columns = st.columns(
                    min(2, len(per_image))
                )

                for index, image_result in enumerate(per_image):

                    with image_columns[index % len(image_columns)]:

                        filename = image_result.get(
                            "filename",
                            f"Image {index + 1}",
                        )

                        annotated_image = image_result.get(
                            "annotated_image"
                        )

                        st.markdown(f"**{escape(str(filename))}**")

                        if annotated_image is not None:

                            render_zoomable_image(
                                annotated_image,
                                caption="Detected objects and confidence scores",
                            )

                        else:

                            st.warning(
                                "Annotated image is unavailable."
                            )

                        detections = image_result.get(
                            "detections",
                            [],
                        )

                        if detections:

                            with st.expander(
                                f"Detection details ({len(detections)})"
                            ):

                                for detection in detections:

                                    label = detection.get(
                                        "label",
                                        "Unknown",
                                    )

                                    score = float(
                                        detection.get(
                                            "confidence",
                                            0,
                                        )
                                    )

                                    st.write(
                                        f"**{label}** — "
                                        f"{score * 100:.1f}%"
                                    )

                                    st.progress(
                                        max(0.0, min(1.0, score))
                                    )

                        else:

                            st.caption(
                                "No objects detected in this image."
                            )

            else:

                st.info(
                    "No per-image detection results are available."
                )


            skipped_files = detection_result.get(
                "skipped_files",
                [],
            )

            if skipped_files:

                with st.expander(
                    f"Files skipped ({len(skipped_files)})"
                ):

                    for skipped in skipped_files:

                        st.write(
                            f"**{skipped.get('filename', 'Unknown')}**: "
                            f"{skipped.get('reason', 'Not processed')}"
                        )

            recognized = detection_result.get(
                "recognized",
                [],
            )

            if recognized and not st.session_state.detection_saved:

                st.subheader("Confirm detected ingredients")

                st.write(
                    "Select the ingredients that are actually present. "
                    "Adjust quantities and add expiry dates if known."
                )

                confirmed_ingredients = []

                detection_session_id = (
                    st.session_state.detection_session_id
                )

                for index, item in enumerate(recognized):

                    canonical_name = item.get(
                        "canonical_name",
                        "Unknown",
                    )

                    detected_label = item.get(
                        "detected_label",
                        canonical_name,
                    )

                    confidence = item.get(
                        "max_confidence",
                        item.get("confidence", 0.0),
                    )

                    # Validate confidence before using it.
                    try:
                        confidence_value = float(confidence)

                        if not 0 <= confidence_value <= 1:
                            confidence_value = 0.0

                    except (TypeError, ValueError):
                        confidence_value = 0.0

                    confidence_percent = (
                        f"{confidence_value * 100:.1f}%"
                    )

                    # Predictions below 40% require manual review.
                    low_confidence = confidence_value < 0.40

                    checkbox_key = (
                        f"confirm_detected_"
                        f"{detection_session_id}_{index}"
                    )

                    with st.container(border=True):

                        if low_confidence:

                            st.warning(
                                "Low-confidence prediction. "
                                "Please verify this ingredient carefully "
                                "before adding it."
                            )

                        selected = st.checkbox(
                            f"{canonical_name} · "
                            f"confidence {confidence_percent}",
                            value=not low_confidence,
                            key=checkbox_key,
                        )

                        st.caption(
                            f"Model label: {detected_label} | "
                            f"Detections: {item.get('detection_count', 1)} | "
                            f"Images: {item.get('image_count', 1)}"
                        )

                        if selected:

                            qty_col, unit_col, expiry_col = st.columns(
                                [1, 1, 1.5]
                            )

                            with qty_col:

                                quantity = st.number_input(
                                    "Quantity",
                                    min_value=0.01,
                                    value=1.0,
                                    step=1.0,
                                    key=(
                                        f"detected_quantity_"
                                        f"{detection_session_id}_{index}"
                                    ),
                                )

                            with unit_col:

                                unit = st.selectbox(
                                    "Unit",
                                    [
                                        "piece",
                                        "g",
                                        "kg",
                                        "ml",
                                        "L",
                                        "bunch",
                                        "clove",
                                        "can",
                                        "pack",
                                    ],
                                    key=(
                                        f"detected_unit_"
                                        f"{detection_session_id}_{index}"
                                    ),
                                )

                            with expiry_col:

                                has_expiry = st.checkbox(
                                    "Add expiry date",
                                    key=(
                                        f"has_expiry_"
                                        f"{detection_session_id}_{index}"
                                    ),
                                )

                                expiry_date = None

                                if has_expiry:

                                    expiry_date = st.date_input(
                                        "Expiry date",
                                        value=date.today(),
                                        key=(
                                            f"detected_expiry_"
                                            f"{detection_session_id}_{index}"
                                        ),
                                    ).isoformat()

                            confirmed_ingredients.append(
                                {
                                    "recognized": True,
                                    "canonical_name": canonical_name,
                                    "confirmed": True,
                                    "quantity": quantity,
                                    "unit": unit,
                                    "expiry_date": expiry_date,
                                }
                            )

                if st.button(
                    "✅ Save confirmed ingredients to inventory",
                    type="primary",
                    use_container_width=True,
                    key="save_detected_ingredients",
                    disabled=(
                        st.session_state.detection_service is None
                    ),
                ):

                    if not confirmed_ingredients:

                        st.warning(
                            "Select at least one detected ingredient "
                            "before saving."
                        )

                    else:

                        try:

                            save_result = (
                                st.session_state.detection_service
                                .add_confirmed_ingredients(
                                    confirmed_ingredients
                                )
                            )

                            sync_inventory_from_manager()

                            st.session_state.input_method = "photo"

                            st.session_state.inventory_confirmed = bool(
                                save_result.get("added")
                            )

                            st.session_state.detection_saved = bool(
                                save_result.get("added")
                            )

                            st.session_state.meal_plan_result = None
                            st.session_state.grocery_result = None
                            photo_metadata = (
                                st.session_state.inventory_input_metadata or {}
                            )
                            photo_metadata["recognized_ingredients"] = _json_safe(
                                detection_result.get("recognized", [])
                            )
                            photo_metadata["confirmed_ingredients"] = _json_safe(
                                confirmed_ingredients
                            )
                            st.session_state.inventory_input_metadata = photo_metadata
                            photo_state_saved = save_latest_user_state()

                            if not photo_state_saved:
                                st.warning(
                                    "The confirmed ingredients were added in this "
                                    "session, but could not be saved to your account: "
                                    + str(st.session_state.persistence_error)
                                )

                            if save_result.get("added"):

                                st.success(
                                    "Added to inventory: "
                                    + ", ".join(save_result["added"])
                                )

                            if save_result.get("rejected"):

                                with st.expander("Items not added"):

                                    for rejected in save_result["rejected"]:

                                        st.write(
                                            rejected.get(
                                                "reason",
                                                "Could not add item",
                                            )
                                        )

                            if not save_result.get("added"):

                                st.warning(
                                    "No new ingredients were added. "
                                    "Check the rejected items above."
                                )

                            else:
                                st.rerun()

                        except Exception as error:

                            logger.exception(
                                "Could not save detected ingredients."
                            )

                            st.error(
                                "Could not save the confirmed ingredients: "
                                f"{error}"
                            )

            elif st.session_state.detection_saved:

                st.success(
                    "Confirmed detections have been saved to My Inventory."
                )

            else:

                st.info(
                    "No recognized ingredients were returned. "
                    "You can enter them manually in the text tab."
                )

            unrecognized = detection_result.get(
                "unrecognized",
                [],
            )

            if unrecognized:

                with st.expander(
                    f"Unrecognized model labels ({len(unrecognized)})"
                ):

                    st.write(
                        "These labels could not be matched to the ingredient "
                        "database. Add food ingredients manually in the text tab."
                    )

                    for item in unrecognized:

                        label = item.get(
                            "detected_label",
                            item.get("label", "Unknown"),
                        )

                        st.write(f"• {label}")

            with st.expander("Per-image detection details"):

                for image_result in detection_result.get(
                    "per_image",
                    [],
                ):
                    st.write(image_result)


    # --------------------------------------------------------
    # MANUAL TEXT INPUT
    # --------------------------------------------------------

    else:

        st.subheader("Enter your kitchen ingredients")

        st.write(
            "Enter ingredient names in English, Arabic, or French, "
            "separated by commas or new lines. Then set each amount "
            "using the quantity controls."
        )

        ingredient_text = st.text_area(
            "What ingredients do you have?",
            placeholder=(
                "Example:\n"
                "beef meat, tomatoes, salt\n"
                "rice, lentils, olive oil\n"
                "طماطم، ملح، أرز\n"
                "tomates, lentilles, huile d'olive"
            ),
            height=130,
            key="ingredient_text",
        )

        ingredient_names = [
            item.strip()
            for item in re.split(r"[,;\n،]+", ingredient_text)
            if item.strip()
        ]

        manual_entries = []

        if ingredient_names:
            st.caption(
                "For every ingredient, enter the amount and choose its "
                "measurement type and unit with the radio buttons. "
                "For example, choose Weight → kg and enter 1 for one "
                "kilogram of tomatoes."
            )

            for index, ingredient in enumerate(ingredient_names):
                safe_ingredient_key = re.sub(
                    r"[^a-z0-9]+",
                    "_",
                    ingredient.casefold(),
                ).strip("_")[:40] or "ingredient"

                with st.container(border=True):
                    st.markdown(f"**{escape(ingredient)}**")

                    quantity_col, measure_col = st.columns([1, 2])

                    with quantity_col:
                        quantity = st.number_input(
                            "Amount",
                            min_value=0.0,
                            value=0.0,
                            step=0.5,
                            format="%.3f",
                            key=(
                                f"manual_quantity_{index}_"
                                f"{safe_ingredient_key}"
                            ),
                        )

                    with measure_col:
                        quantity_type = st.radio(
                            "Measure quantity by",
                            options=list(MANUAL_QUANTITY_UNIT_OPTIONS),
                            horizontal=True,
                            key=(
                                f"manual_quantity_type_{index}_"
                                f"{safe_ingredient_key}"
                            ),
                        )

                        available_units = MANUAL_QUANTITY_UNIT_OPTIONS[
                            quantity_type
                        ]

                        if len(available_units) == 1:
                            unit = available_units[0]
                            st.caption(f"Unit: **{unit}**")
                        else:
                            unit = st.radio(
                                "Unit",
                                options=available_units,
                                horizontal=True,
                                key=(
                                    f"manual_unit_{index}_"
                                    f"{safe_ingredient_key}_"
                                    f"{quantity_type.casefold().replace(' ', '_')}"
                                ),
                            )

                manual_entries.append(
                    {
                        "raw": ingredient,
                        "ingredient": ingredient,
                        "quantity": quantity,
                        "unit": unit,
                    }
                )

        if st.button(
            "Save my ingredients",
            type="primary",
            use_container_width=True,
            key="save_text_ingredients",
            disabled=(
                st.session_state.detection_service is None
            ),
        ):

            if not manual_entries:
                st.warning("Please enter at least one ingredient.")

            else:
                invalid_entries = [
                    entry["raw"]
                    for entry in manual_entries
                    if not entry["ingredient"]
                    or entry["quantity"] <= 0
                ]

                if invalid_entries:
                    st.warning(
                        "Enter a valid ingredient and a quantity greater than zero "
                        "for every entry: "
                        + ", ".join(invalid_entries)
                    )

                else:
                    added = []
                    rejected = []

                    for entry in manual_entries:
                        success = (
                            st.session_state.detection_service
                            .inventory_manager
                            .add_ingredient(
                                ingredient=entry["ingredient"],
                                quantity=entry["quantity"],
                                unit=entry["unit"],
                            )
                        )

                        display_entry = (
                            f"{entry['quantity']:g} {entry['unit']} "
                            f"{entry['ingredient']}"
                        )
                        if success:
                            added.append(display_entry)
                        else:
                            rejected.append(entry["raw"])

                    sync_inventory_from_manager()

                    st.session_state.input_method = "text"
                    st.session_state.inventory_confirmed = bool(
                        st.session_state.inventory
                    )
                    st.session_state.meal_plan_result = None
                    st.session_state.grocery_result = None
                    st.session_state.inventory_input_metadata = {
                        "method": "text",
                        "raw_text": ingredient_text.strip(),
                        "submitted_entries": _json_safe(manual_entries),
                    }
                    manual_state_saved = save_latest_user_state()
                    if not manual_state_saved:
                        st.warning(
                            "Your ingredients were added in this session, but "
                            "could not be saved to your account: "
                            + str(st.session_state.persistence_error)
                        )

                    if added:
                        st.success(
                            f"Added {len(added)} ingredient(s) to inventory."
                        )
                        st.write("### Added ingredients")
                        for ingredient in added:
                            st.write(f"🥬 {ingredient}")

                    if rejected:
                        st.warning(
                            "These entries could not be added. They may already "
                            "exist in your inventory or their ingredient names "
                            "may not be recognized: "
                            + ", ".join(rejected)
                        )

                    if not added and not rejected:
                        st.warning("No ingredients were added.")


    # --------------------------------------------------------
    # GENERATE WEEKLY MEAL PLAN
    # --------------------------------------------------------

    st.divider()

    st.subheader("Generate your meal plan")

    sync_inventory_from_manager()

    if st.session_state.inventory:

        st.success(
            f"Your inventory is ready: "
            f"{len(st.session_state.inventory)} ingredient entries."
        )

        meals_per_day = st.selectbox(
            "Meals per day",
            options=[1, 2, 3],
            index=0,
            key="meals_per_day",
        )

        expiry_window = st.slider(
            "Prioritize ingredients expiring within (days)",
            min_value=0,
            max_value=14,
            value=3,
            key="expiry_window",
        )

        if st.button(
            "🔎 Find Lebanese Recipes",
            type="primary",
            use_container_width=True,
            disabled=(
                bool(st.session_state.service_error)
                or st.session_state.weekly_meal_planner is None
            ),
        ):
            try:
                with st.spinner(
                    "Finding Lebanese recipes using your ingredients..."
                ):
                    result = retrieve_meal_plan_candidates(
                        days=7,
                        meals_per_day=meals_per_day,
                        expiry_window_days=expiry_window,
                    )

                candidate_count = len(
                    result.get("eligible_candidates", [])
                )

                if candidate_count:
                    st.success(
                        f"Found {candidate_count} eligible recipes. "
                        "You can now choose your meals."
                    )
                else:
                    st.warning(
                        "No eligible recipes were found. "
                        "Try adjusting your ingredients or food preferences."
                    )

            except Exception as error:
                logger.exception("Recipe retrieval failed.")
                st.error(f"Could not retrieve recipes: {error}")

    else:

        st.info(
            "Use the selected input method above to add and confirm "
            "your ingredients before generating a meal plan."
        )
        # --------------------------------------------------------
    # RECIPE SELECTION
    # --------------------------------------------------------

    retrieval_result = st.session_state.recipe_retrieval_result

    if retrieval_result:

        candidates = st.session_state.meal_plan_candidates or []
        settings = retrieval_result.get("settings", {})

        total_slots = (
            settings.get("days", 7)
            * settings.get("meals_per_day", 1)
        )

        selected_ids = set(
            st.session_state.selected_recipe_ids
        )

        st.divider()
        st.subheader("Choose Your Lebanese Recipes")

        st.caption(
            "Your recommended recipes are selected automatically. "
            "You can replace them with recipes from the less-recommended "
            "list before finalizing."
        )

        st.info(
            f"Select up to {total_slots} recipes for your weekly meal plan."
        )

        if not candidates:

            st.warning(
                "No eligible recipes are available. "
                "Try changing your inventory or food preferences."
            )

        else:

            recommended = candidates[:total_slots]
            less_recommended = candidates[total_slots:]

            selected_ids = set()

            def display_recipe_candidates(recipe_list, section_title):

                st.markdown(f"### {section_title}")

                for candidate in recipe_list:

                    recipe_id = candidate["recipe_id"]
                    recipe_name = candidate["recipe_name"]

                    score = candidate.get("score", 0.0)
                    coverage = candidate.get(
                        "ingredient_coverage", 0.0
                    )

                    is_selected = st.checkbox(
                        f"{recipe_name} ({recipe_id})",
                        value=(
                            recipe_id
                            in st.session_state.selected_recipe_ids
                        ),
                        key=f"recipe_select_{recipe_id}",
                    )

                    if is_selected:
                        selected_ids.add(recipe_id)

                    st.caption(
                        f"Ingredient coverage: {coverage:.0%} "
                        f"· Retrieval score: {score:.3f}"
                    )

            display_recipe_candidates(
                recommended,
                "⭐ Recommended Recipes",
            )

            if less_recommended:

                with st.expander(
                    f"Explore {len(less_recommended)} Less-Recommended Recipes"
                ):

                    display_recipe_candidates(
                        less_recommended,
                        "Other Eligible Lebanese Recipes",
                    )

            st.session_state.selected_recipe_ids = [
                candidate["recipe_id"]
                for candidate in candidates
                if candidate["recipe_id"] in selected_ids
            ]

            st.divider()

            st.write(
                f"**Selected recipes:** "
                f"{len(st.session_state.selected_recipe_ids)} "
                f"/ {total_slots}"
            )

            if len(st.session_state.selected_recipe_ids) > total_slots:

                st.warning(
                    f"Please select no more than {total_slots} recipes."
                )

            elif not st.session_state.selected_recipe_ids:

                st.warning("Select at least one recipe to continue.")

            else:

                if st.button(
                    "Finalize My Meal Plan",
                    type="primary",
                    use_container_width=True,
                ):

                    try:

                        with st.spinner(
                            "Preparing your selected meals and grocery list..."
                        ):

                            result = finalize_meal_plan()

                        st.success(
                            "Your meal plan and grocery list are ready!"
                        )

                        if st.session_state.persistence_error:
                            st.warning(
                                "Your plan was generated, but could not "
                                "be saved to your account: "
                                + st.session_state.persistence_error
                            )
                        else:
                            st.caption(
                                "Your finalized plan was saved to your history."
                            )

                    except Exception as error:

                        logger.exception(
                            "Meal plan finalization failed."
                        )

                        st.error(
                            f"Could not finalize your meal plan: {error}"
                        )
    
    # --------------------------------------------------------
    # DISPLAY EXISTING MEAL PLAN
    # --------------------------------------------------------

    result = st.session_state.meal_plan_result

    if result:

        st.divider()

        st.subheader("Your 7-Day Lebanese Meal Plan")

        st.caption(
            "Review each Lebanese recipe and the extra ingredients you still need to prepare it."
        )

        weekly_plan = result.get("weekly_plan", [])

        # Keep track of quantities left as each planned recipe is considered.
        sync_inventory_from_manager()
        inventory_manager = (
            st.session_state.detection_service.inventory_manager
            if st.session_state.detection_service is not None
            else None
        )
        ingredient_normalizer = getattr(
            inventory_manager,
            "normalizer",
            None,
        )
        _weekly_remaining_stock = _build_remaining_inventory_stock(
            st.session_state.inventory,
            ingredient_normalizer,
        )

        for day_plan in weekly_plan:

            day_number = day_plan.get("day", "?")
            meals = day_plan.get("meals", [])

            with st.expander(
                f"📅 Day {day_number} · {len(meals)} planned meal(s)",
                expanded=True,
            ):

                if not meals:

                    st.info(
                        "No recipe was available for this day."
                    )

                for meal in meals:

                    recipe_name = meal.get(
                        "recipe_name",
                        "Unnamed recipe",
                    )

                    meal_number = meal.get(
                        "meal_number",
                        "",
                    )

                    st.markdown(
                        f"### 🍲 {recipe_name}"
                    )

                    if meal_number:
                        st.caption(f"Meal {meal_number}")

                    coverage = meal.get(
                        "ingredient_coverage",
                        0,
                    )

                    if isinstance(coverage, (int, float)):

                        coverage = max(0.0, min(1.0, coverage))

                        st.progress(
                            coverage,
                            text=f"Ingredient coverage: {coverage:.0%}",
                        )

                    recipe = meal.get("recipe", {})

                    if not isinstance(recipe, dict):
                        recipe = {}

                    description = (
                        recipe.get("description")
                        or recipe.get("description_en")
                    )

                    if description:
                        st.write(description)

                    ingredients = (
                        recipe.get("ingredients_detailed")
                        or recipe.get("ingredients")
                        or []
                    )

                    if ingredients:

                        with st.expander("🥬 Ingredients"):

                            if isinstance(ingredients, list):

                                for ingredient in ingredients:

                                    if isinstance(ingredient, dict):

                                        name = (
                                            ingredient.get("canonical_name")
                                            or ingredient.get("ingredient")
                                            or ingredient.get("name")
                                            or ingredient.get("ingredient_name")
                                            or "Ingredient"
                                        )

                                        quantity = ingredient.get(
                                            "quantity",
                                            ingredient.get("amount"),
                                        )

                                        unit = ingredient.get("unit", "")

                                        if quantity is not None:
                                            st.write(
                                                f"- {name}: {quantity} {unit}"
                                            )
                                        else:
                                            st.write(f"- {name}")

                                    else:
                                        st.write(f"- {ingredient}")

                            else:
                                st.write(ingredients)

                    # Calculate shortages using the remaining inventory.
                    # The same stock is consumed across the weekly plan in
                    # order, avoiding counting one pantry quantity twice.
                    missing_ingredients, ingredient_review = (
                        calculate_recipe_missing_ingredients(
                            recipe,
                            _weekly_remaining_stock,
                            ingredient_normalizer,
                        )
                    )

                    with st.expander("🛒 Missing ingredients for this recipe"):
                        # Show only actual quantity shortfalls calculated from
                        # the user's inventory. Do not repeat ingredients that
                        # are already available or list review-only items here.
                        if missing_ingredients:
                            for missing_item in missing_ingredients:
                                st.write(
                                    f"- **{missing_item['name']}**: "
                                    f"{missing_item['quantity']} {missing_item['unit']}"
                                )
                        elif ingredient_review:
                            st.caption(
                                "No missing quantity could be confirmed from the "
                                "available recipe details."
                            )
                        else:
                            st.success("No missing ingredients for this recipe.")

                    st.divider()

        # MEAL PLAN SUMMARY

        summary = result.get("summary", {})

        st.subheader("Meal Plan Summary")

        col1, col2, col3 = st.columns(3)

        col1.metric(
            "Planned meals",
            summary.get("planned_meals", 0),
        )

        col2.metric(
            "Expiring ingredients",
            summary.get("expiring_ingredients", 0),
        )

        col3.metric(
            "Missing grocery items",
            summary.get("shopping_items", 0),
        )

        for warning in result.get("warnings", []):
            st.warning(warning)

        excluded_recipes = result.get("excluded_recipes", [])
        if excluded_recipes:
            with st.expander(
                f"Recipes excluded by your preferences ({len(excluded_recipes)})"
            ):
                for excluded in excluded_recipes:
                    st.markdown(
                        f"**{escape(str(excluded.get('recipe_name', 'Unknown recipe')))}**"
                    )
                    for reason in excluded.get("reasons", []):
                        restriction = reason.get("restriction", "Restriction")
                        ingredients = reason.get("ingredients", [])
                        if ingredients:
                            st.write(
                                f"{restriction}: " + ", ".join(ingredients)
                            )
                        else:
                            st.write(restriction)

        st.info(
            "Your grocery list has been generated automatically from the "
            "selected recipes only. "
            "Open Grocery List to view it."
        )

        # ----------------------------------------------------
        # DOWNLOAD MEAL PLAN AS PDF
        # ----------------------------------------------------

        st.divider()

        st.subheader("📄 Download Your Meal Plan")

        try:

            pdf_data = build_meal_plan_pdf(
                result=result,
                grocery_result=st.session_state.grocery_result,
            )

            st.download_button(
                label="⬇️ Download Meal Plan as PDF",
                data=pdf_data,
                file_name="lebanese_weekly_meal_plan.pdf",
                mime="application/pdf",
                type="primary",
                use_container_width=True,
                key="download_meal_plan_pdf",
            )

        except Exception as error:

            logger.exception(
                "PDF generation failed."
            )

            st.error(
                f"Could not generate the PDF: {error}"
            )





# ============================================================
# GROCERY LIST PAGE
# ============================================================

elif page == "Grocery List":

    st.markdown(
        '<div class="section-label">Shopping assistant</div>',
        unsafe_allow_html=True,
    )

    st.header("🛒 My Grocery List")

    st.write(
        "Everything you need to complete your Lebanese weekly meal plan."
    )

    grocery_result = st.session_state.grocery_result

    if not grocery_result:

        st.info(
            "Your grocery list is not ready yet. "
            "Generate your 7-day Lebanese meal plan first."
        )

        if st.button(
            "Go to Meal Planner",
            type="primary",
            use_container_width=True,
        ):
            st.session_state.main_navigation = "Meal Planner"
            st.rerun()

    else:

        summary = grocery_result.get("summary", {})

        shopping_count = summary.get("shopping_items", 0)
        review_count = summary.get("items_to_review", 0)

        grocery_items = {
            key: value
            for key, value in grocery_result.items()
            if key != "summary"
        }

        st.markdown(
            '<div class="hero-panel">'
            '<div class="hero-kicker">Your shopping overview</div>'
            '<div class="hero-heading">Shop only for what you need.</div>'
            '<div class="hero-copy">'
            'Your shopping list is based on the ingredients required '
            'by your generated meal plan and the quantities available '
            'in your inventory.'
            '</div></div>',
            unsafe_allow_html=True,
        )

        # ----------------------------------------------------
        # SHOPPING SUMMARY
        # ----------------------------------------------------

        col1, col2 = st.columns(2)

        col1.metric(
            "Shopping items",
            shopping_count,
            help="Missing ingredients identified by the grocery generator.",
        )

        col2.metric(
            "Items to review",
            review_count,
            help="Ingredient matches or quantities that need checking.",
        )

        st.divider()

        # ----------------------------------------------------
        # REVIEW WARNING
        # ----------------------------------------------------

        if review_count:

            st.warning(
                f"{review_count} item(s) need your attention. "
                "Review their details before shopping."
            )

        # ----------------------------------------------------
        # GROCERY ITEMS
        # ----------------------------------------------------

        st.subheader("Your shopping list")

        if grocery_items:

            render_grocery_value(grocery_items)

        elif shopping_count == 0:

            st.success(
                "Excellent! Your inventory covers all the ingredients "
                "required by your planned meals."
            )

        else:

            st.info(
                "The grocery generator reported missing items, "
                "but no individual items were returned."
            )

        # ----------------------------------------------------
        # ORIGINAL CALCULATION DETAILS
        # ----------------------------------------------------

        st.divider()

        with st.expander("View grocery calculation details"):

            st.caption(
                "Original results returned by the grocery generator."
            )

            st.json(grocery_result)

        # ----------------------------------------------------
        # PLANNING STATUS
        # ----------------------------------------------------

        st.divider()

        st.subheader("Meal planning status")

        if st.session_state.meal_plan_result:

            st.success(
                "Your weekly Lebanese meal plan is available."
            )

            st.caption(
                "If you change your inventory or generate a new meal plan, "
                "the grocery list will be updated automatically."
            )

        else:

            st.info(
                "Generate a new meal plan to calculate your missing "
                "ingredients again."
            )

# ============================================================
# MY HISTORY PAGE
# ============================================================



elif page == "My History":

    st.markdown(
        '<div class="section-label">Your saved plans</div>',
        unsafe_allow_html=True,
    )
    st.header("🕘 My Planning History")
    st.write(
        "Review previous inventory submissions, weekly meal plans, "
        "and their grocery lists."
    )

    try:
        history_records = fetch_planning_history(limit=25)
    except Exception as error:
        logger.exception("Could not retrieve planning history.")
        history_records = []
        st.error(f"Could not load your planning history: {error}")

    if not history_records:
        st.info(
            "You do not have saved meal plans yet. Generate a weekly meal "
            "plan and it will appear here."
        )
    else:
        st.caption(f"Showing {len(history_records)} most recent saved plan(s).")

        for index, record in enumerate(history_records, start=1):
            created_at = record.get("created_at", "Unknown date")
            display_date = str(created_at).replace("T", " ")[:19]
            plan = record.get("meal_plan") or {}
            summary = plan.get("summary", {}) if isinstance(plan, dict) else {}
            planned_meals = summary.get("planned_meals", "Not available")
            input_metadata = record.get("inventory_input") or {}
            method = (
                input_metadata.get("method", "unknown")
                if isinstance(input_metadata, dict)
                else "unknown"
            )

            with st.container(border=True):
                left, right = st.columns([4, 1])
                with left:
                    st.markdown(f"**Plan {index} · {display_date}**")
                    st.caption(
                        f"Input method: {method} · Planned meals: {planned_meals}"
                    )
                    inventory_count = len(record.get("inventory_items") or [])
                    st.caption(f"Inventory entries saved: {inventory_count}")
                with right:
                    st.button(
    "Restore plan",
    key=f"restore_planning_session_{record.get('id', index)}",
    use_container_width=True,
    on_click=restore_plan_and_navigate,
    args=(record,),
)

                with st.expander("Preview saved grocery list"):
                    st.json(record.get("grocery_list") or {})

