import pandas as pd

# Snapshot reference time: 2026-08-16 11:00:00
SNAPSHOT_TIME = pd.to_datetime("2026-08-16 11:00:00")

def check_cancellation_eligibility(order, account, request_time=None):
    """
    Evaluates order cancellation eligibility and fee.
    Returns: (is_eligible, fee_inr, reason, next_action)
    """
    if request_time is None:
        request_time = SNAPSHOT_TIME
    else:
        request_time = pd.to_datetime(request_time)
        
    status = str(order['status']).upper()
    booked_at = pd.to_datetime(order['booked_at'])
    account_id = account['account_id']
    
    if status == 'DRAFT':
        return True, 0, "The order is in DRAFT status and can be cancelled with no fee.", "confirm_cancellation"
    
    elif status == 'BOOKED':
        # Check custom agreements
        if account_id == 'ACCT-001': # Northstar Logistics
            return True, 0, "Under Northstar Logistics' custom enterprise agreement, cancellation of any BOOKED shipment prior to pickup is free, regardless of booking time.", "confirm_cancellation"
        
        # Standard cancellation policy
        time_elapsed = (request_time - booked_at).total_seconds() / 60.0
        if time_elapsed <= 30.0:
            return True, 0, f"The order was booked {int(time_elapsed)} minutes ago (within the 30-minute grace window), so cancellation is free.", "confirm_cancellation"
        else:
            return True, 250, f"The order was booked {int(time_elapsed)} minutes ago. Since it is past the 30-minute window, a standard cancellation fee of INR 250 applies.", "confirm_cancellation"
            
    elif status == 'PICKED_UP':
        return False, None, "This order has already been picked up. Under standard SOP, picked-up shipments cannot be cancelled. You must request a Return-To-Origin (RTO) workflow.", "return_to_origin"
        
    elif status == 'DELIVERED':
        return False, None, "This order has already been delivered and cannot be cancelled.", "none"
        
    elif status == 'CANCELLED':
        return False, None, "This order has already been cancelled.", "none"
        
    else:
        return False, None, f"Order status is '{status}', which cannot be processed for cancellation.", "none"

def check_service_credit_eligibility(order, account, request_time=None):
    """
    Evaluates if an order is eligible for a failed-pickup service credit.
    Returns: (is_eligible, credit_amount, reason, requires_escalation, escalation_reason)
    """
    if request_time is None:
        request_time = SNAPSHOT_TIME
    else:
        request_time = pd.to_datetime(request_time)
        
    account_id = account['account_id']
    status = str(order['status']).upper()
    pickup_window_end = pd.to_datetime(order['pickup_window_end'])
    pickup_actual_at = pd.to_datetime(order['pickup_actual_at']) if pd.notna(order['pickup_actual_at']) else None
    
    # 1. Determine actual or assumed pickup time
    effective_pickup_time = pickup_actual_at or request_time
    
    # Check if window has ended
    if effective_pickup_time <= pickup_window_end:
        return False, 0, "The pickup occurred (or is scheduled) within the scheduled window. No credit is applicable.", False, None
        
    # Calculate delay in hours
    delay_hours = (effective_pickup_time - pickup_window_end).total_seconds() / 3600.0
    
    # 2. Determine thresholds and credit rules based on account agreement
    if account_id == 'ACCT-002': # LumenWorks
        delay_threshold = 4.0 # LumenWorks custom threshold is 4 hours
        credit_type = 'fixed'
        credit_value = 300
    else:
        delay_threshold = 2.0 # Default threshold is 2 hours
        credit_type = 'percent'
        credit_value = 0.10 # lower of 500 or 10% of shipment fee
        
    # 3. Check for uncertainty or missing data
    carrier_fault = order.get('carrier_fault')
    customer_fault = order.get('customer_fault')
    
    # If the faults are unknown/unspecified
    if pd.isna(carrier_fault) or pd.isna(customer_fault):
        return False, 0, "Eligibility cannot be determined because carrier fault or customer fault is unknown.", True, "Carrier or customer fault status is unknown in the system."
        
    # Check carrier & customer fault values
    if customer_fault == True:
        return False, 0, "The delay was caused by customer fault. No credit is applicable.", False, None
        
    if carrier_fault == False:
        return False, 0, "The carrier was not at fault for the delay. No credit is applicable.", False, None
        
    # 4. Check delay threshold
    if delay_hours <= delay_threshold:
        return False, 0, f"The delay was {delay_hours:.2f} hours, which does not exceed the required threshold of {delay_threshold} hours for this account.", False, None
        
    # 5. Calculate credit amount
    shipment_fee = float(order['shipment_fee_inr'])
    if credit_type == 'fixed':
        credit_amount = float(credit_value)
    else:
        # Default: lower of 500 or 10% of shipment fee
        calculated = 0.10 * shipment_fee
        credit_amount = min(500.0, calculated)
        
    # 6. Check approval threshold (individual credit > 1,000)
    requires_escalation = credit_amount > 1000.0
    escalation_reason = f"Calculated credit of INR {credit_amount:.2f} exceeds the INR 1,000 manager approval threshold." if requires_escalation else None
    
    # Check Northstar aggregate cap warning
    notes = ""
    if account_id == 'ACCT-001':
        notes = " Note: Northstar's service credits are capped at INR 5,000 monthly in aggregate."
        
    reason = f"Eligible for service credit of INR {credit_amount:.2f} (delay of {delay_hours:.2f} hours exceeded threshold of {delay_threshold} hours, carrier fault confirmed).{notes}"
    
    return True, credit_amount, reason, requires_escalation, escalation_reason

def get_support_sla(account_id):
    """
    Returns the support SLA details for the account.
    Returns: (sla_dict, description)
    """
    if account_id == 'ACCT-001': # Northstar
        sla = {'P1': '15 minutes (24x7)', 'P2': '1 hour', 'P3': '8 business hours'}
        desc = "Northstar Logistics Custom Enterprise SLA. Dedicated CSM: Priya Mehta."
        return sla, desc
    elif account_id == 'ACCT-002': # LumenWorks
        sla = {'P1': '2 business hours', 'P2': '4 business hours', 'P3': '2 business days', 'notes': 'No weekend or after-hours coverage'}
        desc = "LumenWorks Custom Growth SLA. Dedicated CSM: Arjun Rao."
        return sla, desc
    elif account_id == 'ACCT-003': # Beacon Retail (Standard plan)
        # Using standard v2 v3 fallback
        sla = {'P1': '8 business hours', 'P2': '2 business days', 'P3': '3 business days'}
        desc = "Standard Plan Support SLA. Dedicated CSM: Neha Kapoor."
        return sla, desc
    elif account_id == 'ACCT-004': # Axis Labs (Enterprise plan, standard Enterprise policies)
        sla = {'P1': '1 hour', 'P2': '4 hours', 'P3': '2 business days'}
        desc = "Standard Enterprise Plan Support SLA. Dedicated CSM: Priya Mehta."
        return sla, desc
    else:
        return {}, "Unknown account support policy."

def check_sla_breach(ticket, account, current_time=None):
    """
    Checks if a ticket has breached its SLA response targets.
    Returns: (has_breached, time_elapsed_mins, target_mins, message)
    """
    if current_time is None:
        current_time = SNAPSHOT_TIME
    else:
        current_time = pd.to_datetime(current_time)
        
    status = str(ticket['status']).lower()
    if status == 'closed':
        return False, 0, 0, "Ticket is closed. No SLA breach."
        
    created_at = pd.to_datetime(ticket['created_at'])
    last_msg_at = pd.to_datetime(ticket['last_customer_message_at']) if pd.notna(ticket['last_customer_message_at']) else created_at
    
    # We check SLA against both creation time (first response target) and last customer message time
    time_since_creation_mins = (current_time - created_at).total_seconds() / 60.0
    time_since_last_msg_mins = (current_time - last_msg_at).total_seconds() / 60.0
    
    # Determine priority and SLA target
    subject = str(ticket['subject']).lower()
    desc = str(ticket['description']).lower()
    
    # Map subject/description to severity (P1, P2, P3)
    if any(k in subject or k in desc for k in ['outage', 'all shipment creation is failing', 'api key', 'security', 'compromised']):
        priority = 'P1'
    elif any(k in subject or k in desc for k in ['bulk upload', 'fails for', 'upload fails', 'degradation']):
        priority = 'P2'
    else:
        priority = 'P3'
        
    sla_targets, _ = get_support_sla(account['account_id'])
    target_str = sla_targets.get(priority, 'N/A')
    
    target_mins = None
    if '15 minute' in target_str:
        target_mins = 15
    elif '1 hour' in target_str:
        target_mins = 60
    elif '2 business hour' in target_str:
        target_mins = 120
    elif '4 hour' in target_str or '4 business hour' in target_str:
        target_mins = 240
    elif '8 hour' in target_str or '8 business hour' in target_str:
        target_mins = 480
    elif '2 business day' in target_str or '2 days' in target_str:
        target_mins = 960 # Assumes standard business support window
    elif '3 business day' in target_str or '3 days' in target_str:
        target_mins = 1440
        
    if target_mins is None:
        return False, time_since_creation_mins, 0, f"No target minutes defined for target '{target_str}'."
        
    # It breaches if either first-response or follow-up response target is exceeded
    has_breached = (time_since_creation_mins > target_mins) or (time_since_last_msg_mins > target_mins)
    
    time_elapsed_mins = max(time_since_creation_mins, time_since_last_msg_mins)
    
    msg = f"Ticket priority detected as {priority} (SLA target: {target_str}). Time since creation: {time_since_creation_mins:.1f} mins, time since last customer message: {time_since_last_msg_mins:.1f} mins."
    if has_breached:
        msg += " SLA BREACHED!"
    else:
        msg += " SLA within limits."
        
    return has_breached, time_elapsed_mins, target_mins, msg
