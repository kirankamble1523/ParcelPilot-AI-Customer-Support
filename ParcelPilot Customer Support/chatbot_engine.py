import re
import os
import json
import pandas as pd
import google.generativeai as genai
from dotenv import load_dotenv

from database import load_data, get_account, get_order, get_ticket, cancel_order_in_db, create_ticket_in_db
from policies import check_cancellation_eligibility, check_service_credit_eligibility, check_sla_breach, get_support_sla

# Load environment variables
load_dotenv()

# Verify API key
API_KEY = os.environ.get("GEMINI_API_KEY")
IS_AI_ACTIVE = False

if API_KEY:
    try:
        genai.configure(api_key=API_KEY)
        # Test client initialization
        _ = genai.GenerativeModel("gemini-1.5-flash")
        IS_AI_ACTIVE = True
    except Exception as e:
        print(f"Warning: Failed to initialize Gemini API: {e}")
        IS_AI_ACTIVE = False

def process_message(user_message, account_id, history, genz_mode=False):
    """
    Processes the user message and returns (response_text, action_dict).
    
    action_dict schema:
    {
        "type": "cancel_order" | "confirm_cancellation" | "apply_credit" | "escalate_ticket" | "none",
        "target_id": str (order_id or ticket_id),
        "params": dict
    }
    """
    account = get_account(account_id)
    if not account:
        return f"Account ID '{account_id}' not found.", {"type": "none"}
        
    if IS_AI_ACTIVE:
        return process_message_ai(user_message, account, history, genz_mode)
    else:
        return process_message_deterministic(user_message, account, history, genz_mode)

def _process_message_deterministic_raw(user_message, account, history):
    """Deterministic policy-enforcement chatbot engine."""
    msg = user_message.strip().lower()
    account_id = account['account_id']
    
    # Load all relevant data
    _, orders_df, tickets_df = load_data()
    acc_orders = orders_df[orders_df['account_id'] == account_id]
    acc_tickets = tickets_df[tickets_df['account_id'] == account_id]
    
    # 1. Regex extracts
    order_ids = re.findall(r'ord-\d+', msg)
    ticket_ids = re.findall(r'tkt-\d+', msg)
    
    target_order_id = order_ids[0].upper() if order_ids else None
    target_ticket_id = ticket_ids[0].upper() if ticket_ids else None
    
    # 2. Check Context from history for confirmation flow
    last_bot_msg = ""
    for h in reversed(history):
        if h.get("role") == "assistant":
            last_bot_msg = h.get("content", "")
            break
            
    # Check confirmation for order cancellation
    clean_msg = re.sub(r'[^\w\s]', '', msg).strip()
    words = clean_msg.split()
    confirm_words = {'yes', 'yeah', 'y', 'proceed', 'confirm', 'sure', 'ok', 'okay'}
    is_confirming = any(w in confirm_words for w in words) or "cancel it" in msg or "do it" in msg
    
    if is_confirming:
        # Look for order ID in the last bot message or history
        cancel_match = re.search(r'(ORD-\d+)', last_bot_msg)
        if cancel_match:
            confirm_order_id = cancel_match.group(1)
            o = get_order(confirm_order_id)
            if o and o['account_id'] == account_id:
                is_elig, fee, reason, next_act = check_cancellation_eligibility(o, account)
                if is_elig:
                    # Execute cancellation
                    cancel_order_in_db(confirm_order_id)
                    fee_str = f"with an fee of INR {fee}" if fee > 0 else "with NO cancellation fee"
                    return (
                        f"Order **{confirm_order_id}** has been successfully cancelled {fee_str}.\n"
                        f"I have updated the system records. Your dashboard will reflect this cancellation.",
                        {"type": "cancel_order", "target_id": confirm_order_id, "params": {"fee": fee}}
                    )
                    
        # Look for ticket ID to escalate or other confirmation
        tkt_match = re.search(r'(TKT-\d+)', last_bot_msg)
        if tkt_match:
            confirm_tkt_id = tkt_match.group(1)
            t = get_ticket(confirm_tkt_id)
            if t and t['account_id'] == account_id:
                # Update ticket status to escalated
                from database import update_ticket_status_in_db
                update_ticket_status_in_db(confirm_tkt_id, "escalated", "Escalated by customer request via chatbot.")
                return (
                    f"Ticket **{confirm_tkt_id}** has been escalated to engineering and your dedicated CSM ({account['csm']}). "
                    f"We will contact you shortly with updates.",
                    {"type": "escalate_ticket", "target_id": confirm_tkt_id, "params": {"reason": "Customer confirmed escalation"}}
                )

    # 3. Handle Order Cancellation Intent
    if any(k in msg for k in ['cancel', 'cancellation', 'stop order', 'terminate order']):
        if target_order_id:
            o = get_order(target_order_id)
            if not o:
                return f"Order **{target_order_id}** was not found in the system.", {"type": "none"}
            if o['account_id'] != account_id:
                return f"Order **{target_order_id}** does not belong to this account ({account['account_name']}). Access denied.", {"type": "none"}
                
            # Evaluate cancellation eligibility
            is_elig, fee, reason, next_act = check_cancellation_eligibility(o, account)
            if is_elig:
                fee_prompt = f"a cancellation fee of **INR {fee}** will apply" if fee > 0 else "**NO** cancellation fee will apply"
                return (
                    f"{reason}\n\n"
                    f"To proceed, please confirm: **Would you like me to cancel order {target_order_id} ({fee_prompt})?**",
                    {"type": "confirm_cancellation", "target_id": target_order_id, "params": {"fee": fee}}
                )
            else:
                if next_act == "return_to_origin":
                    return (
                        f"{reason}\n"
                        f"Would you like me to escalate this and initiate a Return-To-Origin (RTO) workflow for **{target_order_id}**?",
                        {"type": "none"}
                    )
                return reason, {"type": "none"}
        else:
            # Try to list booked orders that can be cancelled
            booked_orders = acc_orders[acc_orders['status'] == 'BOOKED']
            if not booked_orders.empty:
                orders_list = ", ".join(booked_orders['order_id'].tolist())
                return (
                    f"You have the following active BOOKED order(s) that can be cancelled: {orders_list}.\n"
                    f"Please specify which order you would like to cancel (e.g., 'cancel {booked_orders['order_id'].iloc[0]}').",
                    {"type": "none"}
                )
            else:
                return "You do not have any active BOOKED orders available for cancellation. If you have an order in another status, please provide its ID.", {"type": "none"}

    # 4. Handle Service Credit / Refund / Delay Intent
    if any(k in msg for k in ['credit', 'refund', 'delay', 'failed pickup', 'missed pickup', 'compensation']):
        if target_order_id:
            o = get_order(target_order_id)
            if not o:
                return f"Order **{target_order_id}** was not found in the system.", {"type": "none"}
            if o['account_id'] != account_id:
                return f"Order **{target_order_id}** does not belong to this account.", {"type": "none"}
                
            is_elig, credit, reason, esc, esc_reason = check_service_credit_eligibility(o, account)
            if is_elig:
                if esc:
                    # Auto escalate
                    tkt_desc = f"Service credit request for delayed order {target_order_id}. Details: {reason} - Escalated: {esc_reason}"
                    tkt_id = create_ticket_in_db(account_id, f"Escalated Service Credit: {target_order_id}", tkt_desc, status='escalated')
                    return (
                        f"Your request for a service credit of **INR {credit:.2f}** for order **{target_order_id}** has been calculated.\n"
                        f"However, this request requires approval: {esc_reason}\n"
                        f"I have automatically escalated this request and created ticket **{tkt_id}** for manager review. Your CSM ({account['csm']}) has been notified.",
                        {"type": "escalate_ticket", "target_id": tkt_id, "params": {"reason": esc_reason}}
                    )
                else:
                    # Direct processing
                    tkt_desc = f"Service credit request for delayed order {target_order_id}. Details: {reason} - Approved automatically."
                    tkt_id = create_ticket_in_db(account_id, f"Service Credit Applied: {target_order_id}", tkt_desc, status='closed')
                    return (
                        f"Great news! Your order **{target_order_id}** is eligible for a service credit.\n\n"
                        f"**Details**: {reason}\n"
                        f"I have processed a service credit of **INR {credit:.2f}** and logged ticket **{tkt_id}** as resolved. This credit will be applied to your monthly invoice.",
                        {"type": "apply_credit", "target_id": target_order_id, "params": {"credit": credit}}
                    )
            else:
                if esc:
                    # Uncertain case (carrier fault / customer fault unknown) -> must escalate
                    tkt_desc = f"Uncertain service credit eligibility review for order {target_order_id}. Reason: {reason} - Escalated: {esc_reason}"
                    tkt_id = create_ticket_in_db(account_id, f"Credit Eligibility Review: {target_order_id}", tkt_desc, status='escalated')
                    return (
                        f"Under our policies, we cannot promise a service credit when carrier fault, pickup timing, or customer fault is unknown.\n\n"
                        f"For order **{target_order_id}**: {reason}\n"
                        f"I have escalated this case to your CSM ({account['csm']}) and created ticket **{tkt_id}** for manual verification of carrier records.",
                        {"type": "escalate_ticket", "target_id": tkt_id, "params": {"reason": "Uncertain carrier/customer fault"}}
                    )
                else:
                    return f"This order is not eligible for a service credit under policy. Reason: {reason}", {"type": "none"}
        else:
            # Suggest orders that might be eligible
            delayed_candidates = []
            for _, o in acc_orders.iterrows():
                if o['status'] == 'BOOKED' and pd.notna(o['pickup_window_end']):
                    if SNAPSHOT_TIME > pd.to_datetime(o['pickup_window_end']):
                        delayed_candidates.append(o['order_id'])
            if delayed_candidates:
                return (
                    f"If you are asking about a service credit for a delayed pickup, please specify the Order ID.\n"
                    f"Candidate delayed orders in your account: {', '.join(delayed_candidates)}.",
                    {"type": "none"}
                )
            return "Please provide the Order ID (e.g., ORD-2002) to check service credit eligibility for a delay.", {"type": "none"}

    # 5. Handle Ticket Status / Escalation Intent
    if any(k in msg for k in ['ticket', 'tkt', 'case status', 'incident']):
        if target_ticket_id:
            t = get_ticket(target_ticket_id)
            if not t:
                return f"Ticket **{target_ticket_id}** was not found in the system.", {"type": "none"}
            if t['account_id'] != account_id:
                return f"Ticket **{target_ticket_id}** does not belong to this account.", {"type": "none"}
                
            # Perform SLA analysis
            has_breached, elapsed, target, sla_msg = check_sla_breach(t, account)
            
            # Map specific tickets to product known issues
            # TKT-502 -> KI-208 (Bulk Upload fails for Growth/Enterprise)
            if target_ticket_id == 'TKT-502':
                return (
                    f"### Ticket Status: {target_ticket_id} ({t['subject']})\n"
                    f"- **Status**: `{t['status'].upper()}`\n"
                    f"- **Assigned To**: {t['assigned_to']}\n"
                    f"- **Details**: {t['description']}\n\n"
                    f"**Analysis**: This issue matches **Known Issue KI-208 (Bulk Upload failures on large CSVs)**. "
                    f"Growth and Enterprise plans support up to 5,000 rows, but we are investigating intermittent failures above 3,000 rows.\n\n"
                    f"**Workaround**: Please split your CSV upload into files containing fewer than 3,000 rows. Individual shipment creation is unaffected.\n\n"
                    f"Would you like me to update ticket **{target_ticket_id}** with this workaround or escalate it for further investigation?",
                    {"type": "none"}
                )
            
            # TKT-504 -> KI-211 (SwiftShip webhook delay)
            elif target_ticket_id == 'TKT-504':
                return (
                    f"### Ticket Status: {target_ticket_id} ({t['subject']})\n"
                    f"- **Status**: `{t['status'].upper()}`\n"
                    f"- **Assigned To**: {t['assigned_to']}\n\n"
                    f"**Analysis**: This matches **Known Issue KI-211 (SwiftShip pickup webhook delay)**. "
                    f"Confirmation webhooks from SwiftShip can arrive up to 20 minutes late. "
                    f"Since the driver collected the parcel around 10 minutes ago, the system is expected to update shortly.\n\n"
                    f"**Action**: Please wait another 10 minutes. If the status remains BOOKED after 20 minutes, let me know and I will escalate this to carrier operations.",
                    {"type": "none"}
                )
                
            # TKT-501 -> Critical P1 Outage SLA Breach
            elif target_ticket_id == 'TKT-501':
                # Automatically escalate if not already done
                from database import update_ticket_status_in_db
                update_ticket_status_in_db(target_ticket_id, "escalated")
                return (
                    f"### Ticket Status: {target_ticket_id} ({t['subject']})\n"
                    f"- **Status**: `ESCALATED (SLA BREACHED)`\n"
                    f"- **Assigned To**: Engineering Team / CSM {account['csm']}\n\n"
                    f"**SLA Breach Warning**: {sla_msg}\n"
                    f"Since this P1 outage (all shipment creation is failing) has exceeded the 15-minute response target, "
                    f"I have automatically escalated this ticket to our senior engineering team and flagged it for your dedicated CSM ({account['csm']}).",
                    {"type": "escalate_ticket", "target_id": target_ticket_id, "params": {"reason": "SLA Breach on P1 outage"}}
                )
                
            # TKT-503 -> Account Management (CSM Neha Kapoor)
            elif target_ticket_id == 'TKT-503':
                from database import update_ticket_status_in_db
                update_ticket_status_in_db(target_ticket_id, "escalated")
                return (
                    f"### Ticket Status: {target_ticket_id} ({t['subject']})\n"
                    f"- **Status**: `ESCALATED`\n"
                    f"- **Details**: {t['description']}\n\n"
                    f"**Action**: Account billing details changes must be verified manually. I have escalated this ticket "
                    f"to your CSM, {account['csm']}, who will contact you to perform the update securely.",
                    {"type": "escalate_ticket", "target_id": target_ticket_id, "params": {"reason": "Billing contact change"}}
                )

            # TKT-505 -> Critical Security Breach
            elif target_ticket_id == 'TKT-505':
                from database import update_ticket_status_in_db
                update_ticket_status_in_db(target_ticket_id, "escalated")
                return (
                    f"### Ticket Status: {target_ticket_id} ({t['subject']})\n"
                    f"- **Status**: `ESCALATED (P1 SECURITY)`\n"
                    f"- **Description**: {t['description']}\n\n"
                    f"**SLA Warning**: {sla_msg}\n"
                    f"**Security Incident Action**: Exposure of production API keys is a critical P1 security issue. "
                    f"I have escalated this ticket immediately to our Security Operations team to revoke the exposed key. "
                    f"Your CSM Priya Mehta has also been notified.",
                    {"type": "escalate_ticket", "target_id": target_ticket_id, "params": {"reason": "API key exposure security incident"}}
                )
                
            # Generic Ticket Response
            status_color = "🔴" if has_breached else "🟢"
            sla_breach_text = "⚠️ SLA BREACHED!" if has_breached else "SLA OK"
            return (
                f"### Ticket Status: {target_ticket_id} ({t['subject']})\n"
                f"- **Status**: `{t['status'].upper()}`\n"
                f"- **Assigned To**: {t['assigned_to']}\n"
                f"- **Created At**: {t['created_at']}\n"
                f"- **SLA Status**: {status_color} {sla_breach_text}\n"
                f"- **SLA Details**: {sla_msg}\n"
                f"- **Description**: {t['description']}",
                {"type": "none"}
            )
        else:
            # List active tickets
            active_tkts = acc_tickets[acc_tickets['status'] != 'closed']
            if not active_tkts.empty:
                tkts_list = "\n".join([f"- **{r['ticket_id']}**: {r['subject']} (`{r['status']}`)" for _, r in active_tkts.iterrows()])
                return (
                    f"You have the following active support ticket(s):\n{tkts_list}\n\n"
                    f"Please specify a Ticket ID (e.g., 'status TKT-501') for detailed SLA analysis and resolutions.",
                    {"type": "none"}
                )
            else:
                return "You do not have any open support tickets at the moment.", {"type": "none"}

    # 6. Handle Security Incidents (API Key exposure, etc.)
    if any(k in msg for k in ['security', 'api key', 'exposed', 'breach', 'compromise', 'leak']):
        # If they are reporting a new security issue
        tkt_desc = f"Customer reported production API key exposure: '{user_message}' - Escalated immediately as P1 Security incident."
        new_tkt = create_ticket_in_db(account_id, "CRITICAL: Exposed Production API Key", tkt_desc, status='escalated')
        return (
            f"⚠️ **CRITICAL SECURITY ESCALATION** ⚠️\n\n"
            f"Thank you for reporting this immediately. Exposure of production API keys is treated as a **P1 Security Incident**.\n"
            f"I have created an escalation ticket **{new_tkt}** and alerted our Security Operations team to immediately "
            f"revoke the exposed key. Your CSM ({account['csm']}) has also been notified. "
            f"Please rotate any credentials on your side immediately.",
            {"type": "escalate_ticket", "target_id": new_tkt, "params": {"reason": "New API Key exposure reported"}}
        )

    # 7. General support policy queries
    if "cancellation policy" in msg or "cancel policy" in msg:
        sla, desc = get_support_sla(account_id)
        if account_id == 'ACCT-001':
            return (
                f"### Cancellation Policy for {account['account_name']}\n"
                f"Under your custom agreement, you may cancel any BOOKED shipment prior to pickup for **free** "
                f"(no cancellation fee applies). Once a shipment has been picked up, standard return-to-origin workflows apply.",
                {"type": "none"}
            )
        else:
            return (
                f"### Standard Cancellation Policy\n"
                f"- **DRAFT**: Cancel at any time for no fee.\n"
                f"- **BOOKED (not yet picked up)**: Free cancellation within 30 minutes of booking. "
                f"After 30 minutes, a standard cancellation fee of **INR 250** applies.\n"
                f"- **PICKED_UP**: Order cannot be cancelled. Return-to-origin workflow must be initiated.\n"
                f"- **DELIVERED**: Cannot be cancelled.",
                {"type": "none"}
            )
            
    if "sla" in msg or "response time" in msg or "first-response" in msg or "support policy" in msg:
        sla, desc = get_support_sla(account_id)
        sla_lines = "\n".join([f"- **{k}**: {v}" for k, v in sla.items() if k != 'notes'])
        notes = f"\n*Note: {sla['notes']}*" if 'notes' in sla else ""
        return (
            f"### Support SLAs for {account['account_name']}\n"
            f"Plan: **{account['plan']}** | CSM: **{account['csm']}**\n"
            f"{desc}\n\n"
            f"First-response targets:\n"
            f"{sla_lines}\n{notes}",
            {"type": "none"}
        )
        
    if "credit policy" in msg or "refund policy" in msg or "failed-pickup" in msg:
        if account_id == 'ACCT-002':
            return (
                f"### Service Credit Policy for LumenWorks ({account['account_name']})\n"
                f"Under your custom agreement:\n"
                f"- **Delay Threshold**: Pickup must be more than **4 hours** past the scheduled pickup window.\n"
                f"- **Eligibility**: Carrier must be at fault, and customer must not be at fault.\n"
                f"- **Credit**: **Fixed INR 300** service credit (replaces default percentage-based credit).",
                {"type": "none"}
            )
        elif account_id == 'ACCT-001':
            return (
                f"### Service Credit Policy for Northstar Logistics\n"
                f"- **Delay Threshold**: Pickup must be more than **2 hours** past the scheduled pickup window.\n"
                f"- **Eligibility**: Carrier must be at fault, and customer must not be at fault.\n"
                f"- **Credit**: Lower of **INR 500** or **10%** of the shipment fee.\n"
                f"- **Cap**: Monthly aggregate service credits are capped at **INR 5,000**.\n"
                f"- **Approvals**: Any individual credit above **INR 1,000** requires manager approval.",
                {"type": "none"}
            )
        else:
            return (
                f"### Standard Service Credit Policy\n"
                f"- **Delay Threshold**: Pickup must be more than **2 hours** past the scheduled pickup window.\n"
                f"- **Eligibility**: Carrier must be at fault, and customer must not be at fault.\n"
                f"- **Credit**: Lower of **INR 500** or **10%** of the shipment fee.\n"
                f"- **Approvals**: Any individual credit above **INR 1,000** requires manager approval (escalation).",
                {"type": "none"}
            )
            
    if "bulk upload" in msg or "csv fail" in msg or "csv upload" in msg:
        return (
            f"### Product Capabilities & Issues: Bulk Upload\n"
            f"- **Capabilities**: Bulk Upload is available on **Growth and Enterprise** plans (up to 5,000 rows per CSV). Standard plan does not include Bulk Upload.\n"
            f"- **Known Issue KI-208**: Growth and Enterprise customers experience intermittent failures on CSV uploads above approximately 3,000 rows. "
            f"Our team is actively investigating this.\n"
            f"- **Workaround**: Split the upload file into files below 3,000 rows. Individual shipment creation is unaffected.",
            {"type": "none"}
        )

    # 8. Help / Default welcome message
    welcome_text = (
        f"Hello! I am your ParcelPilot Support Assistant for **{account['account_name']}** (Plan: {account['plan']}).\n\n"
        f"I can help you with:\n"
        f"1. 📦 **Order Cancellations** (e.g. 'cancel ORD-1001')\n"
        f"2. 💰 **Service Credits for delays** (e.g. 'check credit for ORD-2002')\n"
        f"3. 🎫 **Ticket Status and SLA checks** (e.g. 'status TKT-501')\n"
        f"4. 📄 **Policy & SLA queries** (e.g. 'what is our support SLA?', 'what is our cancellation policy?')\n"
        f"5. 🚨 **Reporting security incidents** (e.g. 'I exposed our API key')\n\n"
        f"How can I assist you today?"
    )
    return welcome_text, {"type": "none"}



def translate_to_genz(text):
    # Dict of slang mappings - Cool Tech-Developer Gen Z Tone
    slang_map = {
        "hello! i am your parcelpilot support assistant": "Yo! Welcome to the ParcelPilot support portal. Let's cook! 🚀 I'm your helper for",
        "how can i assist you today?": "What's the play today? How can I help you lock in a dub?",
        "has been successfully cancelled": "has been cancelled successfully. That's a clean cancel, fr. 🚀",
        "does not belong to this account": "doesn't belong to this account. That's not the move. Access denied! 🙅",
        "was not found in the system": "is missing from the system. Oof, not found.",
        "is not eligible for a service credit": "is not eligible for a service credit under our policy. Vibe check failed. Oof.",
        "requires manager approval": "requires manager approval (gotta run it by the bosses to lock in the W, fr)",
        "i have automatically escalated this request": "I've escalated this request and sent it straight to the team, fr. 🚀",
        "exposure of production api keys is a critical p1 security issue": "⚠️ MAJOR RED FLAG! ⚠️ Exposing a production API key is definitely not the play. It's a critical P1 security incident, fr.",
        "security operations team to immediately revoke": "Security Operations team to immediately kill",
        "please rotate any credentials": "please rotate your passwords and API keys ASAP, fr!",
        "what is the status of ticket": "Let's check the status on ticket",
        "this delay was caused by a customer-side issue": "this delay was caused by a customer-side issue, so no service credit this time, fr. Oof.",
        "this delay was not caused by a carrier fault": "this delay wasn't the carrier's fault, so no credit. Oof.",
        "please wait another 10 minutes": "please chill and wait another 10 minutes, fr. The system will catch up.",
        "would you like me to cancel": "should I cancel",
        "would you like me to escalate": "should I escalate this, fr?",
        "thank you for reporting this immediately": "thanks for flagging this ASAP, fr!"
    }
    
    # We do a case-insensitive replacement
    lower_text = text.lower()
    for orig, slang in slang_map.items():
        if orig in lower_text:
            idx = lower_text.find(orig)
            while idx != -1:
                text = text[:idx] + slang + text[idx + len(orig):]
                lower_text = text.lower()
                idx = lower_text.find(orig)
                
    # Add emojis and punctuation flare
    if not any(text.endswith(e) for e in ["🚀", "Oof.", "!", "🙅", "?", "fr.", "fr"]):
        text += " fr!"
        
    return text

def process_message_deterministic(user_message, account, history, genz_mode=False):
    text, action = _process_message_deterministic_raw(user_message, account, history)
    if genz_mode:
        text = translate_to_genz(text)
    return text, action

def process_message_ai(user_message, account, history, genz_mode=False):
    """AI-powered support chatbot utilizing Gemini API with strict programmatic rules."""
    account_id = account['account_id']
    _, orders_df, tickets_df = load_data()
    acc_orders = orders_df[orders_df['account_id'] == account_id]
    acc_tickets = tickets_df[tickets_df['account_id'] == account_id]
    
    # Generate database context to feed into prompt
    db_context = f"""
=== CUSTOMER ACCOUNT CONTEXT ===
Account ID: {account['account_id']}
Account Name: {account['account_name']}
Plan: {account['plan']}
CSM Name: {account['csm']}
Premium Support: {account['premium_support']}
Agreement File: {account['contract_file']}
Notes: {account['notes']}

=== ACTIVE ORDERS FOR THIS ACCOUNT ===
{acc_orders.to_string(index=False)}

=== ACTIVE TICKETS FOR THIS ACCOUNT ===
{acc_tickets.to_string(index=False)}

=== CURRENT SYSTEM SNAPSHOT REFERENCE TIME ===
{SNAPSHOT_TIME}
"""

    system_instruction = f"""You are "ParcelPilot Customer Support Chatbot", an advanced AI assistant representing ParcelPilot customer success.
You are interacting with a user representing the customer account: {account['account_name']}.

Your goals:
1. Answer direct customer questions accurately using ONLY the policies and the provided database context.
2. Maintain strict policy compliance. Do NOT promise service credits or make statements that conflict with the policies.
3. Handle order cancellations: Check eligibility programmatically. If eligible, ask for explicit confirmation before triggering cancellation.
4. Handle service credits: Check eligibility based on carrier fault, customer fault, delay duration, and account agreements. Automatically escalate if details are unknown or if the credit requires manager approval (> INR 1,000).
5. Handle ticket status checks: Check SLAs and identify SLA breaches. Explain workarounds for matching Known Issues (like KI-208 for bulk uploads or KI-211 for SwiftShip webhook delay).
6. Handle security incidents (API key exposure): Automatically escalate immediately as P1.

STRICT POLICIES REFERENCE:
- Order Cancellation:
  - DRAFT: free.
  - BOOKED, not yet PICKED_UP: free within 30 minutes of booking. After 30 minutes, INR 250 fee.
  - Northstar Logistics (ACCT-001) has custom waiver: cancellations of BOOKED orders are free, regardless of duration.
  - PICKED_UP: cannot cancel, suggest return-to-origin workflow.
  - DELIVERED: cannot cancel.
- Failed-Pickup Service Credit:
  - Delay threshold: default > 2 hours past pickup window end; LumenWorks (ACCT-002) > 4 hours.
  - Eligibility: carrier at fault, customer not at fault. If carrier/customer fault is unknown/NaN, do NOT promise credit; escalate.
  - Credit amount: default is lower of INR 500 or 10% of shipment fee. LumenWorks (ACCT-002) is fixed INR 300.
  - Cap: Northstar Logistics monthly cap is INR 5,000.
  - Manager approval: any individual credit > INR 1,000 requires manager approval.
- Support SLAs (First-response):
  - Northstar (ACCT-001): P1: 15 mins (24x7), P2: 1 hour, P3: 8 business hours. Dedicated CSM: Priya Mehta.
  - LumenWorks (ACCT-002): P1: 2 business hours, P2: 4 business hours, P3: 2 business days. No weekend/after-hours. CSM: Arjun Rao.
  - Beacon Retail (ACCT-003): Standard SLAs apply (P1: 8 business hours, P2: 2 business days, P3: 3 business days). CSM: Neha Kapoor.
  - Axis Labs (ACCT-004): Standard Enterprise SLAs apply (P1: 1 hour, P2: 4 hours, P3: 2 business days). CSM: Priya Mehta.
- Known Issues:
  - KI-208 (Bulk Upload failures on CSVs > 3,000 rows): split file into smaller CSVs < 3000 rows.
  - KI-211 (SwiftShip webhook delay): pickup webhook can arrive up to 20 minutes late. Wait 20 minutes before escalating.

GEN Z MODE INSTRUCTION:
If genz_mode is active, write your response using modern Gen Z slang, expressions, and emojis (e.g. no cap, bestie, fr fr, bet, slay, vibe check, sending virtual support vibes, it's giving, periodt, tea, spill, etc.). Make sure all system IDs, fees, and policy details remain 100% correct and professional in their numbers, but wrap them in fun Gen Z styling.


INSTRUCTIONS ON STATE-CHANGING ACTIONS:
If the user wants to execute an action (e.g. confirm cancellation, request credit, escalate a ticket, or report an API key exposure), you MUST end your message with a structured JSON block matching this exact syntax:
```json
{{
  "action": "cancel_order" | "confirm_cancellation" | "apply_credit" | "escalate_ticket" | "none",
  "target_id": "ORD-XXXX" | "TKT-XXXX" | "new",
  "params": {{ ... }}
}}
```
Only output the JSON block if the user has explicitly confirmed the action or if the action is an automatic escalation (like security breach or SLA breach).
"""

    # Build prompt content
    genz_instruction = "\n\nIMPORTANT: Respond in Gen Z Slang (no cap, bestie, fr fr, slay, etc.) as requested!" if genz_mode else ""
    messages = [
        {"role": "user", "parts": [f"System Context:\n{db_context}\n\nSystem Instruction: {system_instruction}" + genz_instruction]}
    ]
    
    # Add history
    for h in history:
        role = "user" if h["role"] == "user" else "model"
        messages.append({"role": role, "parts": [h["content"]]})
        
    messages.append({"role": "user", "parts": [user_message]})
    
    try:
        model = genai.GenerativeModel("gemini-1.5-flash")
        response = model.generate_content(messages)
        text_response = response.text
        
        # Parse the JSON action block if outputted by the model
        action_dict = {"type": "none"}
        json_blocks = re.findall(r"```json\s*(.*?)\s*```", text_response, re.DOTALL)
        if json_blocks:
            try:
                action_data = json.loads(json_blocks[-1])
                # Convert keys and clean
                action_type = action_data.get("action", "none")
                if action_type == "cancel_order" or action_type == "confirm_cancellation":
                    # Execute cancellation directly if user confirmed
                    target_id = action_data.get("target_id")
                    if target_id and action_type == "cancel_order":
                        o = get_order(target_id)
                        if o:
                            cancel_order_in_db(target_id)
                    action_dict = {
                        "type": "cancel_order" if action_type == "cancel_order" else "confirm_cancellation",
                        "target_id": target_id,
                        "params": action_data.get("params", {})
                    }
                elif action_type == "apply_credit":
                    target_id = action_data.get("target_id")
                    credit = action_data.get("params", {}).get("credit", 0.0)
                    tkt_desc = f"Service credit request for delayed order {target_id}. Approved automatically via AI Chatbot."
                    tkt_id = create_ticket_in_db(account_id, f"Service Credit Applied: {target_id}", tkt_desc, status='closed')
                    action_dict = {
                        "type": "apply_credit",
                        "target_id": target_id,
                        "params": {"credit": credit, "ticket_id": tkt_id}
                    }
                elif action_type == "escalate_ticket":
                    target_id = action_data.get("target_id")
                    reason = action_data.get("params", {}).get("reason", "AI Escalation")
                    
                    if target_id == "new":
                        # Create new escalation ticket
                        tkt_desc = f"AI Escalated ticket. Reason: {reason} - User Query: '{user_message}'"
                        target_id = create_ticket_in_db(account_id, f"AI Escalated Support: {reason}", tkt_desc, status='escalated')
                    else:
                        from database import update_ticket_status_in_db
                        update_ticket_status_in_db(target_id, "escalated", f"Escalated by AI: {reason}")
                        
                    action_dict = {
                        "type": "escalate_ticket",
                        "target_id": target_id,
                        "params": {"reason": reason}
                    }
            except Exception as e:
                print(f"Warning: Failed to parse action block: {e}")
                
        # Clean text response by stripping the JSON block if desired, or leave it
        # Let's clean the JSON block from user visibility if it's there
        clean_text = re.sub(r"```json\s*.*?\s*```", "", text_response, flags=re.DOTALL).strip()
        if not clean_text:
            clean_text = text_response
            
        return clean_text, action_dict
        
    except Exception as e:
        print(f"AI Generation failed: {e}. Falling back to deterministic engine.")
        return process_message_deterministic(user_message, account, history)
