# ParcelPilot AI Customer Support

An AI-powered customer support system for ParcelPilot, a B2B logistics platform.

The application helps support teams investigate customer questions using customer agreements, support policies, product documentation, known issues, and structured operational data. It can also prepare actions such as order cancellations, service credits, ticket updates, and escalations, with human confirmation before state-changing actions are executed.

---

## Overview

ParcelPilot support teams currently need to search across multiple sources to answer customer questions:

* Support policies
* Customer-specific agreements
* Cancellation and service-credit SOPs
* Product documentation
* Known issues
* Account data
* Order data
* Support ticket history

This project combines these sources into a single support assistant.

The main goal is to make support responses faster while reducing the risk of incorrect decisions caused by outdated policies, conflicting information, or incorrect historical ticket resolutions.

---

## Key Features

### AI Support Chat

Users can ask natural-language questions about:

* Orders
* Cancellations
* Service credits
* Support tickets
* SLAs
* Product issues
* Customer agreements

Example:

```text
Can Northstar cancel ORD-1001 without a cancellation fee?
```

---

### Document Retrieval

The system can search the supplied ParcelPilot documents, including:

* Current support policy
* Deprecated support policy
* Cancellation and service-credit SOP
* Product operations guide
* Known issues
* Northstar Logistics agreement
* LumenWorks agreement

Customer-specific agreements are treated as higher-authority sources when they override general policies.

---

### Structured Data Lookup

The application works with the supplied account, order, and ticket data.

It can retrieve information such as:

* Account details
* Customer agreements
* Order status
* Pickup information
* Ticket priority
* Ticket timestamps
* Carrier information
* Historical ticket information

---

### Deterministic Policy Engine

Important business calculations are handled programmatically instead of relying on the LLM to perform them.

The policy engine handles:

* SLA calculations
* Cancellation eligibility
* Cancellation fees
* Service-credit eligibility
* Service-credit calculations
* Customer-specific overrides
* Manager approval requirements

This reduces the risk of the model inventing or incorrectly calculating business rules.

---

### Human-in-the-Loop Actions

State-changing actions require explicit user confirmation.

For example:

```text
AI:
ORD-1001 can be cancelled without a fee.

Would you like me to cancel the order?

[Confirm] [Cancel]
```

Only after confirmation is the action executed.

Supported actions can include:

* Cancel order
* Apply service credit
* Update ticket
* Create escalation
* Create follow-up task

---

### SLA Monitoring

The operations dashboard provides visibility into:

* Open tickets
* Ticket priority
* SLA targets
* Elapsed time
* SLA breaches
* Customer-specific SLA requirements

---

### Proactive Issue Detection

The operations view can also highlight potential issues such as:

* Multiple tickets related to the same known issue
* Tickets approaching SLA breach
* Repeated customer complaints
* High-severity support activity
* Issues affecting multiple customers

---

## Architecture

```text
                         ┌─────────────────────────┐
                         │          USER           │
                         │ Customer / Support Team │
                         └────────────┬────────────┘
                                      │
                                      ▼
                  ┌────────────────────────────────────┐
                  │        STREAMLIT FRONTEND           │
                  │                                    │
                  │ Chat │ Dashboard │ Tickets │ Audit │
                  └──────────────────┬─────────────────┘
                                     │
                                     ▼
                  ┌────────────────────────────────────┐
                  │          AI SUPPORT AGENT           │
                  │                                    │
                  │ Intent → Planning → Tool Selection │
                  │ → Reasoning → Response              │
                  └───────────────┬────────────────────┘
                                  │
             ┌────────────────────┼─────────────────────┐
             │                    │                     │
             ▼                    ▼                     ▼
   ┌──────────────────┐  ┌──────────────────┐  ┌──────────────────┐
   │ Document Search  │  │ Structured Data  │  │ Action Tool      │
   │ / RAG            │  │ Lookup           │  │                  │
   └────────┬─────────┘  └────────┬─────────┘  └────────┬─────────┘
            │                     │                     │
            ▼                     ▼                     ▼
      Policy PDFs           Accounts / Orders       Confirmation
      Agreements            Tickets                Required
      SOPs                  Operational Data           │
      Product Docs                                  ▼
      Known Issues                              Execute Action
            │                     │                 │
            └─────────────────────┼─────────────────┘
                                  ▼
                    ┌──────────────────────────┐
                    │       POLICY ENGINE      │
                    │                          │
                    │ SLA / Fees / Credits     │
                    │ Customer Overrides       │
                    └────────────┬─────────────┘
                                 │
                                 ▼
                    ┌──────────────────────────┐
                    │    TRUST & VALIDATION    │
                    │                          │
                    │ Source Authority         │
                    │ Current vs Deprecated    │
                    │ Conflict Handling        │
                    └────────────┬─────────────┘
                                 │
                                 ▼
                    ┌──────────────────────────┐
                    │       AUDIT LOG           │
                    │                          │
                    │ Tool calls / Decisions   │
                    │ Confirmed Actions        │
                    └──────────────────────────┘
```

---

## Project Structure

```text
parcelpilot-ai-support/
│
├── app.py
├── agent.py
├── policies.py
├── database.py
│
├── tools/
│   ├── document_search.py
│   ├── data_lookup.py
│   └── actions.py
│
├── rag/
│   ├── ingest.py
│   └── retriever.py
│
├── security/
│   └── access_control.py
│
├── analytics/
│   └── issue_detection.py
│
├── tests/
│   ├── test_policies.py
│   ├── test_database.py
│   └── test_access_control.py
│
├── data/
│   └── documents/
│
├── requirements.txt
├── .env.example
└── README.md
```

> The exact file structure may vary depending on the final implementation.

---

## Data Sources

The application is based on the supplied ParcelPilot assessment data pack.

The data includes:

```text
01_Support_Policy_v3_CURRENT.pdf
02_Support_Policy_v2_DEPRECATED.pdf
03_Cancellation_and_Service_Credit_SOP_v4.pdf
04_Product_Operations_Guide_and_Known_Issues.pdf
05_Northstar_Logistics_Enterprise_Agreement.pdf
06_LumenWorks_Service_Agreement.pdf
ParcelPilot_Assessment_Data.xlsx
```

The workbook's README snapshot time is used as the reference time for time-based questions.

Historical ticket resolutions are treated as contextual information and are not automatically considered authoritative.

---

## Source Reliability

The system does not treat every source equally.

A simplified priority is:

```text
Customer-specific active agreement
              ↓
Current company policy
              ↓
Current SOP / product documentation
              ↓
Historical support tickets
              ↓
Deprecated documents
```

The exact priority depends on the question being asked.

For example, a customer-specific agreement can override a general cancellation policy.

Historical ticket resolutions may also contain incorrect guidance, so they are treated as supporting context rather than ground truth.

---

## Example Workflows

### Order Cancellation

```text
User Request
     ↓
Identify Order
     ↓
Lookup Order Data
     ↓
Identify Customer
     ↓
Retrieve Customer Agreement
     ↓
Retrieve Cancellation Policy
     ↓
Policy Engine
     ↓
Cancellation Eligibility
     ↓
User Confirmation
     ↓
Cancel Order
     ↓
Audit Log
```

### Service Credit

```text
User Request
     ↓
Lookup Order
     ↓
Check Delay
     ↓
Check Carrier Fault
     ↓
Retrieve Customer Agreement
     ↓
Apply Service-Credit Policy
     ↓
Calculate Credit
     ↓
Return Recommendation
     ↓
Confirmation if Action Required
```

---

## Security and Access Control

Customer data should be scoped to the authenticated user's account.

For example:

```text
Customer A
   ↓
Can access Customer A data

Customer B
   ↓
Cannot access Customer A data
```

Access checks should be performed in the data/tool layer rather than relying only on the language model's instructions.

For the assessment application, authentication and account context may be mocked.

---

## Setup

### 1. Clone the repository

```bash
git clone <repository-url>
cd parcelpilot-ai-support
```

### 2. Create a virtual environment

```bash
python -m venv .venv
```

Activate it:

**Windows**

```bash
.venv\Scripts\activate
```

**macOS / Linux**

```bash
source .venv/bin/activate
```

### 3. Install dependencies

```bash
pip install -r requirements.txt
```

### 4. Configure environment variables

Create a `.env` file if the application requires an LLM API key.

Example:

```text
OPENAI_API_KEY=your_api_key_here
```

or:

```text
GOOGLE_API_KEY=your_api_key_here
```

Never commit API keys to the repository.

---

## Run the Application

Start Streamlit with:

```bash
streamlit run app.py
```

The application will normally be available at:

```text
http://localhost:8501
```

---

## Run Tests

Run the automated tests with:

```bash
pytest
```

or, depending on the final test structure:

```bash
python test_policy_engine.py
```

---

## Example Queries

The application should support queries such as:

```text
Can Northstar cancel ORD-1001 without a cancellation fee?
```

```text
Am I eligible for a service credit on ORD-2002?
```

```text
What is the status of TKT-501?
```

```text
Why is my bulk upload failing?
```

```text
Which SLA applies to this ticket?
```

```text
Should this issue be escalated?
```

---

## Design Decisions

### Deterministic business logic

Business-critical calculations are handled using Python rather than relying entirely on the LLM.

### Tool-based agent

The agent can use different tools depending on the request instead of searching every source for every question.

### Human confirmation

The agent can recommend an action, but state-changing actions require explicit confirmation.

### Source reliability

Current and customer-specific sources are prioritized over deprecated or potentially incorrect historical information.

### Separate customer and operational contexts

Customer-facing access should only expose data belonging to that customer, while authorised internal users can access broader operational information.

---

## Future Improvements

If this were developed beyond the assessment, the next priorities would be:

1. Production authentication and role-based access control
2. Integration with a real ticketing/CRM system
3. More advanced proactive incident detection
4. Automated evaluation of agent responses
5. Better observability and tool-call tracing
6. Human feedback loops for improving recommendations
7. Production-grade database and audit infrastructure

---

## Product Success Metric

One key metric I would use is:

**Human Resolution Acceptance Rate**

```text
Accepted AI Recommendations
──────────────────────────── × 100
Total AI Recommendations
```

This measures whether support agents actually trust and use the recommendations produced by the system.

---

## AI Tool Usage

AI coding assistants were used during development to help with:

* Initial application scaffolding
* Python and Streamlit implementation
* Debugging
* Refactoring
* Test generation
* Architecture review

The generated code was reviewed and tested manually, and the final business rules, source-priority decisions, confirmation workflow, and product decisions were made specifically for the ParcelPilot assessment.

---

## Demo

A roughly 5-minute demo video covers:

* Solution architecture
* Account switching
* Order cancellation
* Service-credit calculation
* SLA breach detection
* Known issue handling
* Key technical and product decisions

---

## Disclaimer

This project is an assessment/demo implementation using the supplied ParcelPilot synthetic dataset. Actions such as order cancellation, service credits, and ticket updates are intended for demonstration purposes and should not be connected to production systems without additional security, authorization, validation, monitoring, and audit controls.
