import pandas as pd
from database import load_data, get_order, get_ticket
import chatbot_engine

def run_integration_tests():
    print("=== Running Chatbot Engine Integration Tests ===")
    
    # 1. Reset database on disk to original state for repeatable tests
    accounts_df, orders_df, tickets_df = load_data(force_reload=True)
    
    # Reset ORD-1001 to BOOKED
    idx = orders_df[orders_df['order_id'] == 'ORD-1001'].index
    if len(idx) > 0:
        orders_df.loc[idx, 'status'] = 'BOOKED'
        orders_df.loc[idx, 'cancellation_requested_at'] = pd.to_datetime('2026-08-16 11:00:00')
        
    # Reset TKT-501, 502, 503, 504, 505 status
    for tid in ['TKT-501', 'TKT-502', 'TKT-503', 'TKT-504', 'TKT-505']:
        tidx = tickets_df[tickets_df['ticket_id'] == tid].index
        if len(tidx) > 0:
            tickets_df.loc[tidx, 'status'] = 'open'
            
    # Remove any test-generated tickets (TKT-506 and above)
    tickets_df = tickets_df[~tickets_df['ticket_id'].isin([f"TKT-{i}" for i in range(506, 600)])]
    
    # Save back to Excel
    from database import save_data
    save_data(accounts_df, orders_df, tickets_df)
    
    # Reload cleaned data
    load_data(force_reload=True)
    
    # Test A: Checking ticket TKT-502 (Growth bulk upload failure)
    # Expected: match KI-208 and suggest splitting below 3,000 rows
    hist_tkt502 = []
    resp_tkt502, act_tkt502 = chatbot_engine.process_message("What is the status of ticket TKT-502?", "ACCT-002", hist_tkt502)
    print("\n[Test A] Ticket TKT-502 (Growth bulk upload issue):")
    print(f"  Response mentions KI-208: {'KI-208' in resp_tkt502}")
    print(f"  Response mentions 3,000 workaround: {'3,000' in resp_tkt502 or '3000' in resp_tkt502}")
    assert 'KI-208' in resp_tkt502, "Test A failed: should reference KI-208"
    
    # Test B: Checking ticket TKT-504 (SwiftShip webhook delay)
    # Expected: match KI-211 and suggest waiting another 10 minutes (total 20 mins delay)
    hist_tkt504 = []
    resp_tkt504, act_tkt504 = chatbot_engine.process_message("Help with TKT-504 status", "ACCT-001", hist_tkt504)
    print("\n[Test B] Ticket TKT-504 (webhook delay issue):")
    print(f"  Response mentions KI-211: {'KI-211' in resp_tkt504}")
    print(f"  Response mentions 20 minutes delay: {'20 minutes' in resp_tkt504 or '20-minute' in resp_tkt504}")
    assert 'KI-211' in resp_tkt504, "Test B failed: should reference KI-211"
    
    # Test C: Checking ticket TKT-501 (P1 outage SLA breach)
    # Expected: detect SLA breach and escalate ticket
    hist_tkt501 = []
    resp_tkt501, act_tkt501 = chatbot_engine.process_message("Check status of ticket TKT-501", "ACCT-001", hist_tkt501)
    print("\n[Test C] Ticket TKT-501 (P1 SLA breach):")
    print(f"  Response mentions SLA BREACHED: {'SLA BREACHED' in resp_tkt501}")
    print(f"  Action type: {act_tkt501['type']} (Expected: escalate_ticket)")
    print(f"  Target ID: {act_tkt501['target_id']} (Expected: TKT-501)")
    assert 'SLA BREACHED' in resp_tkt501, "Test C failed: should detect SLA breach"
    assert act_tkt501['type'] == 'escalate_ticket', "Test C failed: action should be escalate_ticket"
    assert act_tkt501['target_id'] == 'TKT-501', "Test C failed: target should be TKT-501"

    # Test D: Security incident exposure
    # Expected: auto escalate, create a new escalation ticket
    hist_sec = []
    resp_sec, act_sec = chatbot_engine.process_message("Oh no, one of our employees accidentally exposed our API key in a screenshot!", "ACCT-004", hist_sec)
    print("\n[Test D] Security Incident Exposure:")
    print(f"  Response mentions Security Incident: {'Security Incident' in resp_sec or 'SECURITY' in resp_sec}")
    print(f"  Action type: {act_sec['type']} (Expected: escalate_ticket)")
    print(f"  Escalated Ticket ID: {act_sec['target_id']}")
    assert act_sec['type'] == 'escalate_ticket', "Test D failed: action should be escalate_ticket"
    assert act_sec['target_id'].startswith("TKT-"), "Test D failed: should generate a new Ticket ID"
    
    # Test E: Order cancellation confirmation flow (Northstar ORD-1001)
    # Step 1: Request cancellation
    hist_cancel = []
    resp_c1, act_c1 = chatbot_engine.process_message("I need to cancel ORD-1001", "ACCT-001", hist_cancel)
    print("\n[Test E] Order Cancellation Confirmation Flow (Northstar ORD-1001):")
    print(f"  Response asks to confirm: {'confirm' in resp_c1.lower()}")
    print(f"  Action type: {act_c1['type']} (Expected: confirm_cancellation)")
    assert act_c1['type'] == 'confirm_cancellation', "Test E Step 1 failed"
    
    # Step 2: Say yes to confirm
    hist_cancel.append({"role": "user", "content": "I need to cancel ORD-1001"})
    hist_cancel.append({"role": "assistant", "content": resp_c1})
    
    resp_c2, act_c2 = chatbot_engine.process_message("Yes, please cancel it.", "ACCT-001", hist_cancel)
    print(f"  Confirm response: {resp_c2}")
    print(f"  Action type: {act_c2['type']} (Expected: cancel_order)")
    print(f"  Cancelled target: {act_c2['target_id']} (Expected: ORD-1001)")
    print(f"  Cancellation fee: INR {act_c2['params']['fee']} (Expected: 0)")
    assert act_c2['type'] == 'cancel_order', "Test E Step 2 failed: action should be cancel_order"
    assert act_c2['target_id'] == 'ORD-1001', "Test E Step 2 failed: target should be ORD-1001"
    assert act_c2['params']['fee'] == 0, "Test E Step 2 failed: fee should be 0"
    
    # Verify database state
    ord_details = get_order("ORD-1001")
    print(f"  DB Order status: {ord_details['status']} (Expected: CANCELLED)")
    assert ord_details['status'] == 'CANCELLED', "Test E failed: order status not updated in DB"
    
    # Test F: Service credit application (LumenWorks ORD-2002)
    # Expected: calculate credit (fixed INR 300) and automatically apply it (creating a resolved support ticket)
    hist_credit = []
    resp_cr, act_cr = chatbot_engine.process_message("Can we get a service credit for ORD-2002?", "ACCT-002", hist_credit)
    print("\n[Test F] Service Credit Application (LumenWorks ORD-2002):")
    print(f"  Response mentions credit of INR 300: {'300.00' in resp_cr}")
    print(f"  Action type: {act_cr['type']} (Expected: apply_credit)")
    print(f"  Target ID: {act_cr['target_id']} (Expected: ORD-2002)")
    assert act_cr['type'] == 'apply_credit', "Test F failed: action should be apply_credit"
    assert act_cr['target_id'] == 'ORD-2002', "Test F failed: target should be ORD-2002"
    
    print("\nAll integration tests passed successfully!")

if __name__ == "__main__":
    run_integration_tests()
