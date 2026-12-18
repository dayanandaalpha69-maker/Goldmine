import csv
import io
import os

import streamlit as st
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from streamlit.errors import StreamlitSecretNotFoundError
from leads import MAX_RESULTS, LeadResearchError, find_leads


def load_streamlit_secrets() -> None:
    try:
        for key in (
            "PROVIDER",
            "GEMINI_API_KEY",
            "GEMINI_MODEL",
            "GROQ_API_KEY",
            "GROQ_MODEL",
        ):
            if key in st.secrets:
                os.environ[key] = str(st.secrets[key])
    except StreamlitSecretNotFoundError:
        return


load_streamlit_secrets()

from app import (
    SUMMARY_MESSAGE_INTERVAL,
    SYSTEM_PROMPT,
    ask,
    create_model,
    prepare_messages,
    summarize_messages,
)

st.set_page_config(
    page_title="Goldmine Lead Research",
    page_icon="G",
    layout="centered",
)

st.markdown(
    """
    <style>
    .stApp {
        background: #f4f0e8;
    }
    [data-testid="stHeader"] {
        background: rgba(244, 240, 232, 0.85);
    }
    .hero {
        padding: 2.5rem 0 1.25rem;
        border-bottom: 1px solid #d8d0c4;
        margin-bottom: 1.5rem;
    }
    .eyebrow {
        color: #bd5b35;
        font-size: 0.75rem;
        font-weight: 700;
        letter-spacing: 0.12em;
        text-transform: uppercase;
    }
    .hero h1 {
        color: #17231f;
        font-family: Georgia, serif;
        font-size: 3rem;
        line-height: 1;
        margin: 0.35rem 0 0.6rem;
    }
    .hero p {
        color: #5b625e;
        font-size: 1rem;
        margin: 0;
    }
    [data-testid="stChatMessage"] {
        border: 1px solid #ded6ca;
        border-radius: 8px;
        padding: 0.8rem 1rem;
        background: rgba(255, 253, 249, 0.72);
    }
    [data-testid="stChatMessage"]:has([data-testid="chatAvatarIcon-user"]) {
        background: #17231f;
        color: #fffdf9;
        border-color: #17231f;
    }
    [data-testid="stChatInput"] {
        padding-bottom: 1rem;
    }
    </style>
    <div class="hero">
        <div class="eyebrow">Goldmine / Atom Consultancy Services</div>
        <h1>Find your next customer.</h1>
        <p>Research businesses using public web sources.</p>
    </div>
    """,
    unsafe_allow_html=True,
)

with st.sidebar:
    workspace = st.radio("Workspace", ["Lead research", "Chat"])

if workspace == "Lead research":
    st.subheader("Find business leads")
    st.caption(
        "Searches with Gemini and Google Search, then checks public company websites "
        "for role-based business emails and listed phone numbers. Crawling respects robots.txt."
    )
    with st.form("lead_search_form"):
        industry = st.text_input("Industry or service", placeholder="e.g., accounting firms")
        location = st.text_input("Location", placeholder="e.g., Austin, Texas")
        max_results = st.number_input(
            "Maximum companies",
            min_value=1,
            max_value=MAX_RESULTS,
            value=10,
            step=1,
        )
        submitted = st.form_submit_button("Find leads", type="primary")

    if submitted:
        st.session_state.pop("leads", None)
        st.session_state.pop("lead_query", None)
        terms = []
        if industry.strip():
            terms.append(industry.strip())
        if location.strip():
            terms.append(f"in {location.strip()}")
        if not terms:
            st.error("Enter an industry, a location, or both.")
        else:
            query = " ".join(terms + ["business", "official website", "contact"])
            with st.spinner("Searching and checking public company websites..."):
                try:
                    st.session_state.leads = find_leads(
                        query,
                        max_results=int(max_results),
                    )
                    st.session_state.lead_query = query
                except LeadResearchError as error:
                    st.error(str(error))

    if "leads" in st.session_state:
        leads = st.session_state.leads
        st.caption(f"Search: {st.session_state.lead_query}")
        if not leads:
            st.info("No matching public company websites were found.")
        else:
            st.dataframe(leads, use_container_width=True, hide_index=True)
            csv_buffer = io.StringIO()
            writer = csv.DictWriter(csv_buffer, fieldnames=leads[0].keys())
            writer.writeheader()
            writer.writerows(leads)
            st.download_button(
                "Download CSV",
                data=csv_buffer.getvalue(),
                file_name="goldmine-leads.csv",
                mime="text/csv",
            )
else:
    with st.sidebar:
        if st.button("Clear conversation", use_container_width=True):
            st.session_state.messages = [SystemMessage(content=SYSTEM_PROMPT)]
            st.session_state.pop("model_client", None)
            st.rerun()

    if "messages" not in st.session_state:
        st.session_state.messages = [SystemMessage(content=SYSTEM_PROMPT)]

    if "model_client" not in st.session_state:
        try:
            st.session_state.model_client, st.session_state.model_name = create_model()
        except Exception as error:
            st.error(str(error))
            st.stop()

    for message in st.session_state.messages:
        if isinstance(message, SystemMessage):
            continue
        role = "user" if isinstance(message, HumanMessage) else "assistant"
        with st.chat_message(role):
            st.markdown(str(message.content))

    question = st.chat_input("Send a message")
    if question:
        st.session_state.messages.append(HumanMessage(content=question))
        with st.chat_message("user"):
            st.markdown(question)

        with st.chat_message("assistant"):
            with st.spinner("Thinking..."):
                try:
                    response = ask(
                        st.session_state.model_client,
                        st.session_state.model_name,
                        prepare_messages(st.session_state.messages),
                    )
                    st.markdown(response)
                    st.session_state.messages.append(AIMessage(content=response))

                    conversation_message_count = sum(
                        not isinstance(message, SystemMessage)
                        for message in st.session_state.messages
                    )
                    if conversation_message_count % SUMMARY_MESSAGE_INTERVAL == 0:
                        st.session_state.messages = summarize_messages(
                            st.session_state.model_client,
                            st.session_state.model_name,
                            st.session_state.messages,
                        )
                except Exception as error:
                    st.error(str(error))
                    st.session_state.messages.pop()
