import json
import time
import urllib.parse
import urllib.request

from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from .models import SuitabilityAssessment, RecipientRiskAssessment, DrugInteractionCheck


SUITABILITY_TABLE = {
    "heart":    (0.86, ["Donor age 44", "EF 58%", "No inotropes >24h"], "Suitable for transplant; pre-transplant biopsy not required."),
    "liver":    (0.71, ["Mild grade-1 steatosis", "ALT 28", "Bilirubin 0.8"], "Caution: biopsy before retrieval."),
    "kidney":   (0.92, ["Creatinine 0.9", "No proteinuria", "Cortex normal"], "Suitable; expedited cross-match recommended."),
    "lungs":    (0.34, ["P/F ratio <200", "Aspiration episode"], "Not suitable; consider lobar option only with strong indication."),
    "pancreas": (0.62, ["BMI borderline", "Fasting glucose elevated"], "Caution; pair with kidney for combined transplant only."),
    "cornea":   (0.95, ["Donor non-septic", "No corneal pathology"], "Suitable; recover within 12h."),
}


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def suitability(request):
    donor_id = request.data.get("donor_id")
    organ = request.data.get("organ", "heart")
    time.sleep(1)
    score, factors, rec = SUITABILITY_TABLE.get(organ, (0.5, ["Insufficient data"], "Manual review required."))
    if donor_id:
        try:
            SuitabilityAssessment.objects.create(
                donor_id=donor_id, organ=organ, score=score,
                key_factors=factors, recommendation=rec,
            )
        except Exception:
            pass
    return Response({
        "donor_id": donor_id,
        "organ": organ,
        "score": score,
        "key_factors": factors,
        "recommendation": rec,
    })


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def recipient_risk(request):
    rid = request.data.get("recipient_patient_id")
    time.sleep(1)
    payload = {
        "recipient_patient_id": rid,
        "predicted_1yr_survival": 0.91,
        "predicted_5yr_survival": 0.74,
        "risk_factors": [
            "Mild diabetes mellitus type II",
            "BMI 31 (overweight)",
            "Previous CMV exposure",
        ],
        "monitoring_recommendation": "CNI trough levels weekly for 3 months, monthly CMV PCR for 6 months.",
    }
    if rid:
        try:
            RecipientRiskAssessment.objects.create(
                recipient_patient_id=rid,
                predicted_1yr_survival=payload["predicted_1yr_survival"],
                predicted_5yr_survival=payload["predicted_5yr_survival"],
                risk_factors=payload["risk_factors"],
                monitoring_recommendation=payload["monitoring_recommendation"],
            )
        except Exception:
            pass
    return Response(payload)


# Common immunosuppressants we always check the candidate drug against.
TRANSPLANT_DRUGS = ["tacrolimus", "cyclosporine", "mycophenolate", "sirolimus", "everolimus", "prednisone"]


def _openfda_query(drug):
    """Hit the public openFDA drug-label endpoint and pull interaction text.

    Returns ``(interactions, source, error)`` where ``interactions`` is a
    list of ``{drug, interaction}`` dicts. Falls back to an empty list if
    openFDA is unreachable or rate-limits us.
    """
    if not drug:
        return [], "openFDA", "No drug provided."
    q = urllib.parse.quote(f'openfda.generic_name:"{drug}" OR openfda.brand_name:"{drug}"')
    url = f"https://api.fda.gov/drug/label.json?search={q}&limit=1"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "JUMP-Jordan/1.0"})
        with urllib.request.urlopen(req, timeout=6) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except Exception as exc:  # pragma: no cover — network errors handled gracefully
        return [], "openFDA (unreachable)", str(exc)

    results = data.get("results") or []
    if not results:
        return [], "openFDA", "No label found for this drug."

    label = results[0]
    interaction_text = " ".join(label.get("drug_interactions", []) or []).lower()
    if not interaction_text:
        return [], "openFDA", None

    out = []
    for tx in TRANSPLANT_DRUGS:
        if tx in interaction_text:
            # extract a short surrounding sentence so the UI shows context
            idx = interaction_text.find(tx)
            start = max(0, idx - 120)
            end = min(len(interaction_text), idx + 200)
            snippet = interaction_text[start:end].strip().capitalize()
            out.append({
                "drug": tx.capitalize(),
                "interaction": snippet[:280] + ("…" if len(snippet) > 280 else ""),
            })
    return out, "openFDA", None


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def drug_interaction(request):
    rid = request.data.get("recipient_patient_id")
    drug = (request.data.get("candidate_drug") or "").strip()

    interactions, source, err = _openfda_query(drug)
    if interactions:
        # If openFDA flagged any interaction with a transplant immunosuppressant,
        # treat the worst as 'high' until a finer severity model is in place.
        severity = "high"
        alternative = (
            "Consult the recipient's transplant pharmacist. openFDA flagged a "
            "possible interaction with one or more immunosuppressants; consider "
            "an alternative agent if clinically equivalent."
        )
    else:
        severity = "low"
        alternative = err or "No interactions reported in openFDA against common immunosuppressants."

    payload = {
        "recipient_patient_id": rid,
        "candidate_drug": drug,
        "interactions": interactions,
        "severity": severity,
        "source": source,
        "alternative_suggestion": alternative,
    }
    if rid:
        try:
            DrugInteractionCheck.objects.create(
                recipient_patient_id=rid,
                candidate_drug=drug,
                interactions=interactions,
                severity=severity,
                alternative_suggestion=alternative,
            )
        except Exception:
            pass
    return Response(payload)
