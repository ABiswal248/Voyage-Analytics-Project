from datetime import date

import joblib
import pandas as pd
import streamlit as st

from src.data_access import (
    ROOT,
    read_table,
    store_prediction,
    store_recommendation,
)

MODEL_PATH = ROOT / "artifacts" / "flight_price_model.joblib"


@st.cache_resource
def load_flight_model():
    """Load the trained flight-price model once per Streamlit session."""
    if not MODEL_PATH.exists():
        raise FileNotFoundError(f"Flight model not found: {MODEL_PATH}")
    return joblib.load(MODEL_PATH)


st.set_page_config(
    page_title="Voyage Analytics",
    page_icon="✈️",
    layout="wide",
)
st.title("Voyage Analytics")
st.caption("Travel analytics, flight-price estimation, and hotel recommendations")

tab1, tab2, tab3 = st.tabs(
    ["Flight Price Prediction", "Hotel Recommendation", "Data Insights"]
)

with tab1:
    st.subheader("Estimate a flight price")

    try:
        flights = read_table("flights", "flights.csv")
        flights = flights.rename(
            columns={
                "from": "from_location",
                "to": "to_location",
                "flightType": "flight_type",
                "time": "travel_time",
                "date": "travel_date",
            }
        )
        origins = sorted(flights["from_location"].dropna().unique().tolist())
        destinations = sorted(flights["to_location"].dropna().unique().tolist())
        types = sorted(flights["flight_type"].dropna().unique().tolist())
        agencies = sorted(flights["agency"].dropna().unique().tolist())
    except Exception as exc:
        st.error(f"Cannot load flights data: {exc}")
        origins = destinations = types = agencies = []

    if not all([origins, destinations, types, agencies]):
        st.warning("Flight prediction inputs are unavailable because flight data could not be loaded.")
    else:
        with st.form("flight_form"):
            col1, col2 = st.columns(2)
            origin = col1.selectbox("Origin", origins)
            destination = col2.selectbox("Destination", destinations)
            flight_type = col1.selectbox("Flight type", types)
            agency = col2.selectbox("Agency", agencies)
            travel_time = st.number_input(
                "Travel time (dataset units)",
                min_value=0.01,
                value=1.5,
                step=0.1,
            )
            distance = st.number_input(
                "Distance (dataset units)",
                min_value=0.01,
                value=500.0,
                step=10.0,
            )
            travel_date = st.date_input("Travel date", value=date.today())
            submit = st.form_submit_button("Predict price")

        if submit:
            try:
                bundle = load_flight_model()
                travel_dt = pd.to_datetime(travel_date, errors="raise")

                prediction_payload = {
                    "from_location": origin,
                    "to_location": destination,
                    "flight_type": flight_type,
                    "agency": agency,
                    "travel_time": float(travel_time),
                    "distance": float(distance),
                }

                model_row = pd.DataFrame(
                    [{
                        **prediction_payload,
                        "travel_year": travel_dt.year,
                        "travel_month": travel_dt.month,
                        "travel_day": travel_dt.day,
                    }],
                    columns=bundle["features"],
                )

                predicted_price = float(
                    bundle["model"].predict(model_row)[0]
                )

                st.success(
                    f"Estimated price: {predicted_price:.2f} "
                    "(dataset units)"
                )

                try:
                    saved = store_prediction(
                        prediction_payload,
                        round(predicted_price, 2),
                    )
                except Exception:
                    saved = False

                st.caption(
                    f"Prediction history stored in MySQL: {saved}"
                )

            except FileNotFoundError as exc:
                st.error(str(exc))
            except Exception as exc:
                st.error(
                    f"Flight prediction failed: "
                    f"{type(exc).__name__}: {exc}"
                )

with tab2:
    st.subheader("Find a hotel recommendation")

    try:
        hotels = read_table("hotels", "hotels.csv")
        hotels = hotels.rename(columns={"name": "hotel_name", "date": "travel_date"})
        places = sorted(hotels["place"].dropna().unique().tolist())
    except Exception as exc:
        st.error(f"Cannot load hotels data: {exc}")
        hotels = pd.DataFrame()
        places = []

    if not places:
        st.warning("Hotel data is unavailable.")
    else:
        with st.form("hotel_form"):
            col1, col2, col3 = st.columns(3)
            selected_place = col1.selectbox("Destination city", places)
            max_price = col2.number_input(
                "Max price per night",
                min_value=1.0,
                value=float(hotels["price"].median()),
                step=10.0,
            )
            min_days = col3.number_input(
                "Minimum stay (days)",
                min_value=1,
                value=2,
                step=1,
            )
            search_hotels = st.form_submit_button("Recommend hotels")

        if search_hotels:
            filtered = hotels[
                (hotels["place"] == selected_place)
                & (hotels["price"] <= max_price)
                & (hotels["days"] >= min_days)
            ].copy()

            if filtered.empty:
                st.info("No hotels matched your budget and stay filters. Try increasing the max price.")
            else:
                summary = (
                    filtered.groupby(["hotel_name", "place"], as_index=False)
                    .agg(
                        avg_price=("price", "mean"),
                        avg_days=("days", "mean"),
                        avg_total=("total", "mean"),
                        stays_recorded=("hotel_name", "count"),
                    )
                    .sort_values(by=["avg_price", "stays_recorded"], ascending=[True, False])
                )
                summary["avg_price"] = summary["avg_price"].round(2)
                summary["avg_days"] = summary["avg_days"].round(1)
                summary["avg_total"] = summary["avg_total"].round(2)

                st.success(f"Found {len(summary)} matching hotel(s) in {selected_place}:")
                st.dataframe(summary, use_container_width=True)

                top_hotel = summary.iloc[0]
                try:
                    saved = store_recommendation(
                        {
                            "place": selected_place,
                            "max_price": float(max_price),
                            "min_days": int(min_days),
                        },
                        top_hotel["hotel_name"],
                    )
                except Exception:
                    saved = False
                st.caption(f"Top recommendation stored in MySQL: {saved}")

with tab3:
    st.subheader("Travel Data Insights")

    try:
        flights_df = read_table("flights", "flights.csv")
        hotels_df = read_table("hotels", "hotels.csv")
        users_df = read_table("users", "users.csv")

        m1, m2, m3, m4 = st.columns(4)
        m1.metric("Total Flights", f"{len(flights_df):,}")
        m2.metric("Total Hotel Bookings", f"{len(hotels_df):,}")
        m3.metric("Total Users", f"{len(users_df):,}")
        m4.metric("Avg Flight Price", f"{flights_df['price'].mean():.2f}")

        st.divider()
        c1, c2 = st.columns(2)

        with c1:
            st.markdown("**Average Flight Price by Airline Agency**")
            agency_avg = (
                flights_df.groupby("agency")["price"]
                .mean()
                .sort_values(ascending=False)
            )
            st.bar_chart(agency_avg)

        with c2:
            st.markdown("**Average Hotel Price by City**")
            city_avg = (
                hotels_df.groupby("place")["price"]
                .mean()
                .sort_values(ascending=False)
            )
            st.bar_chart(city_avg)

        st.markdown("**Top 10 Busiest Flight Routes**")
        flights_df = flights_df.rename(columns={"from": "from_location", "to": "to_location"})
        top_routes = (
            flights_df.groupby(["from_location", "to_location"])
            .size()
            .reset_index(name="flight_count")
            .sort_values(by="flight_count", ascending=False)
            .head(10)
        )
        st.dataframe(top_routes, use_container_width=True)

    except Exception as exc:
        st.error(f"Could not load data insights: {exc}")

    try:
        flights = read_table("flights", "flights.csv")
        flights = flights.rename(
            columns={
                "from": "from_location",
                "to": "to_location",
                "flightType": "flight_type",
                "time": "travel_time",
                "date": "travel_date",
            }
        )
        origins = sorted(flights["from_location"].dropna().unique().tolist())
        destinations = sorted(flights["to_location"].dropna().unique().tolist())
        types = sorted(flights["flight_type"].dropna().unique().tolist())
        agencies = sorted(flights["agency"].dropna().unique().tolist())
    except Exception as exc:
        st.error(f"Cannot load flights data: {exc}")
        origins = destinations = types = agencies = []

    if not all([origins, destinations, types, agencies]):
        st.warning("Flight prediction inputs are unavailable because flight data could not be loaded.")
    else:
        with st.form("flight_form"):
            col1, col2 = st.columns(2)
            origin = col1.selectbox("Origin", origins)
            destination = col2.selectbox("Destination", destinations)
            flight_type = col1.selectbox("Flight type", types)
            agency = col2.selectbox("Agency", agencies)
            travel_time = st.number_input(
                "Travel time (dataset units)",
                min_value=0.01,
                value=1.5,
                step=0.1,
            )
            distance = st.number_input(
                "Distance (dataset units)",
                min_value=0.01,
                value=500.0,
                step=10.0,
            )
            travel_date = st.date_input("Travel date", value=date.today())
            submit = st.form_submit_button("Predict price")

        if submit:
            try:
                bundle = load_flight_model()
                travel_dt = pd.to_datetime(travel_date, errors="raise")

                prediction_payload = {
                    "from_location": origin,
                    "to_location": destination,
                    "flight_type": flight_type,
                    "agency": agency,
                    "travel_time": float(travel_time),
                    "distance": float(distance),
                }

                model_row = pd.DataFrame(
                    [{
                        **prediction_payload,
                        "travel_year": travel_dt.year,
                        "travel_month": travel_dt.month,
                        "travel_day": travel_dt.day,
                    }],
                    columns=bundle["features"],
                )

                predicted_price = float(
                    bundle["model"].predict(model_row)[0]
                )

                st.success(
                    f"Estimated price: {predicted_price:.2f} "
                    "(dataset units)"
                )

                try:
                    saved = store_prediction(
                        prediction_payload,
                        round(predicted_price, 2),
                    )
                except Exception:
                    saved = False

                st.caption(
                    f"Prediction history stored in MySQL: {saved}"
                )

            except FileNotFoundError as exc:
                st.error(str(exc))
            except Exception as exc:
                st.error(
                    f"Flight prediction failed: "
                    f"{type(exc).__name__}: {exc}"
                )
