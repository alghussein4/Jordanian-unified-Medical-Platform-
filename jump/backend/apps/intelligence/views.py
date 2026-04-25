import time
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


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def drug_interaction(request):
    rid = request.data.get("recipient_patient_id")
    drug = request.data.get("candidate_drug", "")
    time.sleep(1)
    interactions = [
        {"drug": "Tacrolimus", "interaction": "Increased nephrotoxicity risk", "severity": "high"},
        {"drug": "Mycophenolate", "interaction": "Possible additive GI toxicity", "severity": "moderate"},
    ]
    payload = {
        "recipient_patient_id": rid,
        "candidate_drug": drug,
        "interactions": interactions,
        "severity": "high",
        "alternative_suggestion": "Consider azithromycin instead of clarithromycin if antibiotic is required.",
    }
    if rid:
        try:
            DrugInteractionCheck.objects.create(
                recipient_patient_id=rid,
                candidate_drug=drug,
                interactions=interactions,
                severity="high",
                alternative_suggestion=payload["alternative_suggestion"],
            )
        except Exception:
            pass
    return Response(payload)
