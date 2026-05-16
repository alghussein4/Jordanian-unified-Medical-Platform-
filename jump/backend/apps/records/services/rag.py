"""RAG question-answering over stored report chunks using BioMistral-7B.

Flow:
  1. Embed the doctor's question with S-PubMedBERT
  2. Retrieve top-5 similar ReportChunks (filtered by patient_id) from pgvector
  3. Pass chunks + question to BioMistral-7B on HuggingFace Inference API
  4. Return {answer, citations, model_used, chunks_retrieved}

Falls back to a deterministic summary of the retrieved chunks if BioMistral
is unavailable (rate-limited, cold start, etc.) so the page never breaks.
"""

from __future__ import annotations

import json
import logging
import os
import re
from typing import Any

logger = logging.getLogger(__name__)

HF_MODEL = "BioMistral/BioMistral-7B"

SYSTEM_PROMPT = """You are a clinical decision-support assistant for the Jordanian Unified Medical Platform (JUMP).
You have access to excerpts from a patient's kidney and liver ultrasound reports.

Rules:
- Answer ONLY using the provided context. Never invent findings.
- Be concise and clinically precise.
- Always cite which report excerpt you used (e.g. "Based on excerpt 2...").
- If the context does not contain enough information to answer, say so clearly.
- Never diagnose. Never recommend medication changes.
- Always end clinical statements with: "Please confirm with the treating physician."

Format your answer as JSON:
{"answer": "...", "citations": ["exact quote from excerpt 1", "exact quote from excerpt 2"]}"""


def answer_question(patient_id: int, question: str) -> dict[str, Any]:
    """Answer a clinical question using RAG over stored report chunks."""
    from apps.records.models import ReportChunk
    from apps.records.services.embeddings import embed_text
    from pgvector.django import CosineDistance

    # 1. Embed the question.
    question_vector = embed_text(question)

    # 2. Retrieve top-5 chunks for this patient using cosine similarity.
    chunks = (
        ReportChunk.objects
        .filter(document__patient_id=patient_id)
        .order_by(CosineDistance("embedding", question_vector))[:5]
    )
    chunk_list = list(chunks)

    if not chunk_list:
        return {
            "answer": "No report chunks found for this patient. Please upload a kidney or liver ultrasound report first.",
            "citations": [],
            "model_used": "none",
            "chunks_retrieved": 0,
        }

    # 3. Build context string.
    context_parts = [
        f"[Excerpt {i} — Document #{chunk.document_id}]\n{chunk.text}"
        for i, chunk in enumerate(chunk_list, 1)
    ]
    context = "\n\n".join(context_parts)

    prompt = f"""{SYSTEM_PROMPT}

--- PATIENT REPORT EXCERPTS ---
{context}
--- END EXCERPTS ---

Doctor's question: {question}

Answer (JSON only):"""

    # 4. Call BioMistral via HuggingFace Inference API.
    hf_token = os.environ.get("HF_TOKEN", "")
    try:
        from huggingface_hub import InferenceClient
        client = InferenceClient(model=HF_MODEL, token=hf_token if hf_token else None)
        response_text = client.text_generation(
            prompt,
            max_new_tokens=512,
            temperature=0.1,
            do_sample=False,
            stop_sequences=["\n\n", "```"],
        )
        response_text = response_text.strip()
        m = re.search(r"\{.*\}", response_text, re.DOTALL)
        if m:
            parsed = json.loads(m.group(0))
            return {
                "answer": parsed.get("answer", response_text),
                "citations": parsed.get("citations", []),
                "model_used": HF_MODEL,
                "chunks_retrieved": len(chunk_list),
            }
    except Exception as e:
        logger.warning("BioMistral unavailable: %s — using fallback", e)

    # 5. Graceful fallback: return the top chunk text directly.
    fallback_answer = (
        f"Based on the most relevant excerpt from the patient's reports:\n\n"
        f"\"{chunk_list[0].text[:500]}\"\n\n"
        f"Please confirm with the treating physician."
    )
    return {
        "answer": fallback_answer,
        "citations": [chunk_list[0].text[:200]],
        "model_used": "fallback",
        "chunks_retrieved": len(chunk_list),
    }
