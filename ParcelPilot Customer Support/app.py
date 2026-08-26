import os
import pandas as pd
import streamlit as st


# Configure the Streamlit page layout
st.set_page_config(
    page_title="ParcelPilot Customer Support Portal",
    page_icon="🤖",
    layout="wide",
    initial_sidebar_state="expanded"
)

# Inject Gen Z Dark Theme & Neon CSS
st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap');

/* HIDE STREAMLIT BRANDING AND HEADER DECORATIONS */
#MainMenu {visibility: hidden;}
footer {visibility: hidden;}
header {visibility: hidden;}
.stDeployButton {display:none !important;}

/* Base font and background - Deep slate space vibe */
.stApp {
    background-color: #080b11 !important;
    color: #e2e8f0 !important;
    font-family: 'Inter', sans-serif !important;
}

/* Custom Sleek Scrollbar */
::-webkit-scrollbar {
    width: 6px;
    height: 6px;
}
::-webkit-scrollbar-track {
    background: #080b11;
}
::-webkit-scrollbar-thumb {
    background: #1e293b;
    border-radius: 10px;
}
::-webkit-scrollbar-thumb:hover {
    background: #334155;
}

/* Sidebar styling - Modern glass borders */
[data-testid="stSidebar"] {
    background-color: #04060b !important;
    border-right: 1px solid #1e293b !important;
}

/* Sidebar contents spacing */
.st-emotion-cache-6q9sum {
    padding-top: 2rem !important;
}

/* Header Text - Sleek modern developer white */
h1, h2, h3 {
    color: #f8fafc !important;
    font-weight: 600 !important;
    letter-spacing: -0.025em !important;
    font-family: 'Inter', sans-serif !important;
}

/* Premium Chat Bubbles - Rounded chat boxes */
[data-testid="stChatMessage"] {
    background-color: #0f172a !important;
    border: 1px solid #1e293b !important;
    border-radius: 16px !important;
    padding: 12px 16px !important;
    margin-bottom: 12px !important;
    box-shadow: 0 4px 12px rgba(0, 0, 0, 0.15) !important;
}

/* User Message bubble - subtle dark indigo highlight */
[data-testid="stChatMessage"]:nth-child(even) {
    background-color: #1e1b4b !important;
    border: 1px solid #312e81 !important;
}

/* Assistant Message bubble - clean dark slate */
[data-testid="stChatMessage"]:nth-child(odd) {
    background-color: #0f172a !important;
    border: 1px solid #1e293b !important;
}

/* Input Fields - clean glass style */
input, select, textarea {
    background-color: #0f172a !important;
    border: 1px solid #1e293b !important;
    color: #f8fafc !important;
    border-radius: 8px !important;
    padding: 8px 12px !important;
}

/* Chat Input Styling */
[data-testid="stChatInput"] {
    border: 1px solid #334155 !important;
    border-radius: 14px !important;
    background-color: #0f172a !important;
    box-shadow: 0px 4px 20px rgba(0,0,0,0.3) !important;
}

/* Expander headers - sleek slate glass */
.streamlit-expanderHeader {
    background-color: #0f172a !important;
    border: 1px solid #1e293b !important;
    border-radius: 10px !important;
    padding: 12px !important;
}

/* Collapsible card base */
div[data-testid="stExpander"] {
    border: 1px solid #1e293b !important;
    border-radius: 10px !important;
    background-color: #04060b !important;
    margin-top: 15px !important;
}

/* Tables and Dataframes */
div[data-testid="stDataFrame"] {
    border: 1px solid #1e293b !important;
    border-radius: 10px !important;
    overflow: hidden !important;
    background-color: #04060b !important;
}

/* Custom styling for status tables */
.stDataFrame table {
    border-collapse: collapse !important;
}

/* Toggle Switches */
.stCheckbox, .stToggle {
    color: #cbd5e1 !important;
}

/* Button styling - clean modern gray solid, white text */
div.stButton > button {
    background-color: #f8fafc !important;
    color: #0f172a !important;
    border-radius: 8px !important;
    border: 1px solid #f8fafc !important;
    font-weight: 600 !important;
    padding: 6px 16px !important;
    transition: all 0.15s ease-in-out !important;
    box-shadow: 0px 2px 4px rgba(0, 0, 0, 0.05) !important;
}

div.stButton > button:hover {
    background-color: #e2e8f0 !important;
    border-color: #e2e8f0 !important;
    color: #0f172a !important;
}

/* Custom card metrics / details in sidebar */
div.stAlert {
    background-color: #0c111d !important;
    border: 1px solid #1f293d !important;
    border-radius: 8px !important;
}
</style>
""", unsafe_allow_html=True)


# Import backend modules
from database import load_data, get_account, save_data, SNAPSHOT_TIME
from policies import get_support_sla, check_sla_breach
import chatbot_engine

# Initialize database in session state
accounts_df, orders_df, tickets_df = load_data()

# ----------------- SIDEBAR -----------------
st.sidebar.title("🛠️ Support Portal Settings")
genz_mode = st.sidebar.toggle("✨ Gen Z Tone (No Cap)", value=True)

# 1. API Key configuration in Session State
st.sidebar.subheader("🔑 Gemini API Configuration")
session_api_key = st.sidebar.text_input(
    "Enter Gemini API Key (Optional)",
    value=os.environ.get("GEMINI_API_KEY", ""),
    type="password",
    help="Provide an API key to enable AI-powered natural language responses. If left blank, the portal runs in Deterministic Policy Mode."
)

# Update the engine's active API key status dynamically
if session_api_key:
    os.environ["GEMINI_API_KEY"] = session_api_key
    import google.generativeai as genai
    try:
        genai.configure(api_key=session_api_key)
        chatbot_engine.IS_AI_ACTIVE = True
        st.sidebar.success("🤖 AI-Powered Mode Active!")
    except Exception as e:
        st.sidebar.error(f"Error initializing API: {e}")
        chatbot_engine.IS_AI_ACTIVE = False
else:
    # If key is cleared
    if "GEMINI_API_KEY" in os.environ:
        del os.environ["GEMINI_API_KEY"]
    chatbot_engine.IS_AI_ACTIVE = False
    st.sidebar.info("⚙️ Deterministic Policy Mode active.")

# 2. Account Selector
st.sidebar.subheader("🏢 Customer Account Context")
account_options = accounts_df['account_id'].tolist()
account_labels = {row['account_id']: f"{row['account_name']} ({row['account_id']})" 
                  for _, row in accounts_df.iterrows()}

# Initialize selected account index in session state if not present
if 'selected_account_id' not in st.session_state:
    st.session_state['selected_account_id'] = account_options[0]

# Selected Account ID dropdown
selected_acc_id = st.sidebar.selectbox(
    "Select Active Customer Account",
    options=account_options,
    format_func=lambda x: account_labels.get(x, x),
    key="selectbox_account_id"
)

# Detect if the account changed and reset chat history if so
if selected_acc_id != st.session_state['selected_account_id']:
    st.session_state['selected_account_id'] = selected_acc_id
    st.session_state['chat_history'] = []

# Fetch active account details
account_details = get_account(selected_acc_id)

# Display Account Metadata
st.sidebar.markdown(f"### Account Details")
st.sidebar.write(f"**Customer Name:** {account_details['account_name']}")
st.sidebar.write(f"**Plan Tier:** `{account_details['plan']}`")
st.sidebar.write(f"**Dedicated CSM:** {account_details['csm']}")
st.sidebar.write(f"**Premium Support:** {'✅ Yes' if account_details['premium_support'] else '❌ No'}")

if pd.notna(account_details['notes']):
    st.sidebar.info(f"**Account Notes:**\n{account_details['notes']}")

# Support SLA Targets card
sla_targets, sla_desc = get_support_sla(selected_acc_id)
st.sidebar.markdown("---")
st.sidebar.subheader("🕒 Support SLA Targets")
for k, v in sla_targets.items():
    if k != 'notes':
        st.sidebar.write(f"- **{k}**: {v}")
if 'notes' in sla_targets:
    st.sidebar.caption(f"*{sla_targets['notes']}*")

# Database Reset button
st.sidebar.markdown("---")
st.sidebar.subheader("🔄 Database Controls")
if st.sidebar.button("Reset Database to Initial State", use_container_width=True):
    load_data(force_reload=True)
    st.session_state['chat_history'] = []
    st.sidebar.success("Database and chat history reset completed!")
    st.rerun()

# ----------------- MAIN LAYOUT -----------------
st.title("📦 ParcelPilot Customer Support Portal")
st.caption(f"🕒 System Reference Time: **{SNAPSHOT_TIME.strftime('%Y-%m-%d %H:%M:%S')}** (Asia/Kolkata)")

# Centered layout using columns
left_spacer, center_col, right_spacer = st.columns([1, 4, 1])

# Initialize chat history if not present
if 'chat_history' not in st.session_state:
    st.session_state['chat_history'] = []

# ----------------- CENTER COLUMN: CHATBOT & COLLAPSIBLE DASHBOARD -----------------
with center_col:
    st.markdown("### 💬 ParcelPilot Support Assistant")
    
    # Chat container with fixed scroll height
    chat_container = st.container(height=500)
    
    # Display welcome message if history is empty
    if not st.session_state['chat_history']:
        with chat_container:
            with st.chat_message("assistant"):
                if genz_mode:
                    welcome_text = (
                        f"Yo! Welcome to the ParcelPilot chat, bestie! 💅 I am your support helper for **{account_details['account_name']}** (Plan: {account_details['plan']}).\n\n"
                        f"I can help you slay with:\n"
                        f"- 📦 **Order Cancellations** (e.g., 'cancel ORD-1001')\n"
                        f"- 💰 **Service Credits for delays** (e.g., 'check credit for ORD-2002')\n"
                        f"- 🎫 **Ticket Status & SLA checks** (e.g., 'status TKT-501')\n"
                        f"- 📄 **Policy & SLA queries** (e.g., 'what is our support SLA?', 'what is our cancellation policy?')\n"
                        f"- 🚨 **Reporting security incidents** (e.g., 'I exposed our API key')\n\n"
                        f"What's the tea? How can I help you slay today?"
                    )
                else:
                    welcome_text = (
                        f"Hello! I am your ParcelPilot Support Assistant for **{account_details['account_name']}** (Plan: {account_details['plan']}).\n\n"
                        f"I can help you with:\n"
                        f"- 📦 **Order Cancellations** (e.g., 'cancel ORD-1001')\n"
                        f"- 💰 **Service Credits for delays** (e.g., 'check credit for ORD-2002')\n"
                        f"- 🎫 **Ticket Status and SLA checks** (e.g., 'status TKT-501')\n"
                        f"- 📄 **Policy & SLA queries** (e.g., 'what is our support SLA?', 'what is our cancellation policy?')\n"
                        f"- 🚨 **Reporting security incidents** (e.g., 'I exposed our API key')\n\n"
                        f"How can I assist you today?"
                    )
                st.markdown(welcome_text)
                
    # Display existing chat messages
    for msg in st.session_state['chat_history']:
        with chat_container:
            with st.chat_message(msg["role"]):
                st.markdown(msg["content"])
                
    # User Input
    if user_input := st.chat_input("Type your question here..."):
        # Display user message in chat
        with chat_container:
            with st.chat_message("user"):
                st.markdown(user_input)
        
        # Append user message to history
        st.session_state['chat_history'].append({"role": "user", "content": user_input})
        
        # Process message using engine
        with st.spinner("Processing request..."):
            response_text, action = chatbot_engine.process_message(
                user_input, 
                selected_acc_id, 
                st.session_state['chat_history'],
                genz_mode=genz_mode
            )
            
        # Display bot response
        with chat_container:
            with st.chat_message("assistant"):
                st.markdown(response_text)
                
        # Append bot response to history
        st.session_state['chat_history'].append({"role": "assistant", "content": response_text})
        
        # Execute side-effects from chatbot action if any
        if action["type"] != "none":
            # For actions that mutate the DB, we reload from session state to reflect updates in the UI
            st.toast(f"Action Executed: {action['type'].upper()} on {action['target_id']}", icon="ℹ️")
            st.rerun()

    # ----------------- COLLAPSIBLE DASHBOARD -----------------
    st.markdown("---")
    with st.expander("📊 View Account Dashboard (Shipments & Tickets)"):
        # Reload tables from session state to ensure up-to-date values
        accs, ords, tkts = load_data()
    
        # Filter for the active account
        my_orders = ords[ords['account_id'] == selected_acc_id].copy()
        my_tickets = tkts[tkts['account_id'] == selected_acc_id].copy()
    
        tab_orders, tab_tickets, tab_policy = st.tabs(["📦 Shipments & Orders", "🎫 Support Tickets", "📄 Policies Reference"])
    
        # 1. Orders Tab
        with tab_orders:
            st.subheader("Order & Shipment History")
            if not my_orders.empty:
                # Format orders table for presentation
                display_orders = my_orders.copy()
                # Clean up display columns
                display_orders['shipment_fee_inr'] = display_orders['shipment_fee_inr'].apply(lambda x: f"INR {x:,.2f}")
                display_orders['carrier_fault'] = display_orders['carrier_fault'].apply(lambda x: "⚠️ Yes" if x == True else ("No" if x == False else "-"))
                display_orders['customer_fault'] = display_orders['customer_fault'].apply(lambda x: "❌ Yes" if x == True else ("No" if x == False else "-"))
            
                # Format datetime columns
                date_cols = ['booked_at', 'pickup_window_start', 'pickup_window_end', 'pickup_actual_at', 'cancellation_requested_at']
                for c in date_cols:
                    if c in display_orders.columns:
                        display_orders[c] = display_orders[c].apply(lambda x: x.strftime('%Y-%m-%d %H:%M') if pd.notna(x) else "-")
                    
                st.dataframe(
                    display_orders[['order_id', 'carrier', 'status', 'booked_at', 'pickup_window_end', 'pickup_actual_at', 'shipment_fee_inr', 'carrier_fault', 'customer_fault', 'cancellation_requested_at', 'notes']],
                    hide_index=True,
                    use_container_width=True
                )
            else:
                st.info("No orders found for this account.")
            
        # 2. Tickets Tab
        with tab_tickets:
            st.subheader("Support Tickets & SLA Compliance")
            if not my_tickets.empty:
                # Analyze SLA status for each ticket
                ticket_analysis = []
                for _, row in my_tickets.iterrows():
                    has_breached, elapsed, target, msg = check_sla_breach(row, account_details)
                
                    # Check status styling
                    if row['status'].lower() == 'closed':
                        sla_status = "✅ Resolved"
                    elif has_breached:
                        sla_status = "🚨 SLA Breached"
                    else:
                        sla_status = "🟢 SLA Compliant"
                    
                    ticket_analysis.append({
                        "Ticket ID": row['ticket_id'],
                        "Subject": row['subject'],
                        "Status": row['status'].upper(),
                        "SLA Status": sla_status,
                        "Assigned To": row['assigned_to'],
                        "Created At": row['created_at'].strftime('%Y-%m-%d %H:%M') if pd.notna(row['created_at']) else "-",
                        "Last Customer Message": row['last_customer_message_at'].strftime('%Y-%m-%d %H:%M') if pd.notna(row['last_customer_message_at']) else "-",
                        "SLA Target Message": msg,
                        "Historical Resolution": row['historical_resolution'] if pd.notna(row['historical_resolution']) else "-"
                    })
                
                st.dataframe(
                    pd.DataFrame(ticket_analysis),
                    hide_index=True,
                    use_container_width=True
                )
            else:
                st.info("No support tickets found for this account.")
            
        # 3. Policies Tab
        with tab_policy:
            st.subheader("Policies & SOP Guide")
        
            # Displays the custom agreements or default policies
            st.markdown("#### 1. Cancellation Policy")
            if selected_acc_id == 'ACCT-001':
                st.markdown(
                    "**Custom Enterprise Agreement Waiver**: Northstar Logistics has a custom waiver. "
                    "Cancellations of any `BOOKED` orders are **free of charge (INR 0)**, regardless of duration since booking. "
                    "Cancellations after pickup are not supported; return-to-origin applies."
                )
            else:
                st.markdown(
                    "**Standard Policy (SOP v4)**:\n"
                    "- **DRAFT**: Cancel at any time for **INR 0**.\n"
                    "- **BOOKED (not yet picked up)**: Cancellation within 30 minutes of booking is **free (INR 0)**. "
                    "After 30 minutes, a cancellation fee of **INR 250** applies.\n"
                    "- **PICKED_UP / DELIVERED**: Cannot be cancelled. Picked up orders require return-to-origin (RTO) workflow."
                )
            
            st.markdown("#### 2. Service Credit Policy (Delayed Pickups)")
            if selected_acc_id == 'ACCT-002':
                st.markdown(
                    "**Custom Growth Agreement**: LumenWorks has a custom service credit policy.\n"
                    "- **Delay Threshold**: > **4 hours** past the scheduled pickup window end.\n"
                    "- **Carrier Fault**: Must be carrier fault, and customer must not be at fault.\n"
                    "- **Credit**: **Fixed INR 300** credit per incident (replaces default percentage-based credit)."
                )
            else:
                notes = ""
                if selected_acc_id == 'ACCT-001':
                    notes = "\n- **Northstar Aggregate Cap**: Monthly aggregate service credits are capped at **INR 5,000**."
                st.markdown(
                    f"**Standard Policy (SOP v4)**:\n"
                    f"- **Delay Threshold**: > **2 hours** past the scheduled pickup window end.\n"
                    f"- **Carrier Fault**: Must be carrier fault, and customer must not be at fault.\n"
                    f"- **Credit**: Lower of **INR 500** or **10%** of the shipment fee.{notes}\n"
                    f"- **Approvals**: Individual credits above **INR 1,000** require manager approval (escalation)."
                )
            
            st.markdown("#### 3. Support SLAs (Response Targets)")
            st.markdown(f"**Policy Type:** {sla_desc}")
            for k, v in sla_targets.items():
                if k != 'notes':
                    st.markdown(f"- **{k}**: {v}")
