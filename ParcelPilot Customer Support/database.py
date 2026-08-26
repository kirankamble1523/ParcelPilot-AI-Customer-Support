import os
import pandas as pd
import streamlit as st

# Base path for the Excel database
EXCEL_PATH = r"c:\Users\kiran Vishnu Kamble\Desktop\ParcelPilot Customer Support\candidate\ParcelPilot_Assessment_Data.xlsx"

# The dataset snapshot timestamp
SNAPSHOT_TIME = pd.to_datetime("2026-08-16 11:00:00")

def load_data(force_reload=False):
    """Loads the database tables into Streamlit session state, or returns them as DataFrames."""
    # Check if streamlit is running and we can use session_state
    use_session = False
    try:
        if st.session_state is not None:
            use_session = True
    except:
        pass

    if use_session and not force_reload:
        if 'accounts_df' in st.session_state and 'orders_df' in st.session_state and 'tickets_df' in st.session_state:
            return (
                st.session_state['accounts_df'],
                st.session_state['orders_df'],
                st.session_state['tickets_df']
            )

    # Read from Excel
    xls = pd.ExcelFile(EXCEL_PATH)
    accounts_df = pd.read_excel(xls, sheet_name='accounts')
    orders_df = pd.read_excel(xls, sheet_name='orders')
    tickets_df = pd.read_excel(xls, sheet_name='tickets')

    # Convert datetime columns
    datetime_cols = {
        'orders': ['booked_at', 'pickup_window_start', 'pickup_window_end', 'pickup_actual_at', 'cancellation_requested_at'],
        'tickets': ['created_at', 'last_customer_message_at']
    }

    for col in datetime_cols['orders']:
        if col in orders_df.columns:
            orders_df[col] = pd.to_datetime(orders_df[col])

    for col in datetime_cols['tickets']:
        if col in tickets_df.columns:
            tickets_df[col] = pd.to_datetime(tickets_df[col])

    # Store in session state if running under Streamlit
    if use_session:
        st.session_state['accounts_df'] = accounts_df
        st.session_state['orders_df'] = orders_df
        st.session_state['tickets_df'] = tickets_df

    return accounts_df, orders_df, tickets_df

def save_data(accounts_df, orders_df, tickets_df):
    """Saves the current state of DataFrames back to the Excel file."""
    # Write back to Excel
    with pd.ExcelWriter(EXCEL_PATH, engine='openpyxl') as writer:
        # First write a basic README sheet
        readme_data = {
            'ParcelPilot AI Agent Assessment - Structured Data': [
                'Dataset snapshot',
                'Currency',
                'Notes',
                'Important'
            ],
            'Unnamed: 1': [
                '2026-08-16 11:00 Asia/Kolkata',
                'INR',
                'This is a synthetic dataset created for a hiring assessment.',
                'Some historical ticket resolutions may be incorrect. Treat them as historical context, not policy authority.'
            ]
        }
        pd.DataFrame(readme_data).to_excel(writer, sheet_name='README', index=False)
        accounts_df.to_excel(writer, sheet_name='accounts', index=False)
        orders_df.to_excel(writer, sheet_name='orders', index=False)
        tickets_df.to_excel(writer, sheet_name='tickets', index=False)

def get_account(account_id):
    """Retrieves account details by account_id."""
    accounts_df, _, _ = load_data()
    acc = accounts_df[accounts_df['account_id'] == account_id]
    if not acc.empty:
        return acc.iloc[0].to_dict()
    return None

def get_order(order_id):
    """Retrieves order details by order_id."""
    _, orders_df, _ = load_data()
    ord_filtered = orders_df[orders_df['order_id'] == order_id]
    if not ord_filtered.empty:
        return ord_filtered.iloc[0].to_dict()
    return None

def get_ticket(ticket_id):
    """Retrieves ticket details by ticket_id."""
    _, _, tickets_df = load_data()
    tkt = tickets_df[tickets_df['ticket_id'] == ticket_id]
    if not tkt.empty:
        return tkt.iloc[0].to_dict()
    return None

def cancel_order_in_db(order_id, cancellation_time=None):
    """Marks an order as CANCELLED and records cancellation time."""
    accounts_df, orders_df, tickets_df = load_data()
    idx = orders_df[orders_df['order_id'] == order_id].index
    if len(idx) > 0:
        orders_df.loc[idx, 'status'] = 'CANCELLED'
        orders_df.loc[idx, 'cancellation_requested_at'] = cancellation_time or SNAPSHOT_TIME
        save_data(accounts_df, orders_df, tickets_df)
        return True
    return False

def create_ticket_in_db(account_id, subject, description, channel='chat', assigned_to='Unassigned', status='open', last_msg_at=None):
    """Creates a new ticket and returns its ticket_id."""
    accounts_df, orders_df, tickets_df = load_data()
    
    # Generate new ticket ID
    existing_nums = []
    for tid in tickets_df['ticket_id'].astype(str):
        if tid.startswith('TKT-'):
            try:
                existing_nums.append(int(tid.split('-')[1]))
            except ValueError:
                pass
    new_num = max(existing_nums) + 1 if existing_nums else 506
    new_id = f"TKT-{new_num}"
    
    new_row = {
        'ticket_id': new_id,
        'account_id': account_id,
        'created_at': SNAPSHOT_TIME,
        'status': status,
        'subject': subject,
        'description': description,
        'channel': channel,
        'assigned_to': assigned_to,
        'last_customer_message_at': last_msg_at or SNAPSHOT_TIME,
        'historical_resolution': None
    }
    
    tickets_df = pd.concat([tickets_df, pd.DataFrame([new_row])], ignore_index=True)
    
    # Update session state if under Streamlit
    try:
        if st.session_state is not None:
            st.session_state['tickets_df'] = tickets_df
    except:
        pass
        
    save_data(accounts_df, orders_df, tickets_df)
    return new_id

def update_ticket_status_in_db(ticket_id, new_status, resolution=None):
    """Updates a ticket's status and optionally its historical resolution."""
    accounts_df, orders_df, tickets_df = load_data()
    idx = tickets_df[tickets_df['ticket_id'] == ticket_id].index
    if len(idx) > 0:
        tickets_df.loc[idx, 'status'] = new_status
        if resolution:
            tickets_df.loc[idx, 'historical_resolution'] = resolution
        save_data(accounts_df, orders_df, tickets_df)
        return True
    return False
