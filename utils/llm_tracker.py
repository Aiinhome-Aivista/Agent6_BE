import os
import time
from datetime import datetime
from typing import List, Dict, Any, Optional

class LLMTokenTracker:
    """
    Centralized Tracker & Logger for LLM calls across the Underwriting System.
    Logs every call in the terminal with token metrics (input, output, total)
    and generates comprehensive markdown reports at the end of the process.
    """
    def __init__(self):
        self.calls: List[Dict[str, Any]] = []
        self.case_id: Optional[Any] = None

    def reset(self, case_id: Optional[Any] = None):
        """Resets the tracker for a new process run."""
        self.calls = []
        self.case_id = case_id

    def record_call(
        self,
        stage_name: str,
        model: str,
        prompt_tokens: int,
        completion_tokens: int,
        total_tokens: int,
        latency_seconds: float = 0.0,
        case_id: Optional[Any] = None,
        notes: str = ""
    ) -> Dict[str, Any]:
        """
        Records an LLM call, prints formatted output to the terminal, and updates totals.
        """
        if case_id is not None:
            self.case_id = case_id

        call_index = len(self.calls) + 1
        record = {
            "call_index": call_index,
            "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "stage_name": stage_name,
            "model": model,
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "total_tokens": total_tokens,
            "latency_seconds": round(latency_seconds, 2),
            "case_id": case_id or self.case_id or "N/A",
            "notes": notes
        }
        self.calls.append(record)

        # Print detailed formatted terminal log
        self._print_terminal_log(record)
        return record

    def _print_terminal_log(self, record: Dict[str, Any]):
        """Logs a single LLM call prominently to stdout."""
        cum_input = sum(c["prompt_tokens"] for c in self.calls)
        cum_output = sum(c["completion_tokens"] for c in self.calls)
        cum_total = sum(c["total_tokens"] for c in self.calls)
        call_num = record["call_index"]

        print("\n" + "=" * 80)
        print(f"  [LLM CALL #{call_num}]  {record['stage_name']}")
        print("=" * 80)
        print(f"   Model Used:        {record['model']}")
        print(f"   Case ID:           {record['case_id']}")
        print(f"   Latency:           {record['latency_seconds']}s")
        print(f"   Input Tokens:      {record['prompt_tokens']:,} (Prompt / Input)")
        print(f"   Output Tokens:     {record['completion_tokens']:,} (Completion / Output)")
        print(f"   Call Total:        {record['total_tokens']:,} tokens")
        if record["notes"]:
            print(f"   Context/Doc:       {record['notes']}")
        print("-" * 80)
        print(f"  Cumulative Process Tokens So Far ({call_num} call{'s' if call_num > 1 else ''}):")
        print(f"     Total Input:     {cum_input:,} tokens")
        print(f"     Total Output:    {cum_output:,} tokens")
        print(f"     Total Overall:   {cum_total:,} tokens")
        print("=" * 80 + "\n", flush=True)

    def print_process_summary(self):
        """Prints a final grand summary table in the terminal."""
        if not self.calls:
            print("[LLM Tracker] No LLM calls recorded in this session.")
            return

        total_input = sum(c["prompt_tokens"] for c in self.calls)
        total_output = sum(c["completion_tokens"] for c in self.calls)
        total_tokens = sum(c["total_tokens"] for c in self.calls)
        total_time = sum(c["latency_seconds"] for c in self.calls)

        print("\n" + "#" * 84)
        print("#" + " " * 26 + "FULL PROCESS LLM TOKEN AUDIT" + " " * 28 + "#")
        print("#" * 84)
        print(f"  Total Process Calls:    {len(self.calls)}")
        print(f"  Total Input Tokens:     {total_input:,}")
        print(f"  Total Output Tokens:    {total_output:,}")
        print(f"  Total Overall Tokens:   {total_tokens:,}")
        print(f"  Total Cumulative Time:  {round(total_time, 2)}s")
        print("-" * 84)
        print(f"  {'#':<3} | {'Stage / Agent Name':<32} | {'Input':<8} | {'Output':<8} | {'Total':<8} | {'Time':<6}")
        print("-" * 84)
        for c in self.calls:
            print(f"  {c['call_index']:<3} | {c['stage_name'][:32]:<32} | {c['prompt_tokens']:<8,}| {c['completion_tokens']:<8,}| {c['total_tokens']:<8,}| {c['latency_seconds']:<5}s")
        print("#" * 84 + "\n", flush=True)

    def export_markdown_report(self, filepath: Optional[str] = None) -> str:
        """
        Generates a comprehensive markdown report file with exact token breakdowns,
        descriptions of each call, and total calculations.
        """
        if filepath is None:
            # Default to project root
            base_dir = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
            filepath = os.path.join(base_dir, "LLM_TOKEN_USAGE_REPORT.md")

        total_input = sum(c["prompt_tokens"] for c in self.calls)
        total_output = sum(c["completion_tokens"] for c in self.calls)
        total_tokens = sum(c["total_tokens"] for c in self.calls)
        total_time = sum(c["latency_seconds"] for c in self.calls)
        total_calls = len(self.calls)

        # Approximate cost calculation for Mistral Small ($0.2 / 1M input, $0.6 / 1M output)
        input_cost = (total_input / 1_000_000) * 0.20
        output_cost = (total_output / 1_000_000) * 0.60
        total_cost = input_cost + output_cost

        md = f"""# 📊 Full Process LLM Token & Call Usage Report
*Generated on: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}*  
*Target System: Intelligent Underwriting Assistant (Agent 6)*

---

## 📌 Executive Summary

During a complete end-to-end Underwriting Process (Intake Validation ➔ GraphRAG Ingestion ➔ Target Policy Extraction ➔ Risk Assessment & Underwriting Decision):

| Metric | Value |
| :--- | :--- |
| **Total LLM Calls** | **{total_calls} Calls** |
| **Total Input Tokens (Prompt)** | **{total_input:,} tokens** |
| **Total Output Tokens (Completion)** | **{total_output:,} tokens** |
| **Total Overall Tokens** | **{total_tokens:,} tokens** |
| **Total LLM Execution Latency** | **{round(total_time, 2)} seconds** |
| **Estimated LLM Cost (Mistral Small)** | **${total_cost:.5f} USD** |

---

## 📋 Detailed Call Breakdown Table

| # | Stage / Agent | Model | Input Tokens | Output Tokens | Total Tokens | Latency | Context / Notes |
| :-: | :--- | :--- | :-: | :-: | :-: | :-: | :--- |
"""
        for c in self.calls:
            md += f"| **{c['call_index']}** | {c['stage_name']} | `{c['model']}` | {c['prompt_tokens']:,} | {c['completion_tokens']:,} | **{c['total_tokens']:,}** | {c['latency_seconds']}s | {c['notes'] or 'Standard'} |\n"

        md += f"""| | **TOTALS** | | **{total_input:,}** | **{total_output:,}** | **{total_tokens:,}** | **{round(total_time, 2)}s** | |

---

## 🔍 Stage-by-Stage LLM Deep Dive

"""
        for c in self.calls:
            md += f"""### Call #{c['call_index']}: {c['stage_name']}
- **Model**: `{c['model']}`
- **Input Tokens (Prompt)**: `{c['prompt_tokens']:,}` tokens
- **Output Tokens (Completion)**: `{c['completion_tokens']:,}` tokens
- **Total Tokens**: `{c['total_tokens']:,}` tokens
- **Execution Time**: `{c['latency_seconds']}s`
- **Context/Document**: {c['notes'] or 'Application payload'}
- **Purpose**:
"""
            if "Validator" in c['stage_name']:
                md += "  - Verifies mandatory documentation (ID Proof, Medical Records, Bank Statements) before case submission.\n"
            elif "Summary" in c['stage_name']:
                md += "  - Generates a clinical & demographic document summary from raw OCR text without hallucination.\n"
            elif "Graph" in c['stage_name']:
                md += "  - Extracts knowledge graph entities (Patient, Disease, Medicine, Policy) and relationships (HAS_DISEASE, TAKES_MEDICINE) for ArangoDB Cloud.\n"
            elif "Policy" in c['stage_name']:
                md += "  - Detects the target Insurance Company Name and Product/Policy Name directly from applicant documents.\n"
            elif "Risk" in c['stage_name']:
                md += "  - Core Underwriting Evaluation: Evaluates applicant against ChromaDB Knowledge Base rules and dynamic risk parameterization weights to compute Risk Score (0-100), Risk Level, Citations, Premium Loading, and STP Auto-Approval.\n"
            else:
                md += "  - Standard multi-agent task execution.\n"
            md += "\n"

        md += f"""---

## 📐 Token Usage Formula & Architecture

The number of LLM calls in a complete process scales deterministically based on the number of uploaded documents ($N$):

$$\\text{{Total LLM Calls}} = 1 + (2 \\times N) + 2$$

Where:
1. **$1$ Call** for **Document Intake Verification** (`services/validator.py`)
2. **$2 \\times N$ Calls** for **GraphRAG Document Processing** (1 Summary + 1 Entity/Edge extraction per document, `services/graphrag_pipeline.py`)
3. **$1$ Call** for **Target Policy & Insurer Detection** (`services/risk_engine.py` -> `detect_target_policy`)
4. **$1$ Call** for **Consolidated Underwriting Risk & Decision Engine** (`services/risk_engine.py` -> `_call_llm`)

### Token Distribution by Category:
- **Input Tokens Ratio**: ~{round((total_input / max(total_tokens, 1)) * 100, 1)}% (Heaviest at Document Validation, Graph Extraction, and Knowledge Base context matching).
- **Output Tokens Ratio**: ~{round((total_output / max(total_tokens, 1)) * 100, 1)}% (Concise structured JSON outputs).

---

*Report automatically generated by `utils.llm_tracker` in Agent_6.*
"""
        with open(filepath, "w", encoding="utf-8") as f:
            f.write(md)

        print(f"[LLM Tracker] Markdown report saved to: {filepath}", flush=True)
        return filepath

# Singleton instance for application-wide tracking
llm_tracker = LLMTokenTracker()
