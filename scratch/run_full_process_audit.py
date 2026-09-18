import os
import sys
import time
from dotenv import load_dotenv

# Ensure backend root is in sys.path
backend_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if backend_dir not in sys.path:
    sys.path.insert(0, backend_dir)

load_dotenv()

from utils.llm_tracker import llm_tracker
from database.connection import fetch_all, fetch_one
from mistralai.client import MistralClient
from mistralai.models.chat_completion import ChatMessage

def run_live_full_process_audit(case_id: int = 11):
    print("\n" + "=" * 80)
    print("🚀 STARTING LIVE END-TO-END UNDERWRITING LLM TOKEN AUDIT")
    print(f"   Case ID: {case_id}")
    print("=" * 80 + "\n")

    # Reset tracker for a clean full process
    llm_tracker.reset(case_id=case_id)

    # 1. Fetch case and document records from DB
    case = fetch_one("SELECT * FROM underwriting_cases WHERE id = %s", (case_id,))
    if not case:
        print(f"Error: Case {case_id} not found!")
        return

    applicant_name = case["applicant_name"]
    policy_type = case["policy_type"]
    application_type = case.get("application_type", "New Policy")

    print(f"[Intake] Applicant: {applicant_name} | Policy: {policy_type} | Type: {application_type}")

    docs = fetch_all("""
        SELECT d.id, d.file_name, o.raw_text 
        FROM documents d 
        LEFT JOIN ocr_extracted_data o ON d.id = o.document_id 
        WHERE d.case_id = %s
        ORDER BY d.id ASC
    """, (case_id,))

    if not docs:
        print(f"Error: No documents found for Case {case_id}!")
        return

    print(f"[Intake] Found {len(docs)} documents for Case {case_id}:")
    for d in docs:
        print(f"   - {d['file_name']} (OCR text length: {len(d.get('raw_text') or '')} chars)")

    api_key = os.getenv("MISTRAL_API_KEY")
    model = os.getenv("MISTRAL_MODEL", "mistral-small-latest")
    client = MistralClient(api_key=api_key)

    # -------------------------------------------------------------------------
    # STEP 1: Intake Document Validation (Agent 2: Document Validator)
    # -------------------------------------------------------------------------
    print("\n[Step 1] Executing Agent 2: Document Intake Validator...")
    combined_text = "\n\n".join([f"--- Document: {d['file_name']} ---\n" + (d.get('raw_text') or '')[:5000] for d in docs])
    
    validator_prompt = f"""You are an Enterprise Insurance Underwriting AI Assistant.
Validate the following documents against the STRICT requirements.
Mandatory documents for Application:
1. Identity Proof (Aadhaar Card OR PAN Card)
2. Medical Reports
3. Bank Statement

TEXT EXTRACTED FROM UPLOADS:
{combined_text[:30000]}

CRITICAL INSTRUCTION: You MUST cross-check every single mandatory document from the list above against the extracted text. If a mandatory document (like Bank Statement or Claim Form) is NOT found in the text, you MUST include it in the "missing_documents" array. DO NOT skip any mandatory document. If the list contains 2 items and you only find 1, the other MUST be in "missing_documents" and validation_status MUST be "failed".

Return STRICT JSON format:
{{
  "validation_status": "success | failed",
  "missing_documents": ["List", "of", "missing", "docs"],
  "summary": "Short explanation"
}}
"""
    t0 = time.time()
    val_resp = client.chat(
        model=model,
        messages=[ChatMessage(role="user", content=validator_prompt)],
        response_format={"type": "json_object"},
        temperature=0.1
    )
    t1 = time.time()
    llm_tracker.record_call(
        stage_name="Agent 2: Document Intake Validator",
        model=model,
        prompt_tokens=val_resp.usage.prompt_tokens,
        completion_tokens=val_resp.usage.completion_tokens,
        total_tokens=val_resp.usage.total_tokens,
        latency_seconds=t1 - t0,
        case_id=case_id,
        notes="Checked Identity Proof, Medical Reports, Bank Statement"
    )

    # -------------------------------------------------------------------------
    # STEP 2 & 3: GraphRAG Processing per document (Summary + Graph Nodes/Edges)
    # -------------------------------------------------------------------------
    for idx, doc in enumerate(docs, 1):
        doc_name = doc["file_name"]
        raw_text = doc.get("raw_text") or ""

        # Call A: Raw Summary
        print(f"\n[Step 2.{idx}a] Executing GraphRAG Raw Summary for {doc_name}...")
        summary_prompt = f"""You are an Expert Health Underwriting Assistant.
Please review the following extracted text from an uploaded document.
Provide a detailed raw summary of the document. 
CRITICAL: If the document is a medical report, highlight patient parameters, symptoms, chronic illnesses, diagnostic measurements, and treatments. 
If the document is an Identity Proof (like Aadhaar or PAN) or a Bank Statement, simply state its type and key details (like name, age, ID number, or balance) WITHOUT hallucinating or inventing any medical data. Do not make up blood pressure, BMI, or illnesses if they are not explicitly present in the text.

DOCUMENT CONTENT:
{raw_text[:12000]}
"""
        t0 = time.time()
        sum_resp = client.chat(
            model=model,
            messages=[ChatMessage(role="user", content=summary_prompt)],
            temperature=0.1
        )
        t1 = time.time()
        llm_tracker.record_call(
            stage_name=f"GraphRAG: Summary ({doc_name[:24]}...)",
            model=model,
            prompt_tokens=sum_resp.usage.prompt_tokens,
            completion_tokens=sum_resp.usage.completion_tokens,
            total_tokens=sum_resp.usage.total_tokens,
            latency_seconds=t1 - t0,
            case_id=case_id,
            notes=f"Document: {doc_name}"
        )
        doc_summary = sum_resp.choices[0].message.content

        # Call B: Entity & Relationship Graph Extraction
        print(f"\n[Step 2.{idx}b] Executing GraphRAG Entity & Edge Extraction for {doc_name}...")
        graph_prompt = f"""
Analyze this underwriting summary and extract key entities (Nodes) and relationships (Edges).
Nodes can be: Patient, Disease, Medicine, Policy, Metric, Rule.
Edges can be: HAS_DISEASE, TAKES_MEDICINE, MEASURED_VALUE, VIOLATES, APPLIED_FOR.

Strictly output a JSON object in this format (no markdown, no wrappers):
{{
  "nodes": [
    {{"id": "PatientName", "label": "Patient", "properties": {{"age": 45, "gender": "Male"}}}},
    {{"id": "Hypertension", "label": "Disease", "properties": {{"severity": "severe"}}}},
    {{"id": "Amlodipine", "label": "Medicine", "properties": {{"dosage": "5mg"}}}}
  ],
  "edges": [
    {{"from_id": "PatientName", "to_id": "Hypertension", "type": "HAS_DISEASE"}},
    {{"from_id": "PatientName", "to_id": "Amlodipine", "type": "TAKES_MEDICINE"}}
  ]
}}

TEXT SUMMARY:
{doc_summary}
"""
        t0 = time.time()
        graph_resp = client.chat(
            model=model,
            messages=[ChatMessage(role="user", content=graph_prompt)],
            response_format={"type": "json_object"},
            temperature=0.1
        )
        t1 = time.time()
        llm_tracker.record_call(
            stage_name=f"GraphRAG: Knowledge Graph ({doc_name[:24]}...)",
            model=model,
            prompt_tokens=graph_resp.usage.prompt_tokens,
            completion_tokens=graph_resp.usage.completion_tokens,
            total_tokens=graph_resp.usage.total_tokens,
            latency_seconds=t1 - t0,
            case_id=case_id,
            notes=f"Extracted ArangoDB entities & relations for {doc_name}"
        )

    # -------------------------------------------------------------------------
    # STEP 4: Target Policy Detection (Risk Engine)
    # -------------------------------------------------------------------------
    print("\n[Step 3] Executing Risk Engine: Target Policy Detection...")
    all_raw_text = "\n\n".join([d.get("raw_text") or "" for d in docs])
    policy_detect_prompt = f"Extract the target Insurance Company Name and Product/Policy Name from the applicant's text. Return ONLY a JSON object with 'company_name' and 'product_name'. If not explicitly mentioned, return null for that field.\n\nTEXT: {all_raw_text[:10000]}"
    t0 = time.time()
    pol_resp = client.chat(
        model=model,
        messages=[ChatMessage(role="user", content=policy_detect_prompt)],
        response_format={"type": "json_object"},
        temperature=0.1
    )
    t1 = time.time()
    llm_tracker.record_call(
        stage_name="Risk Engine: Target Policy Detection",
        model=model,
        prompt_tokens=pol_resp.usage.prompt_tokens,
        completion_tokens=pol_resp.usage.completion_tokens,
        total_tokens=pol_resp.usage.total_tokens,
        latency_seconds=t1 - t0,
        case_id=case_id,
        notes="Extracted Company & Product Name from documents"
    )

    # -------------------------------------------------------------------------
    # STEP 5: Core Risk Assessment & Underwriting Analysis (Agent 4)
    # -------------------------------------------------------------------------
    print("\n[Step 4] Executing Agent 4: Underwriting Risk & Decision Engine...")
    from services.vector_store import query_rulebook_context
    kb_context_list = query_rulebook_context(query="Health insurance underwriting guidelines for diabetes hypertension age 45", n_results=5)
    kb_context = "\n".join(kb_context_list) if kb_context_list else "Standard Underwriting Manual: Diabetes loading 15%, Hypertension loading 10%."

    config_rows = fetch_all("SELECT parameter_category, condition_description, risk_weight FROM risk_score_config WHERE is_active = 1")
    import json
    config_json = json.dumps(config_rows)

    prompt_logic = """
--- AGENT 4: RISK ANALYSIS AGENT ---
1. Evaluate the applicant against the Rulebook.
2. Calculate a Risk Score from 1 to 100 (Higher = Riskier).
3. Identify exactly which rule was triggered.

--- AGENT 5: PRICING AGENT ---
4. Base Premium = $1000 (equivalent to ₹83,000 INR).
5. If Risk Score < 30: Apply 10% discount.
6. If Risk Score 30-70: Standard base premium.
7. If Risk Score > 70: Apply 25% loaded premium.

--- AGENT 6: DECISION AGENT (STP) ---
8. Rules for STP Auto-Approval:
   - Risk Score < 40
   - 0 Fraud Flags
   - 0 Missing Docs
9. If any rule fails, decision MUST be "Refer to Underwriter". If hard rules fail (e.g., Terminal Illness), decision MUST be "Decline".
"""

    risk_prompt = f"""You are a Senior Enterprise Health Insurance Underwriting AI Engine.

Your task is to calculate a realistic underwriting risk score and make a decision for a health insurance applicant.
CRITICAL RULE: You MUST base your evaluation STRICTLY on the KNOWLEDGE BASE CONTEXT provided below. 
Do NOT use outside knowledge. If the KNOWLEDGE BASE CONTEXT does not contain enough rules or information to evaluate the applicant's specific conditions (like their specific disease, age, or BMI), you MUST set "risk_level" to "UNKNOWN" and "decision" to "Manual Review Required - Missing Knowledge Base Guidelines".

ADDITIONAL CRITICAL RULE: You are provided with a RISK SCORE PARAMETERIZATION JSON CONFIGURATION. You MUST use the weights specified in this JSON to evaluate Risk Score and Breakdown factors (specifically Medical History, Age, Height, Weight, Current Location, Travel History). 
IMPORTANT: DO NOT use BMI for risk scoring. Exclude BMI completely from the breakdown and risk calculation, and rely on Height and Weight instead, based on the provided JSON config.
{prompt_logic}

========================
RISK SCORE PARAMETERIZATION CONFIGURATION (JSON)
========================
{config_json}

========================
KNOWLEDGE BASE CONTEXT
========================
{kb_context}

========================
OUTPUT FORMAT
========================
Return ONLY JSON:
{{
  "risk_score": 45,
  "risk_level": "MEDIUM",
  "decision": "Refer to Underwriter",
  "breakdown": [
    {{
      "factor": "Medical History",
      "raw_score": 40,
      "weight": 35,
      "weighted_score": 14,
      "justification": "Type 2 Diabetes and Mild Hypertension present.",
      "triggered_rules": ["Rule: Chronic condition loading"],
      "citations": ["Medical_Report.pdf"]
    }}
  ],
  "explainability": {{
    "why_approved_or_rejected": "Applicant has manageable conditions.",
    "why_loading_applied": "15% loading applied for diabetes and BP.",
    "medical_impact": "Requires annual blood sugar tracking.",
    "chance_of_approval_justification": "Manageable with oral medication."
  }},
  "base_premium_inr": 12500,
  "tax_inr": 2250,
  "final_premium_inr": 14750,
  "recommended_plan_tier": "Silver Care",
  "underwriting_narrative": "Case referred for senior underwriter sign-off due to dual chronic condition flags."
}}

========================
APPLICANT DATA ({application_type})
========================
{all_raw_text[:15000]}
"""
    t0 = time.time()
    risk_resp = client.chat(
        model=model,
        messages=[ChatMessage(role="user", content=risk_prompt)],
        response_format={"type": "json_object"},
        temperature=0.1
    )
    t1 = time.time()
    llm_tracker.record_call(
        stage_name="Agent 4: Underwriting Risk & Decision Engine",
        model=model,
        prompt_tokens=risk_resp.usage.prompt_tokens,
        completion_tokens=risk_resp.usage.completion_tokens,
        total_tokens=risk_resp.usage.total_tokens,
        latency_seconds=t1 - t0,
        case_id=case_id,
        notes="Evaluated applicant vs Knowledge Base rules & risk scoring config"
    )

    # -------------------------------------------------------------------------
    # PRINT GRAND SUMMARY & EXPORT MARKDOWN
    # -------------------------------------------------------------------------
    llm_tracker.print_process_summary()
    
    report_file = os.path.join(backend_dir, "..", "LLM_TOKEN_USAGE_REPORT.md")
    saved_path = llm_tracker.export_markdown_report(report_file)
    print(f"\n[DONE] Detailed markdown report successfully generated at: {saved_path}")

if __name__ == "__main__":
    run_live_full_process_audit(11)
